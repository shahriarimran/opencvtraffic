"""Deterministic canonical detection/tracking MP4 annotation without a GUI."""

from __future__ import annotations

import os
from collections import deque
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol, cast
from uuid import uuid4

import cv2

from traffic_junction.domain.enums import VehicleClass
from traffic_junction.domain.exceptions import ReportingError
from traffic_junction.domain.models import (
    CrossingEvent,
    Detection,
    MovementEvent,
    SceneAssignment,
    TrackObservation,
    TrajectoryPoint,
    ZoneEvent,
)
from traffic_junction.reporting.scene_overlay import SceneOverlayRenderer

ANNOTATED_VIDEO_FILENAME = "annotated_video.mp4"
_COLORS: dict[VehicleClass, tuple[int, int, int]] = {
    VehicleClass.CAR: (40, 200, 40),
    VehicleClass.MOTORCYCLE: (0, 200, 255),
    VehicleClass.BUS: (255, 120, 30),
    VehicleClass.TRUCK: (40, 40, 230),
    VehicleClass.OTHER_VEHICLE: (200, 200, 200),
}


class VideoWriterLike(Protocol):
    """Minimal OpenCV writer surface used by the renderer."""

    def isOpened(self) -> bool:  # noqa: N802
        """Return whether the writer initialized."""

    def write(self, frame: object) -> None:
        """Append one annotated frame."""

    def release(self) -> None:
        """Release native writer resources."""


class ImageFrameLike(Protocol):
    """Narrow image geometry used after frame validation."""

    shape: Sequence[int]


VideoWriterFactory = Callable[[str, float, tuple[int, int]], VideoWriterLike]
VideoValidator = Callable[[Path], None]


def _default_writer_factory(
    path: str,
    fps: float,
    frame_size: tuple[int, int],
) -> VideoWriterLike:
    codec = cv2.VideoWriter_fourcc(*"mp4v")
    return cv2.VideoWriter(path, codec, fps, frame_size)


def _validate_readable_video(path: Path) -> None:
    """Require OpenCV to reopen and decode the first rendered frame."""

    capture = None
    try:
        capture = cv2.VideoCapture(str(path))
        if not capture.isOpened():
            raise ReportingError(
                f"OpenCV could not reopen annotated video candidate: {path}"
            )
        success, frame = capture.read()
        if not success or frame is None:
            raise ReportingError(
                f"OpenCV could not decode annotated video candidate: {path}"
            )
    except ReportingError:
        raise
    except Exception as exc:
        raise ReportingError(
            f"Could not validate annotated video candidate {path}: {exc}"
        ) from exc
    finally:
        if capture is not None:
            capture.release()


