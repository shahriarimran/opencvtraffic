"""Tests for versioned tracking and lifecycle Parquet artifacts."""

from __future__ import annotations

from pathlib import Path

import pyarrow.parquet as pq
import pytest

from traffic_junction.domain.enums import (
    TrackingState,
    TrackLifecycleReason,
    VehicleClass,
)
from traffic_junction.domain.exceptions import ArtifactStorageError
from traffic_junction.domain.models import (
    BoundingBox,
    TrackLifecycleEvent,
    TrackObservation,
)
from traffic_junction.storage import track_artifact as artifact_module
from traffic_junction.storage.track_artifact import (
    TRACK_LIFECYCLE_SCHEMA,
    TRACK_SCHEMA,
    TrackArtifactWriter,
    TrackLifecycleArtifactWriter,
)


def observation(frame_index: int, track_id: str = "car:1") -> TrackObservation:
    return TrackObservation(
        run_id="run-artifact",
        frame_index=frame_index,
        timestamp_s=frame_index / 25,
        track_id=track_id,
        vehicle_class=VehicleClass.CAR,
        confidence=0.9,
        bbox=BoundingBox(x1=10, y1=20, x2=30, y2=50),
        representative_x=20,
        representative_y=50,
        tracking_state=TrackingState.ACTIVE,
        source_detection_id=f"run-artifact:{frame_index}:0",
    )


def lifecycle_event() -> TrackLifecycleEvent:
    return TrackLifecycleEvent(
        run_id="run-artifact",
        track_id="car:1",
        event_frame_index=1,
        event_timestamp_s=0.04,
        previous_state=TrackingState.ACTIVE,
        new_state=TrackingState.LOST,
        reason=TrackLifecycleReason.MISSING_DETECTION,
    )


def test_track_writer_has_stable_schema_across_multiple_bounded_batches(
    tmp_path: Path,
) -> None:
    with TrackArtifactWriter(tmp_path) as writer:
        writer.write_batch([observation(0)])
        writer.write_batch([])
        writer.write_batch([observation(1), observation(1, "car:2")])

    table = pq.read_table(writer.target_path)
    assert table.schema == TRACK_SCHEMA
    assert table.num_rows == 3
    assert table.column("tracking_state").to_pylist() == ["active"] * 3


def test_track_writer_publishes_valid_empty_artifact(tmp_path: Path) -> None:
    with TrackArtifactWriter(tmp_path) as writer:
        pass

    table = pq.read_table(writer.target_path)
    assert table.schema == TRACK_SCHEMA
    assert table.num_rows == 0


def test_lifecycle_writer_uses_separate_transition_schema(tmp_path: Path) -> None:
    with TrackLifecycleArtifactWriter(tmp_path) as writer:
        writer.write_batch([lifecycle_event()])

    table = pq.read_table(writer.target_path)
    assert table.schema == TRACK_LIFECYCLE_SCHEMA
    assert table.column("new_state").to_pylist() == ["lost"]
    assert writer.lost_event_count == 1


@pytest.mark.parametrize(
    "writer_type",
    [TrackArtifactWriter, TrackLifecycleArtifactWriter],
)
def test_tracking_writer_removes_temporary_file_on_failure(
    tmp_path: Path,
    writer_type: type[TrackArtifactWriter] | type[TrackLifecycleArtifactWriter],
) -> None:
    writer = writer_type(tmp_path)

    with pytest.raises(RuntimeError, match="pipeline failed"):
        with writer:
            raise RuntimeError("pipeline failed")

    assert not writer.target_path.exists()
    assert not writer.temporary_path.exists()


def test_tracking_writer_rejects_failed_readback_before_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    writer = TrackArtifactWriter(tmp_path)

    def reject_candidate(*_: object, **__: object) -> None:
        raise ArtifactStorageError("simulated readback failure")

    monkeypatch.setattr(
        artifact_module,
        "validate_parquet_candidate",
        reject_candidate,
    )

    with pytest.raises(ArtifactStorageError, match="readback failure"):
        with writer:
            writer.write_batch([observation(0)])

    assert not writer.target_path.exists()
    assert not writer.temporary_path.exists()
