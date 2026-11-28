"""Nonzero synthetic Stage 5 to Stage 6 replay integration."""

from __future__ import annotations

from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path

import pyarrow.parquet as pq

from traffic_junction.domain.enums import (
    AnalysisStatus,
    CoordinateSystem,
    CrossingDirection,
    MovementStatus,
    MovementType,
    TravelDirection,
    VehicleClass,
)
from traffic_junction.domain.models import (
    AnalysisRun,
    CrossingEvent,
    EventRunSummary,
    MovementEvent,
    RunManifest,
    VideoMetadata,
)
from traffic_junction.orchestration.reprocess_aggregation import (
    AggregateReprocessService,
)
from traffic_junction.storage.event_artifact import (
    CROSSING_EVENT_FILENAME,
    CROSSING_EVENT_SCHEMA_VERSION,
    EVENT_DIAGNOSTIC_SCHEMA_VERSION,
    MOVEMENT_EVENT_FILENAME,
    MOVEMENT_EVENT_SCHEMA_VERSION,
    ZONE_EVENT_FILENAME,
    ZONE_EVENT_SCHEMA_VERSION,
    CrossingEventArtifactWriter,
    MovementEventArtifactWriter,
    ZoneEventArtifactWriter,
)
from traffic_junction.video_io.checksum import calculate_file_sha256


def _crossing(event_id: str, timestamp_s: float) -> CrossingEvent:
    return CrossingEvent(
        run_id="synthetic-stage5",
        event_id=event_id,
        event_key=event_id,
        track_id=f"track-{event_id}",
        vehicle_class=VehicleClass.CAR,
        gate_id="gate-1",
        crossing_direction=CrossingDirection.NEGATIVE_TO_POSITIVE,
        travel_direction=TravelDirection.TOWARD_JUNCTION,
        event_frame_index=int(timestamp_s),
        event_timestamp_s=timestamp_s,
        crossing_x=10,
        crossing_y=20,
        coordinate_system=CoordinateSystem.PIXEL,
        previous_frame_index=int(timestamp_s) - 1,
        current_frame_index=int(timestamp_s),
        previous_signed_distance_px=-1,
        current_signed_distance_px=1,
        gate_projection_fraction=0.5,
        confidence=0.9,
        origin_approach_id="approach-1",
        lane_id="lane-1",
    )


def _movement() -> MovementEvent:
    return MovementEvent(
        run_id="synthetic-stage5",
        event_id="movement-1",
        event_key="movement-1",
        track_id="track-movement",
        vehicle_class=VehicleClass.CAR,
        movement_definition_id="through-1",
        movement_type=MovementType.THROUGH,
        movement_status=MovementStatus.COMPLETE,
        origin_zone_id="entry-1",
        destination_zone_id="exit-1",
        origin_approach_id="approach-1",
        destination_approach_id="approach-2",
        event_frame_index=300,
        event_timestamp_s=300,
        started_frame_index=250,
        started_timestamp_s=250,
        travel_time_s=50,
        confidence=0.9,
    )


def test_nonzero_aggregate_replay_preserves_parent_and_publishes_last(
    tmp_path: Path,
) -> None:
    parent = tmp_path / "synthetic-stage5"
    parent.mkdir()
    crossings = [_crossing(f"crossing-{index}", float(index * 100)) for index in range(1, 5)]
    movement = _movement()
    with ExitStack() as stack:
        crossing_writer = stack.enter_context(CrossingEventArtifactWriter(parent))
        movement_writer = stack.enter_context(MovementEventArtifactWriter(parent))
        zone_writer = stack.enter_context(ZoneEventArtifactWriter(parent))
        crossing_writer.write_batch(crossings)
        movement_writer.write_batch([movement])
        zone_writer.write_batch([])

    metadata = VideoMetadata(
        video_id="synthetic-video",
        source_path="synthetic.mp4",
        checksum_sha256="a" * 64,
        width_px=640,
        height_px=360,
        fps=1,
        frame_count=3600,
        duration_s=3600,
        file_size_bytes=0,
    )
    (parent / "video_metadata.json").write_text(
        metadata.model_dump_json(indent=2), encoding="utf-8"
    )
    event_summary = EventRunSummary(
        crossing_event_row_count=len(crossings),
        zone_event_row_count=0,
        movement_event_row_count=1,
        diagnostic_row_count=0,
        accepted_crossing_count=len(crossings),
        complete_movement_count=1,
        incomplete_movement_count=0,
        crossing_schema_version=CROSSING_EVENT_SCHEMA_VERSION,
        zone_schema_version=ZONE_EVENT_SCHEMA_VERSION,
        movement_schema_version=MOVEMENT_EVENT_SCHEMA_VERSION,
        diagnostic_schema_version=EVENT_DIAGNOSTIC_SCHEMA_VERSION,
    )
    checksum_paths = [
        CROSSING_EVENT_FILENAME,
        MOVEMENT_EVENT_FILENAME,
        ZONE_EVENT_FILENAME,
    ]
    manifest = RunManifest(
        analysis_run=AnalysisRun(
            run_id=parent.name,
            created_at_utc=datetime.now(UTC),
            status=AnalysisStatus.COMPLETED,
            video_id=metadata.video_id,
            video_path=metadata.source_path,
            scene_config_id="synthetic-scene",
            cv_config_id="synthetic-cv",
            engineering_config_id="synthetic-engineering",
            software_version="0.1.0a7",
            artifact_directory=str(parent),
        ),
        input_files={"video": metadata.source_path},
        configuration_files={},
        generated_artifacts=[*checksum_paths, "video_metadata.json", "manifest.json"],
        warnings=[],
        pipeline_stage_reached="traffic_event_extraction",
        created_at_utc=datetime.now(UTC),
        event_processing=event_summary,
        artifact_checksums={
            filename: calculate_file_sha256(parent / filename)
            for filename in checksum_paths
        },
    )
    (parent / "manifest.json").write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )
    parent_hashes = {
        path.name: calculate_file_sha256(path)
        for path in parent.iterdir()
        if path.is_file()
    }

    replay = AggregateReprocessService(
        run_id_factory=lambda: "synthetic-stage6"
    ).reprocess(
        parent,
        Path("configs/aggregation/default.yaml"),
        tmp_path / "aggregation",
    )

    assert replay.summary.accepted_crossing_event_input_rows == 4
    assert replay.summary.accepted_complete_movement_event_input_rows == 1
    assert replay.summary.headway_observation_rows == 3
    assert replay.summary.travel_time_observation_rows == 1
    assert replay.summary.total_pcu_demand == 4
    assert replay.summary.phf == 0.25
    assert pq.read_table(
        replay.output_directory / "interval_counts.parquet"
    ).num_rows > 0
    assert pq.read_table(
        replay.output_directory / "movement_demand.parquet"
    ).num_rows > 0
    assert parent_hashes == {
        path.name: calculate_file_sha256(path)
        for path in parent.iterdir()
        if path.is_file()
    }
    manifest_mtime = replay.manifest_path.stat().st_mtime_ns
    assert all(
        path == replay.manifest_path or path.stat().st_mtime_ns <= manifest_mtime
        for path in replay.output_directory.iterdir()
    )
