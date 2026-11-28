"""Contract tests for canonical ByteTrack adaptation."""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pytest
import supervision as sv
from pydantic import ValidationError

from traffic_junction.config.models import TrackerConfiguration
from traffic_junction.domain.enums import TrackingState, VehicleClass
from traffic_junction.domain.exceptions import TrackingError
from traffic_junction.domain.models import BoundingBox, Detection, FrameContext
from traffic_junction.tracking.bytetrack_tracker import (
    BackendLike,
    ByteTrackAdapter,
)


class FakeByteTrackBackend:
    """Assign deterministic IDs from box position while preserving provenance."""

    def __init__(self) -> None:
        self.reset_count = 0
        self.calls: list[object] = []

    def update(self, detections: object) -> object:
        assert isinstance(detections, sv.Detections)
        self.calls.append(detections)
        tracker_ids = [
            1 if float(box[0]) < 50 else 2 for box in detections.xyxy
        ]
        detections.tracker_id = np.asarray(tracker_ids, dtype=int)
        return detections

    def reset(self) -> None:
        self.reset_count += 1


def configuration(**changes: object) -> TrackerConfiguration:
    values: dict[str, object] = {
        "type": "bytetrack",
        "track_high_threshold": 0.5,
        "track_low_threshold": 0.1,
        "match_threshold": 0.8,
        "track_buffer_frames": 2,
    }
    values.update(changes)
    return TrackerConfiguration.model_validate(values)


def context(frame_index: int) -> FrameContext:
    return FrameContext(
        run_id="run-track",
        frame_index=frame_index,
        timestamp_s=frame_index / 25,
        width_px=100,
        height_px=80,
    )


def detection(
    frame_index: int,
    detection_index: int,
    *,
    vehicle_class: VehicleClass = VehicleClass.CAR,
    x1: float = 10,
    confidence: float = 0.9,
) -> Detection:
    return Detection(
        run_id="run-track",
        frame_index=frame_index,
        timestamp_s=frame_index / 25,
        detection_id=f"run-track:{frame_index}:{detection_index}",
        source_class_id=2,
        source_class_name=vehicle_class.value,
        vehicle_class=vehicle_class,
        confidence=confidence,
        bbox=BoundingBox(x1=x1, y1=10, x2=x1 + 20, y2=40),
    )


def fake_adapter() -> tuple[ByteTrackAdapter, dict[VehicleClass, FakeByteTrackBackend]]:
    backends: dict[VehicleClass, FakeByteTrackBackend] = {}

    def factory(
        vehicle_class: VehicleClass,
        parameters: Mapping[str, object],
    ) -> BackendLike:
        assert parameters["track_activation_threshold"] == 0.5
        assert parameters["high_conf_det_threshold"] == 0.5
        assert parameters["minimum_iou_threshold"] == pytest.approx(0.2)
        backend = FakeByteTrackBackend()
        backends[vehicle_class] = backend
        return backend

    return (
        ByteTrackAdapter(
            configuration(),
            "run-track",
            backend_factory=factory,
        ),
        backends,
    )


def test_one_detection_creates_one_canonical_track() -> None:
    adapter, _ = fake_adapter()

    observations = adapter.update([detection(0, 0)], context(0))

    assert len(observations) == 1
    assert observations[0].track_id == "car:1"
    assert observations[0].source_detection_id == "run-track:0:0"
    assert observations[0].tracking_state is TrackingState.ACTIVE
    assert observations[0].representative_x == 20
    assert observations[0].representative_y == 40


def test_moving_detections_retain_ids_and_two_vehicles_remain_separate() -> None:
    adapter, _ = fake_adapter()
    first = adapter.update(
        [detection(0, 0, x1=10), detection(0, 1, x1=60)],
        context(0),
    )
    second = adapter.update(
        [detection(1, 0, x1=12), detection(1, 1, x1=62)],
        context(1),
    )

    assert [item.track_id for item in first] == ["car:1", "car:2"]
    assert [item.track_id for item in second] == ["car:1", "car:2"]


def test_empty_frame_and_reappearance_are_forwarded_to_every_backend() -> None:
    adapter, backends = fake_adapter()
    adapter.update([detection(0, 0)], context(0))

    assert adapter.update([], context(1)) == []
    recovered = adapter.update([detection(2, 0, x1=12)], context(2))

    assert recovered[0].track_id == "car:1"
    assert all(len(backend.calls) == 3 for backend in backends.values())


def test_separate_class_backends_prevent_cross_class_reassociation() -> None:
    adapter, _ = fake_adapter()

    observations = adapter.update(
        [
            detection(0, 0, vehicle_class=VehicleClass.CAR),
            detection(0, 1, vehicle_class=VehicleClass.TRUCK),
        ],
        context(0),
    )

    assert {item.track_id for item in observations} == {"car:1", "truck:1"}


def test_detections_below_configured_low_threshold_are_excluded() -> None:
    adapter, backends = fake_adapter()

    observations = adapter.update(
        [detection(0, 0, confidence=0.05)],
        context(0),
    )

    assert observations == []
    assert len(backends[VehicleClass.CAR].calls[0]) == 0


def test_reset_clears_every_backend() -> None:
    adapter, backends = fake_adapter()

    adapter.reset()

    assert all(backend.reset_count == 1 for backend in backends.values())


def test_mismatched_detection_context_fails_clearly() -> None:
    adapter, _ = fake_adapter()

    with pytest.raises(TrackingError, match="does not match"):
        adapter.update([detection(0, 0)], context(1))


def test_invalid_threshold_combination_is_rejected() -> None:
    with pytest.raises(ValidationError, match="lower than"):
        configuration(track_low_threshold=0.5, track_high_threshold=0.5)


def test_backend_objects_do_not_leak() -> None:
    adapter, _ = fake_adapter()

    observation = adapter.update([detection(0, 0)], context(0))[0]

    assert observation.model_dump(mode="json")["bbox"] == {
        "x1": 10.0,
        "y1": 10.0,
        "x2": 30.0,
        "y2": 40.0,
    }
    assert not isinstance(observation, sv.Detections)


@pytest.mark.filterwarnings("ignore:target=None is deprecated.*:FutureWarning")
def test_pinned_public_backend_contract_retains_confirmed_id() -> None:
    """Exercise the real public update/reset surface without a detector or network."""

    adapter = ByteTrackAdapter(configuration(), "run-track")

    # The selected backend confirms a newly spawned track on its next
    # association, so the first detection is intentionally unobserved.
    assert adapter.update([detection(0, 0, x1=10)], context(0)) == []
    second = adapter.update([detection(1, 0, x1=11)], context(1))
    third = adapter.update([detection(2, 0, x1=12)], context(2))

    assert second[0].track_id == "car:0"
    assert third[0].track_id == second[0].track_id
