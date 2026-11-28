"""Immutable Stage 6 replay from canonical Stage 5 event artifacts."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, ValidationError

from traffic_junction.aggregation.configuration import (
    aggregation_configuration_sha256,
    load_aggregation_configuration,
)
from traffic_junction.aggregation.models import (
    AGGREGATION_SCHEMA_VERSION,
    AggregationResult,
    ObservationWindow,
)
from traffic_junction.aggregation.processor import AggregationProcessor
from traffic_junction.aggregation.summary import build_aggregation_summary
from traffic_junction.domain.exceptions import ArtifactStorageError
from traffic_junction.domain.models import (
    AggregationManifest,
    AggregationRunSummary,
    AggregationSourceRunReference,
    CrossingEvent,
    EventManifest,
    EventRunSummary,
    MovementEvent,
    RunManifest,
    VideoMetadata,
)
from traffic_junction.reporting.aggregation_summary import (
    DEMAND_SUMMARY_FILENAME,
    write_demand_summary,
)
from traffic_junction.storage.aggregation_artifact import (
    AGGREGATE_STATISTICS_FILENAME,
    AGGREGATION_DIAGNOSTICS_FILENAME,
    HEADWAY_FILENAME,
    INTERVAL_COUNT_FILENAME,
    MOVEMENT_DEMAND_FILENAME,
    PCU_DEMAND_FILENAME,
    TRAVEL_TIME_FILENAME,
    AggregateStatisticsArtifactWriter,
    AggregationDiagnosticsArtifactWriter,
    HeadwayArtifactWriter,
    IntervalCountArtifactWriter,
    MovementDemandArtifactWriter,
    PcuDemandArtifactWriter,
    TravelTimeArtifactWriter,
)
from traffic_junction.storage.artifact_store import LocalArtifactStore, generate_run_id
from traffic_junction.storage.event_artifact import (
    CROSSING_EVENT_FILENAME,
    CROSSING_EVENT_SCHEMA,
    CROSSING_EVENT_SCHEMA_VERSION,
    MOVEMENT_EVENT_FILENAME,
    MOVEMENT_EVENT_SCHEMA,
    MOVEMENT_EVENT_SCHEMA_VERSION,
    ZONE_EVENT_FILENAME,
    ZONE_EVENT_SCHEMA,
)
from traffic_junction.storage.parquet_validation import validate_parquet_candidate
from traffic_junction.video_io.checksum import calculate_file_sha256

AGGREGATION_MANIFEST_FILENAME = "aggregation_manifest.json"
AGGREGATION_SUMMARY_FILENAME = "aggregation_summary.json"
RESOLVED_AGGREGATION_FILENAME = "resolved_aggregation.yaml"
SOURCE_RUN_REFERENCE_FILENAME = "source_run_reference.json"
ModelType = TypeVar("ModelType", bound=BaseModel)


@dataclass(frozen=True, slots=True)
class AggregateReprocessResult:
    derived_run_id: str
    parent_run_id: str
    output_directory: Path
    manifest_path: Path
    summary_path: Path
    summary: AggregationRunSummary


@dataclass(frozen=True, slots=True)
class _EventSource:
    parent_run_id: str
    run_directory: Path
    manifest_path: Path
    manifest_name: str
    crossing_rows: int
    movement_rows: int
    zone_rows: int
    observation_window: ObservationWindow
    expected_checksums: dict[str, str]
    warnings: tuple[str, ...]


class AggregateReprocessService:
    """Aggregate Stage 5 artifacts without video or upstream processors."""

    def __init__(
        self, *, run_id_factory: Callable[[], str] = generate_run_id
    ) -> None:
        self._run_id_factory = run_id_factory

    def reprocess(
        self,
        run_directory: str | Path,
        aggregation_config_path: str | Path,
        output_directory: str | Path,
    ) -> AggregateReprocessResult:
        source_directory = Path(run_directory)
        configuration = load_aggregation_configuration(aggregation_config_path)
        config_sha = aggregation_configuration_sha256(configuration)
        source = _resolve_event_source(source_directory)
        crossing_path = source.run_directory / CROSSING_EVENT_FILENAME
        movement_path = source.run_directory / MOVEMENT_EVENT_FILENAME
        zone_path = source.run_directory / ZONE_EVENT_FILENAME
        _validate_source_parquet(
            crossing_path,
            CROSSING_EVENT_SCHEMA,
            source.crossing_rows,
            "crossing events",
        )
        _validate_source_parquet(
            movement_path,
            MOVEMENT_EVENT_SCHEMA,
            source.movement_rows,
            "movement events",
        )
        _validate_source_parquet(
            zone_path, ZONE_EVENT_SCHEMA, source.zone_rows, "zone events"
        )
        for filename, path in (
            (CROSSING_EVENT_FILENAME, crossing_path),
            (MOVEMENT_EVENT_FILENAME, movement_path),
            (ZONE_EVENT_FILENAME, zone_path),
        ):
            expected = source.expected_checksums.get(filename)
            if expected is not None and calculate_file_sha256(path) != expected:
                raise ArtifactStorageError(
                    f"Parent checksum mismatch for {filename}."
                )
        crossings = _read_event_rows(crossing_path, CrossingEvent)
        movements = _read_event_rows(movement_path, MovementEvent)
        _require_unique_ids(crossings, "crossing")
        _require_unique_ids(movements, "movement")
        _require_ordered(crossings, "crossing")
        _require_ordered(movements, "movement")
        crossings = sorted(
            crossings, key=lambda item: (item.event_timestamp_s, item.event_id)
        )
        movements = sorted(
            movements, key=lambda item: (item.event_timestamp_s, item.event_id)
        )
        run_id = self._run_id_factory()
        if not isinstance(run_id, str) or not run_id:
            raise ArtifactStorageError(
                "Derived aggregation run ID factory returned an invalid value."
            )
        derived_crossings = [
            crossing.model_copy(update={"run_id": run_id}) for crossing in crossings
        ]
        derived_movements = [
            movement.model_copy(update={"run_id": run_id}) for movement in movements
        ]
        processor = AggregationProcessor(configuration)
        for crossing in derived_crossings:
            processor.process_crossing_event(crossing)
        for movement in derived_movements:
            processor.process_movement_event(movement)
        result = processor.finalize(
            source.observation_window.model_copy(update={"run_id": run_id})
        )
        store = LocalArtifactStore(output_directory)
        derived: Path | None = None
        try:
            derived = store.create_run_directory(run_id)
            reference = AggregationSourceRunReference(
                source_run_id=source.parent_run_id,
                source_run_directory=str(source.run_directory),
                source_manifest_name=source.manifest_name,
                source_manifest_sha256=calculate_file_sha256(source.manifest_path),
                crossing_events_sha256=calculate_file_sha256(crossing_path),
                movement_events_sha256=calculate_file_sha256(movement_path),
                zone_events_sha256=calculate_file_sha256(zone_path),
                observation_window_start_s=source.observation_window.start_s,
                observation_window_end_s=source.observation_window.end_s,
            )
            store.write_json(derived, SOURCE_RUN_REFERENCE_FILENAME, reference)
            store.write_yaml(
                derived, RESOLVED_AGGREGATION_FILENAME, configuration
            )
            _write_aggregation_parquet(derived, result)
            write_demand_summary(derived, result)
            summary = build_aggregation_summary(
                result,
                configuration=configuration,
                configuration_sha256=config_sha,
                source_run_id=source.parent_run_id,
                crossing_events=derived_crossings,
                movement_events=derived_movements,
                warnings=source.warnings,
            )
            summary_path = store.write_json(
                derived, AGGREGATION_SUMMARY_FILENAME, summary
            )
            generated = [
                SOURCE_RUN_REFERENCE_FILENAME,
                RESOLVED_AGGREGATION_FILENAME,
                INTERVAL_COUNT_FILENAME,
                MOVEMENT_DEMAND_FILENAME,
                HEADWAY_FILENAME,
                TRAVEL_TIME_FILENAME,
                PCU_DEMAND_FILENAME,
                AGGREGATE_STATISTICS_FILENAME,
                AGGREGATION_DIAGNOSTICS_FILENAME,
                DEMAND_SUMMARY_FILENAME,
                AGGREGATION_SUMMARY_FILENAME,
                AGGREGATION_MANIFEST_FILENAME,
            ]
            checksums = {
                filename: calculate_file_sha256(derived / filename)
                for filename in generated
                if filename != AGGREGATION_MANIFEST_FILENAME
            }
            manifest = AggregationManifest(
                derived_run_id=run_id,
                parent_run_id=source.parent_run_id,
                created_at_utc=datetime.now(UTC),
                perception_artifacts_reused=True,
                scene_artifacts_reused=True,
                event_artifacts_reused=True,
                source_run_reference=SOURCE_RUN_REFERENCE_FILENAME,
                aggregation_summary=AGGREGATION_SUMMARY_FILENAME,
                resolved_aggregation=RESOLVED_AGGREGATION_FILENAME,
                aggregation_configuration_sha256=config_sha,
                generated_artifacts=generated,
                artifact_checksums=checksums,
                schema_versions={
                    "source_crossing_events": CROSSING_EVENT_SCHEMA_VERSION,
                    "source_movement_events": MOVEMENT_EVENT_SCHEMA_VERSION,
                    "interval_counts": AGGREGATION_SCHEMA_VERSION,
                    "movement_demand": AGGREGATION_SCHEMA_VERSION,
                    "headway_observations": AGGREGATION_SCHEMA_VERSION,
                    "travel_time_observations": AGGREGATION_SCHEMA_VERSION,
                    "pcu_demand": AGGREGATION_SCHEMA_VERSION,
                    "aggregate_statistics": AGGREGATION_SCHEMA_VERSION,
                    "aggregation_diagnostics": AGGREGATION_SCHEMA_VERSION,
                },
                warnings=list(source.warnings),
            )
            manifest_path = store.write_json(
                derived, AGGREGATION_MANIFEST_FILENAME, manifest
            )
        except (Exception, KeyboardInterrupt):
            if derived is not None:
                store.cleanup_run_directory(derived)
            raise
        return AggregateReprocessResult(
            run_id,
            source.parent_run_id,
            derived,
            manifest_path,
            summary_path,
            summary,
        )


def _write_aggregation_parquet(directory: Path, result: AggregationResult) -> None:
    with ExitStack() as stack:
        diagnostics = stack.enter_context(
            AggregationDiagnosticsArtifactWriter(directory)
        )
        statistics = stack.enter_context(
            AggregateStatisticsArtifactWriter(directory)
        )
        pcu = stack.enter_context(PcuDemandArtifactWriter(directory))
        travel = stack.enter_context(TravelTimeArtifactWriter(directory))
        headway = stack.enter_context(HeadwayArtifactWriter(directory))
        movements = stack.enter_context(MovementDemandArtifactWriter(directory))
        intervals = stack.enter_context(IntervalCountArtifactWriter(directory))
        intervals.write_batch(result.interval_counts)
        movements.write_batch(result.movement_demand)
        headway.write_batch(result.headways)
        travel.write_batch(result.travel_times)
        pcu.write_batch(result.pcu_demand)
        statistics.write_batch(result.statistics)
        diagnostics.write_batch(result.diagnostics)


def _resolve_event_source(directory: Path) -> _EventSource:
    if not directory.is_dir():
        raise ArtifactStorageError(
            f"Parent Stage 5 run directory does not exist: {directory}"
        )
    event_manifest_path = directory / "event_manifest.json"
    if event_manifest_path.is_file():
        manifest = _read_model(
            event_manifest_path, EventManifest, "event manifest"
        )
        if manifest.derived_run_id != directory.name:
            raise ArtifactStorageError(
                "Event manifest run ID does not match its directory."
            )
        summary = _read_model(
            directory / manifest.event_summary,
            EventRunSummary,
            "event summary",
        )
        reference_data = _read_json_mapping(
            directory / manifest.source_run_reference,
            "event source reference",
        )
        track_path_value = reference_data.get("track_observations_path")
        if not isinstance(track_path_value, str):
            raise ArtifactStorageError(
                "Event source reference lacks track_observations_path."
            )
        perception_directory = Path(track_path_value).parent
        window = _observation_window(perception_directory, manifest.derived_run_id)
        warnings = (
            ()
            if manifest.artifact_checksums
            else ("Parent event manifest has no artifact checksum map.",)
        )
        return _EventSource(
            manifest.derived_run_id,
            directory,
            event_manifest_path,
            event_manifest_path.name,
            summary.crossing_event_row_count,
            summary.movement_event_row_count,
            summary.zone_event_row_count,
            window,
            manifest.artifact_checksums,
            warnings,
        )
    manifest_path = directory / "manifest.json"
    run_manifest = _read_model(
        manifest_path, RunManifest, "parent run manifest"
    )
    if run_manifest.analysis_run.run_id != directory.name:
        raise ArtifactStorageError(
            "Parent run manifest ID does not match its directory."
        )
    if run_manifest.event_processing is None:
        raise ArtifactStorageError(
            "Parent run does not declare completed Stage 5 event processing."
        )
    event_summary = run_manifest.event_processing
    if (
        event_summary.crossing_schema_version != CROSSING_EVENT_SCHEMA_VERSION
        or event_summary.movement_schema_version != MOVEMENT_EVENT_SCHEMA_VERSION
    ):
        raise ArtifactStorageError(
            "Parent run uses unsupported Stage 5 event schema versions."
        )
    warnings = (
        ()
        if run_manifest.artifact_checksums
        else ("Parent run manifest has no artifact checksum map.",)
    )
    return _EventSource(
        run_manifest.analysis_run.run_id,
        directory,
        manifest_path,
        manifest_path.name,
        event_summary.crossing_event_row_count,
        event_summary.movement_event_row_count,
        event_summary.zone_event_row_count,
        _observation_window(directory, run_manifest.analysis_run.run_id),
        run_manifest.artifact_checksums,
        warnings,
    )


def _observation_window(directory: Path, run_id: str) -> ObservationWindow:
    metadata = _read_model(
        directory / "video_metadata.json", VideoMetadata, "video metadata"
    )
    manifest = _read_model(
        directory / "manifest.json", RunManifest, "perception manifest"
    )
    processed_frames = (
        manifest.detection.processed_frame_count
        if manifest.detection is not None
        else metadata.frame_count
    )
    duration = processed_frames / metadata.fps
    if duration <= 0:
        duration = metadata.duration_s
    return ObservationWindow(run_id=run_id, start_s=0.0, end_s=duration)


def _read_event_rows(
    path: Path, model: type[ModelType]
) -> list[ModelType]:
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


def _require_unique_ids(values: Sequence[Any], label: str) -> None:
    ids = [str(value.event_id) for value in values]
    if len(ids) != len(set(ids)):
        raise ArtifactStorageError(f"Duplicate {label} event ID in parent artifact.")


def _require_ordered(values: Sequence[Any], label: str) -> None:
    timestamps = [float(value.event_timestamp_s) for value in values]
    if timestamps != sorted(timestamps):
        raise ArtifactStorageError(
            f"Parent {label} events are not deterministically timestamp ordered."
        )


def _read_model(path: Path, model: type[ModelType], label: str) -> ModelType:
    if not path.is_file():
        raise ArtifactStorageError(f"Missing {label}: {path}")
    try:
        return model.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError, ValueError) as exc:
        raise ArtifactStorageError(f"Invalid {label} {path}: {exc}") from exc


def _read_json_mapping(path: Path, label: str) -> dict[str, Any]:
    import json

    if not path.is_file():
        raise ArtifactStorageError(f"Missing {label}: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ArtifactStorageError(f"Invalid {label} {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ArtifactStorageError(f"Invalid {label}: expected a JSON object.")
    return value


def _validate_source_parquet(
    path: Path, schema: pa.Schema, rows: int, label: str
) -> None:
    try:
        validate_parquet_candidate(
            path,
            expected_schema=schema,
            expected_row_count=rows,
            artifact_label=label,
        )
    except Exception as exc:
        raise ArtifactStorageError(f"Invalid parent {label}: {exc}") from exc


__all__ = [
    "AGGREGATION_MANIFEST_FILENAME",
    "AGGREGATION_SUMMARY_FILENAME",
    "AggregateReprocessResult",
    "AggregateReprocessService",
]
