"""Immutable Stage 6 to Stage 7 replay integration."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from traffic_junction.aggregation.models import (
    CrossingIntervalCount,
    FlowRateBasis,
    MovementDemand,
    PcuDemand,
)
from traffic_junction.domain.enums import (
    MovementStatus,
    MovementType,
    VehicleClass,
)
from traffic_junction.domain.exceptions import ArtifactStorageError
from traffic_junction.domain.models import (
    AggregationManifest,
    AggregationRunSummary,
)
from traffic_junction.orchestration.reprocess_engineering import (
    ENGINEERING_MANIFEST_FILENAME,
    EngineeringReprocessService,
)
from traffic_junction.storage.aggregation_artifact import (
    INTERVAL_COUNT_FILENAME,
    MOVEMENT_DEMAND_FILENAME,
    PCU_DEMAND_FILENAME,
    IntervalCountArtifactWriter,
    MovementDemandArtifactWriter,
    PcuDemandArtifactWriter,
)
from traffic_junction.storage.artifact_store import LocalArtifactStore
from traffic_junction.video_io.checksum import calculate_file_sha256

ROOT = Path(__file__).parents[2]
CONFIG = (
    ROOT / "configs" / "engineering" / "synthetic_stage6_smoke.yaml"
)


def _stage6_run(tmp_path: Path) -> Path:
    store = LocalArtifactStore(tmp_path / "aggregation")
    directory = store.create_run_directory("stage6")
    interval = CrossingIntervalCount(
        run_id="stage6",
        interval_duration_s=900,
        interval_index=0,
        interval_start_s=0,
        interval_end_s=900,
        observed_start_s=0,
        observed_end_s=900,
        coverage_s=900,
        coverage_fraction=1,
        is_partial=False,
        aggregation_level="total",
        dimension_scope="total",
        observed_count=100,
        equivalent_flow_rate_veh_h=400,
        flow_rate_basis=FlowRateBasis.COMPLETE_INTERVAL,
    )
    movement = MovementDemand(
        run_id="stage6",
        interval_duration_s=900,
        interval_index=0,
        interval_start_s=0,
        interval_end_s=900,
        coverage_s=900,
        coverage_fraction=1,
        is_partial=False,
        movement_definition_id="through-1",
        origin_zone_id="entry",
        destination_zone_id="exit",
        origin_approach_id="approach-1",
        destination_approach_id="approach-2",
        movement_type=MovementType.THROUGH,
        vehicle_class=VehicleClass.CAR,
        movement_status_scope=MovementStatus.COMPLETE,
        observed_count=100,
        equivalent_flow_rate_veh_h=400,
        flow_rate_basis=FlowRateBasis.COMPLETE_INTERVAL,
    )
    pcu = PcuDemand(
        run_id="stage6",
        grouping_type="movement",
        dimension_scope="through-1",
        interval_duration_s=900,
        interval_index=0,
        approach_id="approach-1",
        movement_definition_id="through-1",
        vehicle_class=VehicleClass.CAR,
        vehicle_count=100,
        pcu_factor=1,
        pcu_contribution=100,
        truck_sensitivity_factor=1,
        truck_sensitivity_contribution=100,
        equivalent_flow_rate_pcu_h=400,
        excluded_from_pcu=False,
        roadway_context="urban",
        pcu_methodology_id="test",
    )
    with IntervalCountArtifactWriter(directory) as writer:
        writer.write_batch([interval])
    with MovementDemandArtifactWriter(directory) as writer:
        writer.write_batch([movement])
    with PcuDemandArtifactWriter(directory) as writer:
        writer.write_batch([pcu])
    summary = AggregationRunSummary(
        aggregation_schema_version="1.0.0",
        configured_interval_durations_s=[900],
        accepted_crossing_event_input_rows=100,
        accepted_complete_movement_event_input_rows=100,
        excluded_incomplete_movement_rows=0,
        interval_count_rows=1,
        movement_demand_rows=1,
        headway_observation_rows=0,
        valid_headway_rows=0,
        travel_time_observation_rows=0,
        valid_travel_time_rows=0,
        pcu_demand_rows=1,
        statistics_rows=0,
        diagnostics_rows=0,
        total_accepted_crossing_events=100,
        total_complete_movements=100,
        total_pcu_demand=100,
        partial_interval_count=0,
        missing_pcu_factor_count=0,
        source_run_id="stage5",
        aggregation_configuration_sha256="0" * 64,
    )
    summary_path = store.write_json(
        directory, "aggregation_summary.json", summary
    )
    store.write_json(directory, "source.json", {"source": "synthetic"})
    store.write_yaml(directory, "resolved_aggregation.yaml", {"test": True})
    checksums = {
        filename: calculate_file_sha256(directory / filename)
        for filename in (
            INTERVAL_COUNT_FILENAME,
            MOVEMENT_DEMAND_FILENAME,
            PCU_DEMAND_FILENAME,
        )
    }
    manifest = AggregationManifest(
        derived_run_id="stage6",
        parent_run_id="stage5",
        created_at_utc=datetime.now(UTC),
        perception_artifacts_reused=True,
        scene_artifacts_reused=True,
        event_artifacts_reused=True,
        source_run_reference="source.json",
        aggregation_summary=summary_path.name,
        resolved_aggregation="resolved_aggregation.yaml",
        aggregation_configuration_sha256="0" * 64,
        generated_artifacts=[
            INTERVAL_COUNT_FILENAME,
            MOVEMENT_DEMAND_FILENAME,
            PCU_DEMAND_FILENAME,
            summary_path.name,
            "aggregation_manifest.json",
        ],
        artifact_checksums=checksums,
        schema_versions={
            "interval_counts": "1.0.0",
            "movement_demand": "1.0.0",
            "pcu_demand": "1.0.0",
        },
    )
    store.write_json(directory, "aggregation_manifest.json", manifest)
    return directory


def test_engineering_replay_is_immutable_and_complete(tmp_path: Path) -> None:
    parent = _stage6_run(tmp_path)
    parent_hashes = {
        path.name: calculate_file_sha256(path)
        for path in parent.iterdir()
        if path.is_file()
    }
    result = EngineeringReprocessService(
        run_id_factory=lambda: "stage7"
    ).reprocess(parent, CONFIG, tmp_path / "engineering")
    assert result.parent_run_id == "stage6"
    assert result.summary.selected_demand_pcu_h == 400
    assert result.summary.phase_count == 2
    assert result.summary.timing_plan_validation_status == "valid"
    expected = {
        "resolved_engineering.yaml",
        "design_demand.parquet",
        "lane_group_demand.parquet",
        "saturation_flow_results.parquet",
        "flow_ratio_results.parquet",
        "phase_results.parquet",
        "lane_group_capacity.parquet",
        "cycle_results.json",
        "reserve_capacity.json",
        "timing_plan.json",
        "timing_diagram.csv",
        "timing_diagram.png",
        "engineering_warnings.parquet",
        "engineering_summary.json",
        ENGINEERING_MANIFEST_FILENAME,
    }
    assert expected <= {path.name for path in result.output_directory.iterdir()}
    assert pq.read_table(
        result.output_directory / "engineering_warnings.parquet"
    ).num_rows == 1
    manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
    assert manifest["parent_run_id"] == "stage6"
    assert manifest["aggregation_artifacts_reused"] is True
    assert ENGINEERING_MANIFEST_FILENAME not in manifest["artifact_checksums"]
    assert parent_hashes == {
        path.name: calculate_file_sha256(path)
        for path in parent.iterdir()
        if path.is_file()
    }
    with pytest.raises(ArtifactStorageError, match="already exists"):
        EngineeringReprocessService(
            run_id_factory=lambda: "stage7"
        ).reprocess(parent, CONFIG, tmp_path / "engineering")


def test_replay_source_contains_no_upstream_processor_imports() -> None:
    source = (
        ROOT
        / "src"
        / "traffic_junction"
        / "orchestration"
        / "reprocess_engineering.py"
    ).read_text(encoding="utf-8")
    for forbidden in (
        "YoloDetector",
        "ByteTrack",
        "FrameStream",
        "SceneProcessor",
        "EventProcessor",
        "AggregationProcessor",
    ):
        assert forbidden not in source
