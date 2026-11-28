"""Immutable Stage 7 replay from canonical Stage 6 demand artifacts."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar

import pyarrow.parquet as pq
from pydantic import BaseModel, ValidationError

from traffic_junction import __version__
from traffic_junction.aggregation.models import (
    AGGREGATION_SCHEMA_VERSION,
    CrossingIntervalCount,
    MovementDemand,
    PcuDemand,
)
from traffic_junction.domain.exceptions import ArtifactStorageError
from traffic_junction.domain.models import (
    AggregationManifest,
    AggregationRunSummary,
    RunManifest,
)
from traffic_junction.engineering.configuration import (
    EngineeringAssessmentConfiguration,
    engineering_configuration_sha256,
    load_engineering_assessment_configuration,
)
from traffic_junction.engineering.demand_selection import select_design_demand
from traffic_junction.engineering.inputs import build_method_inputs
from traffic_junction.engineering.methods.seaa3842_pretimed import (
    SEAA3842PreTimedSignalMethod,
)
from traffic_junction.engineering.models import (
    ENGINEERING_SCHEMA_VERSION,
    EngineeringManifest,
    EngineeringRunSummary,
    EngineeringSourceReference,
    JunctionAssessment,
)
from traffic_junction.reporting.timing_diagram import (
    TIMING_CSV_FILENAME,
    TIMING_PNG_FILENAME,
    write_timing_diagram,
)
from traffic_junction.storage.aggregation_artifact import (
    INTERVAL_COUNT_FILENAME,
    INTERVAL_COUNT_SCHEMA,
    MOVEMENT_DEMAND_FILENAME,
    MOVEMENT_DEMAND_SCHEMA,
    PCU_DEMAND_FILENAME,
    PCU_DEMAND_SCHEMA,
)
from traffic_junction.storage.artifact_store import LocalArtifactStore, generate_run_id
from traffic_junction.storage.engineering_artifact import (
    DESIGN_DEMAND_FILENAME,
    DESIGN_DEMAND_SCHEMA,
    ENGINEERING_WARNINGS_FILENAME,
    ENGINEERING_WARNINGS_SCHEMA,
    FLOW_RATIO_FILENAME,
    FLOW_RATIO_SCHEMA,
    LANE_GROUP_CAPACITY_FILENAME,
    LANE_GROUP_CAPACITY_SCHEMA,
    LANE_GROUP_DEMAND_FILENAME,
    LANE_GROUP_DEMAND_SCHEMA,
    PHASE_RESULTS_FILENAME,
    PHASE_RESULTS_SCHEMA,
    SATURATION_FLOW_FILENAME,
    SATURATION_FLOW_SCHEMA,
    model_rows,
    write_engineering_parquet,
)
from traffic_junction.storage.parquet_validation import validate_parquet_candidate
from traffic_junction.video_io.checksum import calculate_file_sha256

ENGINEERING_MANIFEST_FILENAME = "engineering_manifest.json"
ENGINEERING_SOURCE_REFERENCE_FILENAME = "engineering_source_reference.json"
RESOLVED_ENGINEERING_FILENAME = "resolved_engineering.yaml"
ENGINEERING_SUMMARY_FILENAME = "engineering_summary.json"
CYCLE_RESULTS_FILENAME = "cycle_results.json"
RESERVE_CAPACITY_FILENAME = "reserve_capacity.json"
TIMING_PLAN_FILENAME = "timing_plan.json"
ModelType = TypeVar("ModelType", bound=BaseModel)


@dataclass(frozen=True, slots=True)
class EngineeringReprocessResult:
    derived_run_id: str
    parent_run_id: str
    output_directory: Path
    manifest_path: Path
    summary_path: Path
    summary: EngineeringRunSummary
    assessment: JunctionAssessment


@dataclass(frozen=True, slots=True)
class _AggregationSource:
    run_id: str
    directory: Path
    manifest_path: Path
    manifest_name: str
    movement_rows: int
    pcu_rows: int
    interval_rows: int
    checksums: dict[str, str]


class EngineeringReprocessService:
    """Assess a Stage 6 run without importing any upstream processors."""

    def __init__(
        self, *, run_id_factory: Callable[[], str] = generate_run_id
    ) -> None:
        self._run_id_factory = run_id_factory

    def reprocess(
        self,
        run_directory: str | Path,
        engineering_config_path: str | Path,
        output_directory: str | Path,
    ) -> EngineeringReprocessResult:
        source = _resolve_aggregation_source(Path(run_directory))
        configuration = load_engineering_assessment_configuration(
            engineering_config_path
        )
        config_sha = engineering_configuration_sha256(configuration)
        movement_path = source.directory / MOVEMENT_DEMAND_FILENAME
        pcu_path = source.directory / PCU_DEMAND_FILENAME
        interval_path = source.directory / INTERVAL_COUNT_FILENAME
        for path, schema, rows, label in (
            (movement_path, MOVEMENT_DEMAND_SCHEMA, source.movement_rows, "movement demand"),
            (pcu_path, PCU_DEMAND_SCHEMA, source.pcu_rows, "PCU demand"),
            (interval_path, INTERVAL_COUNT_SCHEMA, source.interval_rows, "interval counts"),
        ):
            validate_parquet_candidate(
                path,
                expected_schema=schema,
                expected_row_count=rows,
                artifact_label=label,
            )
            expected = source.checksums.get(path.name)
            if expected is None:
                raise ArtifactStorageError(
                    f"Parent Stage 6 manifest lacks checksum for {path.name}."
                )
            if calculate_file_sha256(path) != expected:
                raise ArtifactStorageError(
                    f"Parent checksum mismatch for {path.name}."
                )
        movements = _read_rows(movement_path, MovementDemand)
        pcu = _read_rows(pcu_path, PcuDemand)
        intervals = _read_rows(interval_path, CrossingIntervalCount)
        _validate_demand_order(movements, "movement demand")
        _validate_pcu_order(pcu)
        demand = select_design_demand(
            movements, pcu, configuration.design_period, intervals
        )
        geometry, signal_plan, assumptions = build_method_inputs(configuration)
        assessment = SEAA3842PreTimedSignalMethod().assess(
            demand, geometry, signal_plan, assumptions
        )
        run_id = self._run_id_factory()
        if not isinstance(run_id, str) or not run_id:
            raise ArtifactStorageError(
                "Derived engineering run ID factory returned an invalid value."
            )
        store = LocalArtifactStore(output_directory)
        derived: Path | None = None
        try:
            derived = store.create_run_directory(run_id)
            reference = EngineeringSourceReference(
                source_run_id=source.run_id,
                source_run_directory=str(source.directory),
                source_manifest_name=source.manifest_name,
                source_manifest_sha256=calculate_file_sha256(
                    source.manifest_path
                ),
                movement_demand_sha256=calculate_file_sha256(movement_path),
                pcu_demand_sha256=calculate_file_sha256(pcu_path),
                interval_counts_sha256=calculate_file_sha256(interval_path),
            )
            store.write_json(
                derived, ENGINEERING_SOURCE_REFERENCE_FILENAME, reference
            )
            store.write_yaml(
                derived, RESOLVED_ENGINEERING_FILENAME, configuration
            )
            row_counts = _write_parquet_artifacts(derived, assessment)
            store.write_json(
                derived, CYCLE_RESULTS_FILENAME, assessment.cycle_selection
            )
            store.write_json(
                derived, RESERVE_CAPACITY_FILENAME, assessment.reserve_capacity
            )
            store.write_json(
                derived, TIMING_PLAN_FILENAME, assessment.timing_plan
            )
            write_timing_diagram(derived, assessment.timing_plan)
            summary = _build_summary(assessment, configuration, config_sha, row_counts)
            summary_path = store.write_json(
                derived, ENGINEERING_SUMMARY_FILENAME, summary
            )
            generated = [
                ENGINEERING_SOURCE_REFERENCE_FILENAME,
                RESOLVED_ENGINEERING_FILENAME,
                DESIGN_DEMAND_FILENAME,
                LANE_GROUP_DEMAND_FILENAME,
                SATURATION_FLOW_FILENAME,
                FLOW_RATIO_FILENAME,
                PHASE_RESULTS_FILENAME,
                LANE_GROUP_CAPACITY_FILENAME,
                CYCLE_RESULTS_FILENAME,
                RESERVE_CAPACITY_FILENAME,
                TIMING_PLAN_FILENAME,
                TIMING_CSV_FILENAME,
                TIMING_PNG_FILENAME,
                ENGINEERING_WARNINGS_FILENAME,
                ENGINEERING_SUMMARY_FILENAME,
                ENGINEERING_MANIFEST_FILENAME,
            ]
            checksums = {
                filename: calculate_file_sha256(derived / filename)
                for filename in generated
                if filename != ENGINEERING_MANIFEST_FILENAME
            }
            manifest = EngineeringManifest(
                derived_run_id=run_id,
                parent_run_id=source.run_id,
                created_at_utc=datetime.now(UTC).isoformat(),
                methodology_id=assessment.methodology_id,
                methodology_version=assessment.methodology_version,
                software_version=__version__,
                scenario_id=assessment.scenario_id,
                design_status=assessment.design_status,
                perception_artifacts_reused=True,
                scene_artifacts_reused=True,
                event_artifacts_reused=True,
                aggregation_artifacts_reused=True,
                source_reference=ENGINEERING_SOURCE_REFERENCE_FILENAME,
                resolved_engineering=RESOLVED_ENGINEERING_FILENAME,
                engineering_configuration_sha256=config_sha,
                engineering_summary=ENGINEERING_SUMMARY_FILENAME,
                generated_artifacts=generated,
                artifact_checksums=checksums,
                schema_versions={
                    "source_aggregation": AGGREGATION_SCHEMA_VERSION,
                    "engineering": ENGINEERING_SCHEMA_VERSION,
                },
                warnings=[warning.message for warning in assessment.warnings],
            )
            manifest_path = store.write_json(
                derived, ENGINEERING_MANIFEST_FILENAME, manifest
            )
        except (Exception, KeyboardInterrupt):
            if derived is not None:
                store.cleanup_run_directory(derived)
            raise
        return EngineeringReprocessResult(
            run_id,
            source.run_id,
            derived,
            manifest_path,
            summary_path,
            summary,
            assessment,
        )


def _write_parquet_artifacts(
    directory: Path, assessment: JunctionAssessment
) -> dict[str, int]:
    critical = {
        row.phase_id: row for row in assessment.phase_critical_ratios
    }
    timing = {row.phase_id: row for row in assessment.phase_timings}
    phase_rows: list[dict[str, object]] = []
    for green in assessment.phase_greens:
        row = green.model_dump(mode="json")
        row.pop("provenance")
        row.pop("design_step")
        critical_row = critical[green.phase_id]
        timing_row = timing[green.phase_id]
        row.update(
            {
                "critical_lane_group_id": critical_row.critical_lane_group_id,
                "critical_flow_ratio": critical_row.critical_flow_ratio,
                "actual_phase_allocation_s": (
                    timing_row.actual_phase_allocation_s
                ),
                "displayed_green_s": timing_row.displayed_green_s,
                "amber_s": timing_row.amber_s,
                "all_red_s": timing_row.all_red_s,
                "intergreen_s": timing_row.intergreen_s,
                "startup_lost_time_s": timing_row.startup_lost_time_s,
                "effective_red_s": timing_row.effective_red_s,
                "minimum_displayed_green_s": (
                    timing_row.minimum_displayed_green_s
                ),
                "displayed_green_deficit_s": (
                    timing_row.displayed_green_deficit_s
                ),
                "meets_minimum_displayed_green": (
                    timing_row.meets_minimum_displayed_green
                ),
                "conversion_policy": timing_row.conversion_policy,
            }
        )
        phase_rows.append(row)
    specifications = [
        (
            DESIGN_DEMAND_FILENAME,
            DESIGN_DEMAND_SCHEMA,
            model_rows(
                assessment.demand.movements,
                json_fields=("source_grouping_keys",),
            ),
        ),
        (
            LANE_GROUP_DEMAND_FILENAME,
            LANE_GROUP_DEMAND_SCHEMA,
            model_rows(
                assessment.lane_group_demand,
                json_fields=("movement_definition_ids",),
            ),
        ),
        (
            SATURATION_FLOW_FILENAME,
            SATURATION_FLOW_SCHEMA,
            model_rows(assessment.saturation_flows),
        ),
        (
            FLOW_RATIO_FILENAME,
            FLOW_RATIO_SCHEMA,
            model_rows(assessment.flow_ratios),
        ),
        (PHASE_RESULTS_FILENAME, PHASE_RESULTS_SCHEMA, phase_rows),
        (
            LANE_GROUP_CAPACITY_FILENAME,
            LANE_GROUP_CAPACITY_SCHEMA,
            model_rows(assessment.capacities),
        ),
        (
            ENGINEERING_WARNINGS_FILENAME,
            ENGINEERING_WARNINGS_SCHEMA,
            model_rows(assessment.warnings),
        ),
    ]
    counts: dict[str, int] = {}
    for filename, schema, rows in specifications:
        write_engineering_parquet(directory, filename, schema, rows)
        counts[filename] = len(rows)
    return counts


def _build_summary(
    assessment: JunctionAssessment,
    configuration: EngineeringAssessmentConfiguration,
    config_sha: str,
    row_counts: dict[str, int],
) -> EngineeringRunSummary:
    return EngineeringRunSummary(
        methodology_id=assessment.methodology_id,
        methodology_version=assessment.methodology_version,
        scenario_id=assessment.scenario_id,
        source_run_id=assessment.source_run_id,
        selected_interval_start_s=assessment.demand.interval_start_s,
        selected_interval_end_s=assessment.demand.interval_end_s,
        selected_demand_veh_h=assessment.demand.total_demand_veh_h,
        selected_demand_pcu_h=assessment.demand.total_demand_pcu_h,
        unresolved_demand_pcu_h=assessment.demand.unresolved_demand_pcu_h,
        lane_group_count=len(assessment.lane_group_demand),
        phase_count=len(assessment.phase_greens),
        saturation_flow_rows=len(assessment.saturation_flows),
        flow_ratio_rows=len(assessment.flow_ratios),
        sum_critical_flow_ratios=assessment.sum_critical_flow_ratios,
        total_lost_time_s=assessment.lost_time.total_lost_time_s,
        maximum_practical_flow_ratio=(
            assessment.reserve_capacity.maximum_practical_flow_ratio
        ),
        practical_flow_ratio=assessment.reserve_capacity.practical_flow_ratio,
        reserve_capacity_percent=(
            assessment.reserve_capacity.reserve_capacity_percent
        ),
        optimum_cycle_s=assessment.cycle_selection.optimum_cycle.unrounded_value_s,
        minimum_cycle_configured_s=(
            assessment.cycle_selection.minimum_cycle.value_s
        ),
        practical_cycle_configured_s=(
            assessment.cycle_selection.practical_cycle.value_s
        ),
        selected_cycle_s=assessment.cycle_selection.selected_cycle_s,
        available_effective_green_s=assessment.available_effective_green_s,
        phase_green_rows=len(assessment.phase_greens),
        capacity_rows=len(assessment.capacities),
        controlling_lane_group_id=assessment.controlling_lane_group_id,
        maximum_degree_of_saturation=(
            assessment.maximum_degree_of_saturation
        ),
        timing_plan_validation_status=(
            assessment.timing_plan.validation_status
        ),
        warning_count=len(assessment.warnings),
        pedestrian_assessment_status=(
            configuration.junction.pedestrian_assessment_status
        ),
        assumptions_count=len(assessment.assumptions),
        artifact_row_counts=row_counts,
        configuration_sha256=config_sha,
        status=assessment.status,
        warnings=[warning.message for warning in assessment.warnings],
    )


def _resolve_aggregation_source(directory: Path) -> _AggregationSource:
    if not directory.is_dir():
        raise ArtifactStorageError(
            f"Parent Stage 6 run directory does not exist: {directory}"
        )
    aggregation_manifest_path = directory / "aggregation_manifest.json"
    if aggregation_manifest_path.is_file():
        aggregation_manifest = _read_model(
            aggregation_manifest_path,
            AggregationManifest,
            "aggregation manifest",
        )
        if aggregation_manifest.derived_run_id != directory.name:
            raise ArtifactStorageError(
                "Aggregation manifest run ID does not match its directory."
            )
        summary = _read_model(
            directory / aggregation_manifest.aggregation_summary,
            AggregationRunSummary,
            "aggregation summary",
        )
        return _AggregationSource(
            aggregation_manifest.derived_run_id,
            directory,
            aggregation_manifest_path,
            aggregation_manifest_path.name,
            summary.movement_demand_rows,
            summary.pcu_demand_rows,
            summary.interval_count_rows,
            aggregation_manifest.artifact_checksums,
        )
    manifest_path = directory / "manifest.json"
    run_manifest = _read_model(manifest_path, RunManifest, "run manifest")
    if run_manifest.analysis_run.run_id != directory.name:
        raise ArtifactStorageError(
            "Run manifest ID does not match its directory."
        )
    if run_manifest.aggregation is None:
        raise ArtifactStorageError(
            "Parent run does not declare completed Stage 6 aggregation."
        )
    summary = run_manifest.aggregation
    return _AggregationSource(
        run_manifest.analysis_run.run_id,
        directory,
        manifest_path,
        manifest_path.name,
        summary.movement_demand_rows,
        summary.pcu_demand_rows,
        summary.interval_count_rows,
        run_manifest.artifact_checksums,
    )


def _read_model(
    path: Path, model: type[ModelType], label: str
) -> ModelType:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return model.model_validate(data)
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        raise ArtifactStorageError(f"Invalid {label} {path}: {exc}") from exc


def _read_rows(path: Path, model: type[ModelType]) -> list[ModelType]:
    rows: list[ModelType] = []
    for batch in pq.ParquetFile(path).iter_batches(batch_size=4096):
        for raw in batch.to_pylist():
            try:
                rows.append(model.model_validate(raw))
            except ValidationError as exc:
                raise ArtifactStorageError(
                    f"Invalid canonical row in {path}: {exc}"
                ) from exc
    return rows


def _validate_demand_order(rows: list[MovementDemand], label: str) -> None:
    keys = [
        (
            row.interval_duration_s,
            row.interval_index,
            row.movement_definition_id or "",
            row.vehicle_class.value,
        )
        for row in rows
    ]
    if len(keys) != len(set(keys)):
        raise ArtifactStorageError(f"Parent {label} contains duplicate grouping keys.")


def _validate_pcu_order(rows: list[PcuDemand]) -> None:
    keys = [
        (
            row.grouping_type,
            row.dimension_scope,
            row.interval_duration_s or -1,
            row.interval_index or -1,
            row.movement_definition_id or "",
            row.vehicle_class.value,
        )
        for row in rows
    ]
    if len(keys) != len(set(keys)):
        raise ArtifactStorageError(
            "Parent PCU demand contains duplicate grouping keys."
        )


__all__ = [
    "ENGINEERING_MANIFEST_FILENAME",
    "EngineeringReprocessResult",
    "EngineeringReprocessService",
]