class AnnotatedVideoWriter:
    """Render canonical labels, IDs, confidence, and bounded trajectory tails."""

    def __init__(
        self,
        run_directory: str | Path,
        *,
        width_px: int,
        height_px: int,
        fps: float,
        show_frame_index: bool = True,
        trajectory_tail_length: int = 20,
        scene_overlay: SceneOverlayRenderer | None = None,
        writer_factory: VideoWriterFactory = _default_writer_factory,
        video_validator: VideoValidator = _validate_readable_video,
    ) -> None:
        """Configure one exclusive annotated-video artifact."""

        self.run_directory = Path(run_directory)
        self.width_px = width_px
        self.height_px = height_px
        self.fps = fps
        self.show_frame_index = show_frame_index
        if trajectory_tail_length < 0:
            raise ReportingError("trajectory_tail_length must be non-negative.")
        self.trajectory_tail_length = trajectory_tail_length
        self.scene_overlay = scene_overlay
        self.target_path = self.run_directory / ANNOTATED_VIDEO_FILENAME
        self.temporary_path = (
            self.run_directory / f".annotated_video.{uuid4().hex}.tmp.mp4"
        )
        self._writer_factory = writer_factory
        self._video_validator = video_validator
        self._writer: VideoWriterLike | None = None
        self._finalized = False
        self._trajectories: dict[str, deque[tuple[int, int]]] = {}
        self._trajectory_last_seen: dict[str, int] = {}
        self._event_markers: deque[
            tuple[int, tuple[int, int] | None, str, tuple[int, int, int]]
        ] = deque(maxlen=256)

    def __enter__(self) -> AnnotatedVideoWriter:
        """Open the output writer and validate codec availability."""

        if not self.run_directory.is_dir():
            raise ReportingError(
                f"Annotated-video directory does not exist: {self.run_directory}"
            )
        if self.target_path.exists():
            raise ReportingError(
                f"Annotated video already exists and will not be overwritten: "
                f"{self.target_path}"
            )
        writer: VideoWriterLike | None = None
        try:
            writer = self._writer_factory(
                str(self.temporary_path),
                self.fps,
                (self.width_px, self.height_px),
            )
            if not writer.isOpened():
                raise ReportingError(
                    f"OpenCV could not initialize annotated video: {self.target_path}"
                )
            self._writer = writer
            return self
        except ReportingError:
            if writer is not None:
                writer.release()
            self._cleanup_temporary()
            raise
        except KeyboardInterrupt:
            if writer is not None:
                writer.release()
            self._cleanup_temporary()
            raise
        except Exception as exc:
            if writer is not None:
                writer.release()
            self._cleanup_temporary()
            raise ReportingError(
                f"Could not initialize annotated video {self.target_path}: {exc}"
            ) from exc

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        """Finalize on success or remove the temporary video on failure."""

        if exc_type is None:
            self.close()
        else:
            self.abort()

    def write(
        self,
        frame: object,
        detections: Sequence[Detection],
        *,
        frame_index: int,
        track_observations: Sequence[TrackObservation] | None = None,
        scene_assignments: Sequence[SceneAssignment] | None = None,
        trajectory_points: Sequence[TrajectoryPoint] | None = None,
        crossing_events: Sequence[CrossingEvent] | None = None,
        zone_events: Sequence[ZoneEvent] | None = None,
        movement_events: Sequence[MovementEvent] | None = None,
    ) -> None:
        """Copy, annotate, and append one frame."""

        writer = self._writer
        if writer is None:
            raise ReportingError("Annotated video writer is not open.")
        shape = getattr(frame, "shape", None)
        copy_frame = getattr(frame, "copy", None)
        if (
            not isinstance(shape, Sequence)
            or len(shape) < 2
            or int(shape[0]) != self.height_px
            or int(shape[1]) != self.width_px
            or not callable(copy_frame)
        ):
            self.abort()
            raise ReportingError(
                "Annotated frame size mismatch: expected "
                f"{self.width_px} x {self.height_px}, received {shape!r}."
            )

        try:
            annotated = copy_frame()
            if self.scene_overlay is not None:
                self.scene_overlay.draw_static(annotated)
            if track_observations is None:
                for detection in detections:
                    _draw_detection(annotated, detection)
            else:
                self._prune_trajectories(frame_index)
                suffixes = (
                    self.scene_overlay.label_suffixes(
                        scene_assignments or [],
                        trajectory_points or [],
                    )
                    if self.scene_overlay is not None
                    else {}
                )
                for observation in track_observations:
                    self._draw_trajectory(annotated, observation)
                    _draw_track(
                        annotated,
                        observation,
                        label_suffix=suffixes.get(observation.track_id),
                    )
            self._draw_events(
                annotated,
                frame_index,
                crossing_events or [],
                zone_events or [],
                movement_events or [],
            )
            if self.show_frame_index:
                frame_label = f"frame {frame_index}"
                frame_origin = (8, max(15, self.height_px - 8))
                cv2.putText(
                    annotated,
                    frame_label,
                    frame_origin,
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.55,
                    (0, 0, 0),
                    3,
                    cv2.LINE_AA,
                )
                cv2.putText(
                    annotated,
                    frame_label,
                    frame_origin,
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.55,
                    (255, 255, 255),
                    1,
                    cv2.LINE_AA,
                )
            writer.write(annotated)
        except Exception as exc:
            self.abort()
            raise ReportingError(
                f"Could not write annotated frame {frame_index}: {exc}"
            ) from exc

    def close(self) -> Path:
        """Release and atomically publish the completed MP4."""

        if self._finalized:
            return self.target_path
        writer = self._writer
        if writer is None:
            raise ReportingError("Annotated video writer is not open.")
        self._writer = None
        try:
            writer.release()
            self._video_validator(self.temporary_path)
            os.link(self.temporary_path, self.target_path)
            self.temporary_path.unlink()
        except ReportingError:
            self._cleanup_temporary()
            raise
        except FileExistsError as exc:
            self._cleanup_temporary()
            raise ReportingError(
                f"Annotated video already exists and will not be overwritten: "
                f"{self.target_path}"
            ) from exc
        except OSError as exc:
            self._cleanup_temporary()
            raise ReportingError(
                f"Could not finalize annotated video {self.target_path}: {exc}"
            ) from exc
        except KeyboardInterrupt:
            self._cleanup_temporary()
            raise
        except Exception as exc:
            self._cleanup_temporary()
            raise ReportingError(
                f"Could not finalize annotated video {self.target_path}: {exc}"
            ) from exc
        self._finalized = True
        self._trajectories.clear()
        self._trajectory_last_seen.clear()
        self._event_markers.clear()
        return self.target_path

    def abort(self) -> None:
        """Release the writer and remove its temporary output."""

        writer = self._writer
        self._writer = None
        if writer is not None:
            try:
                writer.release()
            except Exception:
                pass
        self._cleanup_temporary()
        self._trajectories.clear()
        self._trajectory_last_seen.clear()
        self._event_markers.clear()

    def _cleanup_temporary(self) -> None:
        try:
            self.temporary_path.unlink(missing_ok=True)
        except OSError:
            pass

    def _draw_trajectory(
        self,
        frame: object,
        observation: TrackObservation,
    ) -> None:
        if self.trajectory_tail_length == 0:
            return
        history = self._trajectories.setdefault(
            observation.track_id,
            deque(maxlen=self.trajectory_tail_length),
        )
        history.append(
            (
                round(observation.representative_x),
                round(observation.representative_y),
            )
        )
        self._trajectory_last_seen[observation.track_id] = observation.frame_index
        color = _COLORS[observation.vehicle_class]
        for start, end in zip(history, tuple(history)[1:], strict=False):
            cv2.line(frame, start, end, color, 2)

    def _prune_trajectories(self, frame_index: int) -> None:
        if self.trajectory_tail_length == 0:
            self._trajectories.clear()
            self._trajectory_last_seen.clear()
            return
        expired_ids = [
            track_id
            for track_id, last_seen in self._trajectory_last_seen.items()
            if frame_index - last_seen > self.trajectory_tail_length
        ]
        for track_id in expired_ids:
            self._trajectories.pop(track_id, None)
            self._trajectory_last_seen.pop(track_id, None)

    def _draw_events(
        self,
        frame: object,
        frame_index: int,
        crossing_events: Sequence[CrossingEvent],
        zone_events: Sequence[ZoneEvent],
        movement_events: Sequence[MovementEvent],
    ) -> None:
        """Draw short-lived event markers and labels, never aggregate counts."""

        lifetime = max(1, round(self.fps * 1.5))
        for crossing in crossing_events:
            x, y = crossing.crossing_x, crossing.crossing_y
            if crossing.coordinate_system.value == "normalized_image":
                x *= self.width_px
                y *= self.height_px
            self._event_markers.append(
                (
                    frame_index + lifetime,
                    (round(x), round(y)),
                    f"{crossing.gate_id} {crossing.crossing_direction.value}",
                    (0, 255, 255),
                )
            )
        for zone_event in zone_events:
            x, y = zone_event.representative_x, zone_event.representative_y
            if zone_event.coordinate_system.value == "normalized_image":
                x *= self.width_px
                y *= self.height_px
            self._event_markers.append(
                (
                    frame_index + lifetime,
                    (round(x), round(y)),
                    f"{zone_event.event_type.value} {zone_event.zone_id}",
                    (255, 0, 255),
                )
            )
        for movement in movement_events:
            label = (
                f"{movement.track_id} {movement.movement_type.value} "
                f"{movement.movement_status.value}"
            )
            self._event_markers.append(
                (frame_index + lifetime, None, label, (255, 255, 0))
            )
        while self._event_markers and self._event_markers[0][0] < frame_index:
            self._event_markers.popleft()
        banner_index = 0
        for _, point, label, color in self._event_markers:
            if point is not None:
                cv2.line(
                    frame,
                    (point[0] - 6, point[1]),
                    (point[0] + 6, point[1]),
                    color,
                    2,
                )
                cv2.line(
                    frame,
                    (point[0], point[1] - 6),
                    (point[0], point[1] + 6),
                    color,
                    2,
                )
                origin = (
                    min(max(point[0] + 8, 2), max(self.width_px - 220, 2)),
                    min(max(point[1] - 6, 15), self.height_px - 4),
                )
            else:
                banner_index += 1
                origin = (8, min(18 + banner_index * 18, self.height_px - 8))
            cv2.putText(
                frame,
                label,
                origin,
                cv2.FONT_HERSHEY_SIMPLEX,
                0.42,
                color,
                1,
                cv2.LINE_AA,
            )


