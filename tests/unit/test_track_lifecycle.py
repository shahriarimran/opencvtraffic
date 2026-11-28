"""Deterministic lifecycle-state tests independent of tracker vendors."""

from __future__ import annotations

import pytest

from traffic_junction.domain.enums import (
    TrackingState,
    TrackLifecycleReason,
    VehicleClass,
)
from traffic_junction.domain.exceptions import TrackingError
from traffic_junction.domain.models import (
    BoundingBox,
    FrameContext,
    TrackObservation,
)
from traffic_junction.tracking.lifecycle import TrackLifecycleManager


def context(frame_index: int) -> FrameContext:
    return FrameContext(
        run_id="run-life",
        frame_index=frame_index,
        timestamp_s=frame_index / 25,
        width_px=100,
        height_px=80,
    )


def observation(frame_index: int, track_id: str = "car:1") -> TrackObservation:
    return TrackObservation(
        run_id="run-life",
        frame_index=frame_index,
        timestamp_s=frame_index / 25,
        track_id=track_id,
        vehicle_class=VehicleClass.CAR,
        confidence=0.9,
        bbox=BoundingBox(x1=10, y1=20, x2=30, y2=50),
        representative_x=20,
        representative_y=50,
        tracking_state=TrackingState.ACTIVE,
        source_detection_id=f"run-life:{frame_index}:0",
    )


def test_active_lost_active_recovery() -> None:
    manager = TrackLifecycleManager("run-life", recovery_buffer_frames=2)

    created = manager.update([observation(0)], context(0))
    lost = manager.update([], context(1))
    recovered = manager.update([observation(2)], context(2))

    assert created[0].reason is TrackLifecycleReason.CREATED
    assert lost[0].new_state is TrackingState.LOST
    assert recovered[0].reason is TrackLifecycleReason.RECOVERED
    snapshot = manager.snapshots[0]
    assert snapshot.state is TrackingState.ACTIVE
    assert snapshot.first_seen_frame == 0
    assert snapshot.last_seen_frame == 2
    assert snapshot.frames_observed == 2
    assert snapshot.frames_missing == 0


def test_lost_track_terminates_only_after_exact_buffer_boundary() -> None:
    manager = TrackLifecycleManager("run-life", recovery_buffer_frames=2)
    manager.update([observation(0)], context(0))

    first_missing = manager.update([], context(1))
    second_missing = manager.update([], context(2))
    beyond_buffer = manager.update([], context(3))

    assert [event.new_state for event in first_missing] == [TrackingState.LOST]
    assert second_missing == []
    assert beyond_buffer[0].new_state is TrackingState.TERMINATED
    assert beyond_buffer[0].reason is TrackLifecycleReason.BUFFER_EXPIRED
    snapshot = manager.snapshots[0]
    assert snapshot.frames_missing == 3
    assert snapshot.termination_frame == 3


def test_zero_buffer_terminates_on_first_missing_frame() -> None:
    manager = TrackLifecycleManager("run-life", recovery_buffer_frames=0)
    manager.update([observation(0)], context(0))

    events = manager.update([], context(1))

    assert [event.new_state for event in events] == [TrackingState.TERMINATED]


def test_end_of_video_terminates_active_and_lost_tracks() -> None:
    manager = TrackLifecycleManager("run-life", recovery_buffer_frames=3)
    manager.update([observation(0, "car:1"), observation(0, "car:2")], context(0))
    manager.update([observation(1, "car:1")], context(1))

    events = manager.finalize(context(1))

    assert {event.track_id for event in events} == {"car:1", "car:2"}
    assert all(
        event.reason is TrackLifecycleReason.END_OF_VIDEO for event in events
    )
    assert manager.terminated_track_count == 2


def test_reset_removes_cross_run_lifecycle_state() -> None:
    manager = TrackLifecycleManager("run-life", recovery_buffer_frames=1)
    manager.update([observation(0)], context(0))

    manager.reset()

    assert manager.unique_track_count == 0
    assert manager.snapshots == ()


def test_terminated_track_id_cannot_be_reused_within_run() -> None:
    manager = TrackLifecycleManager("run-life", recovery_buffer_frames=0)
    manager.update([observation(0)], context(0))
    manager.update([], context(1))

    with pytest.raises(TrackingError, match="reused terminated"):
        manager.update([observation(2)], context(2))
