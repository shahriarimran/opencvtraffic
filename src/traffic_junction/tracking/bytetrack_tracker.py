"""Canonical adapter for the maintained public ByteTrack backend."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from importlib import import_module
from importlib.metadata import PackageNotFoundError, version
from typing import Protocol, cast

import supervision as sv

from traffic_junction.config.models import TrackerConfiguration
from traffic_junction.domain.enums import TrackingState, VehicleClass
from traffic_junction.domain.exceptions import ConfigurationError, TrackingError
from traffic_junction.domain.models import (
    Detection,
    FrameContext,
    TrackObservation,
)
from traffic_junction.tracking.geometry import bottom_center

logger = logging.getLogger(__name__)

TRACKER_BACKEND_NAME = "roboflow-trackers-bytetrack"


class BackendLike(Protocol):
    """Narrow surface implemented by the external ByteTrack tracker."""

    def update(self, detections: object) -> object:
        """Associate backend detections for one frame."""

    def reset(self) -> None:
        """Clear backend tracks and its ID allocator."""


BackendFactory = Callable[[VehicleClass, Mapping[str, object]], BackendLike]


def _default_backend_factory(
    _: VehicleClass,
    parameters: Mapping[str, object],
) -> BackendLike:
    try:
        from trackers import ByteTrackTracker as BackendByteTrackTracker
    except ImportError as exc:
        raise TrackingError(
            "The pinned 'trackers' dependency is unavailable; install project "
            "dependencies before analysis."
        ) from exc
    try:
        return cast(BackendLike, BackendByteTrackTracker(**dict(parameters)))
    except Exception as exc:
        raise TrackingError(f"Could not initialize ByteTrack backend: {exc}") from exc


class ByteTrackAdapter:
    """Translate canonical detections to and from class-aware ByteTrack instances."""

    def __init__(
        self,
        configuration: TrackerConfiguration,
        run_id: str,
        *,
        backend_factory: BackendFactory = _default_backend_factory,
    ) -> None:
        """Initialize one isolated backend per canonical vehicle class."""

        if not run_id.strip():
            raise TrackingError("ByteTrack run_id must be non-empty.")
        _validate_configuration(configuration)
        self.configuration = configuration
        self.run_id = run_id
        self.backend_version = _backend_version()
        self._parameters: dict[str, object] = {
            "lost_track_buffer": configuration.track_buffer_frames,
            # The YAML field is explicitly measured in processed frames. The
            # backend otherwise rescales its buffer relative to 30 FPS.
            "frame_rate": 30.0,
            "track_activation_threshold": configuration.track_high_threshold,
            "minimum_consecutive_frames": 1,
            "minimum_iou_threshold": 1.0 - configuration.match_threshold,
            "high_conf_det_threshold": configuration.track_high_threshold,
        }
        try:
            self._backends = {
                vehicle_class: backend_factory(vehicle_class, self._parameters)
                for vehicle_class in VehicleClass
            }
        except TrackingError:
            raise
        except Exception as exc:
            raise TrackingError(f"Could not initialize ByteTrack backend: {exc}") from exc
        logger.info(
            "Initialized %s %s for run %s",
            TRACKER_BACKEND_NAME,
            self.backend_version,
            run_id,
        )

    def update(
        self,
        detections: Sequence[Detection],
        frame_context: FrameContext,
    ) -> list[TrackObservation]:
        """Associate one frame and return only canonical active observations."""

        canonical_by_id = self._validate_inputs(detections, frame_context)
        grouped = {
            vehicle_class: [
                detection
                for detection in detections
                if detection.vehicle_class is vehicle_class
                and detection.confidence >= self.configuration.track_low_threshold
            ]
            for vehicle_class in VehicleClass
        }
        observations: list[TrackObservation] = []
        try:
            for vehicle_class, backend in self._backends.items():
                backend_input = _to_backend_detections(grouped[vehicle_class])
                backend_output = backend.update(backend_input)
                observations.extend(
                    _to_canonical_observations(
                        backend_output,
                        canonical_by_id=canonical_by_id,
                        run_id=self.run_id,
                        vehicle_class=vehicle_class,
                        frame_context=frame_context,
                    )
                )
        except TrackingError:
            raise
        except Exception as exc:
            logger.error(
                "ByteTrack update failed at frame %s: %s",
                frame_context.frame_index,
                exc,
            )
            raise TrackingError(
                f"ByteTrack update failed at frame {frame_context.frame_index}: {exc}"
            ) from exc
        observations.sort(key=lambda observation: observation.track_id)
        return observations

    def reset(self) -> None:
        """Reset every class-aware backend before processing a run."""

        try:
            for backend in self._backends.values():
                backend.reset()
        except Exception as exc:
            raise TrackingError(f"Could not reset ByteTrack backend: {exc}") from exc

    def _validate_inputs(
        self,
        detections: Sequence[Detection],
        frame_context: FrameContext,
    ) -> dict[str, Detection]:
        if frame_context.run_id != self.run_id:
            raise TrackingError("Frame context belongs to another tracker run.")
        by_id: dict[str, Detection] = {}
        for detection in detections:
            if (
                detection.run_id != self.run_id
                or detection.frame_index != frame_context.frame_index
                or detection.timestamp_s != frame_context.timestamp_s
            ):
                raise TrackingError(
                    "Detection identity does not match the current frame context."
                )
            if detection.detection_id in by_id:
                raise TrackingError(
                    f"Duplicate detection ID {detection.detection_id!r} at frame "
                    f"{frame_context.frame_index}."
                )
            by_id[detection.detection_id] = detection
        return by_id


def _validate_configuration(configuration: TrackerConfiguration) -> None:
    if configuration.type.lower() != "bytetrack":
        raise ConfigurationError(
            f"Unsupported tracker type {configuration.type!r}; "
            "Stage 3 supports only 'bytetrack'."
        )
    if configuration.track_low_threshold >= configuration.track_high_threshold:
        raise ConfigurationError(
            "track_low_threshold must be lower than track_high_threshold."
        )


def _to_backend_detections(detections: Sequence[Detection]) -> sv.Detections:
    if not detections:
        return sv.Detections.empty()
    np = import_module("numpy")
    return sv.Detections(
        xyxy=np.asarray(
            [
                [
                    detection.bbox.x1,
                    detection.bbox.y1,
                    detection.bbox.x2,
                    detection.bbox.y2,
                ]
                for detection in detections
            ],
            dtype=np.float32,
        ),
        confidence=np.asarray(
            [detection.confidence for detection in detections],
            dtype=np.float32,
        ),
        class_id=np.asarray(
            [list(VehicleClass).index(detection.vehicle_class) for detection in detections],
            dtype=int,
        ),
        data={
            "source_detection_id": np.asarray(
                [detection.detection_id for detection in detections],
                dtype=str,
            )
        },
    )


def _to_canonical_observations(
    backend_output: object,
    *,
    canonical_by_id: Mapping[str, Detection],
    run_id: str,
    vehicle_class: VehicleClass,
    frame_context: FrameContext,
) -> list[TrackObservation]:
    tracker_ids = getattr(backend_output, "tracker_id", None)
    data = getattr(backend_output, "data", None)
    if tracker_ids is None:
        if len(backend_output) == 0:  # type: ignore[arg-type]
            return []
        raise TrackingError("ByteTrack backend output omitted tracker IDs.")
    if not isinstance(data, Mapping):
        if len(tracker_ids) == 0:
            return []
        raise TrackingError("ByteTrack backend output omitted detection provenance.")
    if len(tracker_ids) == 0:
        return []
    source_ids = data.get("source_detection_id")
    if source_ids is None or len(source_ids) != len(tracker_ids):
        raise TrackingError("ByteTrack backend returned invalid detection provenance.")

    observations: list[TrackObservation] = []
    for raw_track_id, raw_source_id in zip(tracker_ids, source_ids, strict=True):
        track_number = int(raw_track_id)
        if track_number < 0:
            continue
        source_detection_id = str(raw_source_id)
        detection = canonical_by_id.get(source_detection_id)
        if detection is None or detection.vehicle_class is not vehicle_class:
            raise TrackingError(
                "ByteTrack backend returned unknown or cross-class detection provenance."
            )
        representative_x, representative_y = bottom_center(detection.bbox)
        observations.append(
            TrackObservation(
                run_id=run_id,
                frame_index=frame_context.frame_index,
                timestamp_s=frame_context.timestamp_s,
                track_id=f"{vehicle_class.value}:{track_number}",
                vehicle_class=vehicle_class,
                confidence=detection.confidence,
                bbox=detection.bbox,
                representative_x=representative_x,
                representative_y=representative_y,
                tracking_state=TrackingState.ACTIVE,
                source_detection_id=detection.detection_id,
            )
        )
    return observations


def _backend_version() -> str:
    try:
        return version("trackers")
    except PackageNotFoundError:
        return "unknown"


ByteTrackTracker = ByteTrackAdapter

__all__ = [
    "BackendFactory",
    "BackendLike",
    "ByteTrackAdapter",
    "ByteTrackTracker",
    "TRACKER_BACKEND_NAME",
]