def _draw_detection(frame: object, detection: Detection) -> None:
    color = _COLORS[detection.vehicle_class]
    top_left = (round(detection.bbox.x1), round(detection.bbox.y1))
    bottom_right = (round(detection.bbox.x2), round(detection.bbox.y2))
    cv2.rectangle(frame, top_left, bottom_right, color, 2)
    label = f"{detection.vehicle_class.value} {detection.confidence:.2f}"
    _draw_bounded_label(
        frame,
        label,
        color,
        top_left=top_left,
        bottom_right=bottom_right,
    )


def _draw_track(
    frame: object,
    observation: TrackObservation,
    *,
    label_suffix: str | None = None,
) -> None:
    color = _COLORS[observation.vehicle_class]
    top_left = (round(observation.bbox.x1), round(observation.bbox.y1))
    bottom_right = (round(observation.bbox.x2), round(observation.bbox.y2))
    cv2.rectangle(frame, top_left, bottom_right, color, 2)
    label = (
        f"{observation.vehicle_class.value} "
        f"#{observation.track_id} {observation.confidence:.2f}"
    )
    if label_suffix:
        label = f"{label} | {label_suffix}"
    _draw_bounded_label(
        frame,
        label,
        color,
        top_left=top_left,
        bottom_right=bottom_right,
    )


