"""Persistence tests for the canonical Stage 6 artifact family."""

from __future__ import annotations

from contextlib import ExitStack
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from traffic_junction.aggregation.configuration import AggregationConfiguration
from traffic_junction.aggregation.models import AggregationResult, ObservationWindow
from traffic_junction.aggregation.processor import AggregationProcessor
from traffic_junction.domain.enums import (
    CoordinateSystem,
    CrossingDirection,
    MovementStatus,
    MovementType,
    TravelDirection,
    VehicleClass,
)
from traffic_junction.domain.exceptions import ArtifactStorageError
from traffic_junction.domain.models import CrossingEvent, MovementEvent
from traffic_junction.reporting.aggregation_summary import write_demand_summary
from traffic_junction.storage.aggregation_artifact import (
    AGGREGATE_STATISTICS_SCHEMA,
    AGGREGATION_DIAGNOSTICS_SCHEMA,
    HEADWAY_SCHEMA,
    INTERVAL_COUNT_SCHEMA,
    MOVEMENT_DEMAND_SCHEMA,
    PCU_DEMAND_SCHEMA,
    TRAVEL_TIME_SCHEMA,
    AggregateStatisticsArtifactWriter,
    AggregationDiagnosticsArtifactWriter,
    HeadwayArtifactWriter,
    IntervalCountArtifactWriter,
    MovementDemandArtifactWriter,
    PcuDemandArtifactWriter,
    TravelTimeArtifactWriter,
)


def _crossing(
    event_id: str, time_s: float, vehicle_class: VehicleClass
) -> CrossingEvent:
    return CrossingEvent(
        run_id="artifact-run",
        event_id=event_id,
        event_key=event_id,
        track_id=f"track-{event_id}",
        vehicle_class=vehicle_class,
        gate_id="gate-1",
        crossing_direction=CrossingDirection.NEGATIVE_TO_POSITIVE,
        travel_direction=TravelDirection.TOWARD_JUNCTION,
        event_frame_index=int(time_s * 10),
        event_timestamp_s=time_s,
        crossing_x=10,
        crossing_y=20,
        coordinate_system=CoordinateSystem.PIXEL,
        previous_frame_index=int(time_s * 10) - 1,
        current_frame_index=int(time_s * 10),
        previous_signed_distance_px=-1,
        current_signed_distance_px=1,
        gate_projection_fraction=0.5,
        confidence=0.9,
        origin_approach_id="approach-1",
        lane_id="lane-1",
    )


def _movement(
    event_id: str, time_s: float, status: MovementStatus
) -> MovementEvent:
    return MovementEvent(
        run_id="artifact-run",
        event_id=event_id,
        event_key=event_id,
        track_id=f"track-{event_id}",
        vehicle_class=VehicleClass.CAR,
        movement_definition_id=(
            "movement-1" if status is MovementStatus.COMPLETE else None
        ),
        movement_type=MovementType.THROUGH,
        movement_status=status,
        origin_zone_id="origin",
        destination_zone_id="destination",
        origin_approach_id="approach-1",
        destination_approach_id="approach-2",
        event_frame_index=int(time_s * 10),
        event_timestamp_s=time_s,
        started_frame_index=0,
        started_timestamp_s=time_s - 5,
        travel_time_s=5,
        confidence=0.9,
    )


def _result() -> AggregationResult:
    data = AggregationConfiguration().model_dump(mode="json")
    data["intervals"]["durations_s"] = [300]
    processor = AggregationProcessor(AggregationConfiguration.model_validate(data))
    processor.process_crossing_event(_crossing("c1", 1, VehicleClass.CAR))
    processor.process_crossing_event(
        _crossing("c2", 3, VehicleClass.OTHER_VEHICLE)
    )
    processor.process_movement_event(_movement("m1", 10, MovementStatus.COMPLETE))
    processor.process_movement_event(
        _movement("m2", 12, MovementStatus.INCOMPLETE_DESTINATION)
    )
    return processor.finalize(
        ObservationWindow(run_id="artifact-run", start_s=0, end_s=300)
    )


def test_all_stage_six_writers_publish_exact_nonempty_schemas(
    tmp_path: Path,
) -> None:
    result = _result()
    specifications = [
        (IntervalCountArtifactWriter, INTERVAL_COUNT_SCHEMA, result.interval_counts),
        (MovementDemandArtifactWriter, MOVEMENT_DEMAND_SCHEMA, result.movement_demand),
        (HeadwayArtifactWriter, HEADWAY_SCHEMA, result.headways),
        (TravelTimeArtifactWriter, TRAVEL_TIME_SCHEMA, result.travel_times),
        (PcuDemandArtifactWriter, PCU_DEMAND_SCHEMA, result.pcu_demand),
        (
            AggregateStatisticsArtifactWriter,
            AGGREGATE_STATISTICS_SCHEMA,
            result.statistics,
        ),
        (
            AggregationDiagnosticsArtifactWriter,
            AGGREGATION_DIAGNOSTICS_SCHEMA,
            result.diagnostics,
        ),
    ]
    assert all(rows for _, _, rows in specifications)
    with ExitStack() as stack:
        writers = [
            stack.enter_context(writer_type(tmp_path))
            for writer_type, _, _ in specifications
        ]
        for writer, (_, _, rows) in zip(writers, specifications, strict=True):
            writer.write_batch(rows)
    for writer, (_, schema, rows) in zip(writers, specifications, strict=True):
        table = pq.read_table(writer.target_path)
        assert table.schema == schema
        assert table.num_rows == len(rows)
        assert not writer.temporary_path.exists()

    summary = write_demand_summary(tmp_path, result)
    lines = summary.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("interval_duration_min,")
    assert len(lines) > 1


def test_empty_artifact_is_valid_and_collision_is_immutable(tmp_path: Path) -> None:
    first = IntervalCountArtifactWriter(tmp_path)
    with first:
        first.write_batch([])
    table = pq.read_table(first.target_path)
    assert table.schema == INTERVAL_COUNT_SCHEMA
    assert table.num_rows == 0

    with pytest.raises(ArtifactStorageError, match="will not be overwritten"):
        with IntervalCountArtifactWriter(tmp_path):
            pass
