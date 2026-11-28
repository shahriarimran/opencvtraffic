"""Tests for Stage 4 artifact schemas and atomic publication."""

from __future__ import annotations

from pathlib import Path

import pyarrow.parquet as pq
import pytest

from traffic_junction.domain.enums import (
    AssignmentStatus,
    CoordinateSystem,
    GateSide,
    MotionState,
    TravelDirection,
)
from traffic_junction.domain.exceptions import ArtifactStorageError
from traffic_junction.domain.models import GateState, SceneAssignment, TrajectoryPoint
from traffic_junction.storage import scene_artifact as artifact_module
from traffic_junction.storage.scene_artifact import (
    GATE_STATE_SCHEMA,
    SCENE_ASSIGNMENT_SCHEMA,
    TRAJECTORY_POINT_SCHEMA,
    GateStateArtifactWriter,
    SceneAssignmentArtifactWriter,
    TrajectoryPointArtifactWriter,
)


def _assignment() -> SceneAssignment:
    return SceneAssignment(
        run_id="run",
        frame_index=0,
        timestamp_s=0,
        track_id="car:1",
        representative_x=10,
        representative_y=20,
        coordinate_system=CoordinateSystem.PIXEL,
        assignment_status=AssignmentStatus.PARTIAL,
        zone_ids=[],
    )


def _trajectory() -> TrajectoryPoint:
    return TrajectoryPoint(
        run_id="run",
        frame_index=0,
        timestamp_s=0,
        track_id="car:1",
        representative_x=10,
        representative_y=20,
        sample_count=1,
        elapsed_s=0,
        displacement_px=0,
        motion_state=MotionState.UNKNOWN,
        travel_direction=TravelDirection.UNKNOWN,
        direction_valid=False,
        direction_reason="insufficient_history",
    )


def _gate_state() -> GateState:
    return GateState(
        run_id="run",
        frame_index=0,
        timestamp_s=0,
        track_id="car:1",
        gate_id="gate",
        signed_distance_px=-1,
        projection_fraction=0.5,
        within_segment_extent=True,
        within_proximity_buffer=True,
        side=GateSide.NEGATIVE,
        relevance_scope="unscoped",
    )


@pytest.mark.parametrize(
    ("writer_type", "value", "schema"),
    [
        (SceneAssignmentArtifactWriter, _assignment(), SCENE_ASSIGNMENT_SCHEMA),
        (TrajectoryPointArtifactWriter, _trajectory(), TRAJECTORY_POINT_SCHEMA),
        (GateStateArtifactWriter, _gate_state(), GATE_STATE_SCHEMA),
    ],
)
def test_stage_four_writer_round_trips_exact_schema_and_rows(
    writer_type: type[
        SceneAssignmentArtifactWriter
        | TrajectoryPointArtifactWriter
        | GateStateArtifactWriter
    ],
    value: SceneAssignment | TrajectoryPoint | GateState,
    schema: object,
    tmp_path: Path,
) -> None:
    writer = writer_type(tmp_path)
    with writer:
        writer.write_batch([value])  # type: ignore[arg-type]

    parquet = pq.ParquetFile(writer.target_path)
    assert parquet.metadata.num_rows == 1
    assert parquet.schema_arrow.equals(schema, check_metadata=True)


@pytest.mark.parametrize(
    "writer_type",
    [
        SceneAssignmentArtifactWriter,
        TrajectoryPointArtifactWriter,
        GateStateArtifactWriter,
    ],
)
def test_empty_stage_four_artifact_is_valid(
    writer_type: type[
        SceneAssignmentArtifactWriter
        | TrajectoryPointArtifactWriter
        | GateStateArtifactWriter
    ],
    tmp_path: Path,
) -> None:
    writer = writer_type(tmp_path)
    with writer:
        pass

    assert pq.ParquetFile(writer.target_path).metadata.num_rows == 0


def test_stage_four_writer_refuses_collision(tmp_path: Path) -> None:
    writer = SceneAssignmentArtifactWriter(tmp_path)
    writer.target_path.write_bytes(b"existing")

    with pytest.raises(ArtifactStorageError, match="will not be overwritten"):
        with writer:
            pass

    assert writer.target_path.read_bytes() == b"existing"


def test_stage_four_validation_failure_removes_candidate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    writer = GateStateArtifactWriter(tmp_path)

    def reject(*_: object, **__: object) -> None:
        raise ArtifactStorageError("read-back failed")

    monkeypatch.setattr(artifact_module, "validate_parquet_candidate", reject)
    with pytest.raises(ArtifactStorageError, match="read-back failed"):
        with writer:
            writer.write_batch([_gate_state()])

    assert not writer.target_path.exists()
    assert not writer.temporary_path.exists()


def test_stage_four_schema_has_no_event_or_count_fields() -> None:
    names = {
        *SCENE_ASSIGNMENT_SCHEMA.names,
        *TRAJECTORY_POINT_SCHEMA.names,
        *GATE_STATE_SCHEMA.names,
    }
    assert names.isdisjoint(
        {
            "crossed",
            "counted",
            "countable",
            "movement",
            "left_turn",
            "through",
            "right_turn",
        }
    )