def _draw_bounded_label(
    frame: object,
    label: str,
    color: tuple[int, int, int],
    *,
    top_left: tuple[int, int],
    bottom_right: tuple[int, int],
) -> None:
    """Keep a readable label inside the frame and away from its box."""

    shape = cast(ImageFrameLike, frame).shape
    frame_height = int(shape[0])
    frame_width = int(shape[1])
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = 0.5
    thickness = 1
    (text_width, text_height), baseline = cv2.getTextSize(
        label,
        font,
        scale,
        thickness,
    )
    available_width = max(frame_width - 4, 1)
    if text_width > available_width:
        scale *= available_width / text_width
        (text_width, text_height), baseline = cv2.getTextSize(
            label,
            font,
            scale,
            thickness,
        )

    label_x = min(
        max(top_left[0], 2),
        max(frame_width - text_width - 2, 2),
    )
    above_baseline = top_left[1] - 5
    if above_baseline - text_height >= 2:
        label_y = above_baseline
    else:
        label_y = min(
            bottom_right[1] + text_height + 2,
            frame_height - baseline - 2,
        )
    cv2.rectangle(
        frame,
        (label_x - 1, label_y - text_height - 1),
        (
            min(label_x + text_width + 1, frame_width - 1),
            min(label_y + baseline + 1, frame_height - 1),
        ),
        (0, 0, 0),
        -1,
    )
    cv2.putText(
        frame,
        label,
        (label_x, label_y),
        font,
        scale,
        color,
        thickness,
        cv2.LINE_AA,
    )


__all__ = [
    "ANNOTATED_VIDEO_FILENAME",
    "AnnotatedVideoWriter",
    "VideoValidator",
    "VideoWriterFactory",
    "VideoWriterLike",
]
