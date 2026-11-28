"""Immutable Stage 5 replay from validated canonical Stage 4 artifacts."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, ValidationError

from traffic_junction.config.loader import load_scene_configuration
from traffic_junction.config.models import SceneConfiguration
from traffic_junction.domain.enums import (
    CrossingDirection,
    DiagnosticReason,
    EventType,
    MovementStatus,
    MovementType,
)
from traffic_junction.domain.exceptions import EventReprocessingError
from traffic_junction.domain.models import (
    BoundingBox,
    CalibrationManifest,
    CalibrationSummary,
    EventManifest,
    EventRunSummary,
    EventSourceRunReference,
    GateState,
    RunManifest,
    SceneAssignment,
    SourceRunReference,
    TrackLifecycleEvent,
    TrackObservation,
    TrajectoryPoint,
    VideoMetadata,
)
from traffic_junction.events.processor import EventFrameResult, EventProcessor
from traffic_junction.storage.artifact_store import LocalArtifactStore, generate_run_id
from traffic_junction.storage.event_artifact import (
    CROSSING_EVENT_FILENAME,
    CROSSING_EVENT_SCHEMA_VERSION,
    EVENT_DIAGNOSTIC_FILENAME,
    EVENT_DIAGNOSTIC_SCHEMA_VERSION,
    MOVEMENT_EVENT_FILENAME,
    MOVEMENT_EVENT_SCHEMA_VERSION,
    ZONE_EVENT_FILENAME,
    ZONE_EVENT_SCHEMA_VERSION,
    CrossingEventArtifactWriter,
    EventDiagnosticArtifactWriter,
    MovementEventArtifactWriter,
    ZoneEventArtifactWriter,
)
from traffic_junction.storage.parquet_validation import validate_parquet_candidate
from traffic_junction.storage.scene_artifact import (
    GATE_STATE_FILENAME,
    GATE_STATE_SCHEMA,
    GATE_STATE_SCHEMA_VERSION,
    SCENE_ASSIGNMENT_FILENAME,
    SCENE_ASSIGNMENT_SCHEMA,
    SCENE_ASSIGNMENT_SCHEMA_VERSION,
    TRAJECTORY_POINT_FILENAME,
    TRAJECTORY_POINT_SCHEMA,
    TRAJECTORY_POINT_SCHEMA_VERSION,
)
from traffic_junction.storage.track_artifact import (
    TRACK_ARTIFACT_FILENAME,
    TRACK_LIFECYCLE_FILENAME,
    TRACK_LIFECYCLE_SCHEMA,
    TRACK_SCHEMA,
)
from traffic_junction.video_io.checksum import calculate_file_sha256

EVENT_MANIFEST_FILENAME = "event_manifest.json"
EVENT_SUMMARY_FILENAME = "event_summary.json"
RESOLVED_SCENE_FILENAME = "resolved_scene.yaml"
SOURCE_RUN_REFERENCE_FILENAME = "source_run_reference.json"
ModelType = TypeVar("ModelType", bound=BaseModel)


@dataclass(frozen=True, slots=True)
class EventReprocessResult:
    """Completed derived event-run identity, paths, and summary."""

    derived_run_id: str
    parent_run_id: str
    output_directory: Path
    manifest_path: Path
    summary_path: Path
    summary: EventRunSummary


@dataclass(frozen=True, slots=True)
class _Source:
    parent_id: str
    scene_directory: Path
    perception_directory: Path
    manifest_path: Path
    manifest_name: str
    assignment_rows: int
    trajectory_rows: int
    gate_rows: int
    observation_rows: int
    lifecycle_rows: int | None


class EventReprocessService:
    """Replay the same EventProcessor without invoking perception or Stage 4."""

    def __init__(
        self, *, run_id_factory: Callable[[], str] = generate_run_id
    ) -> None:
        self._run_id_factory = run_id_factory

    def reprocess(
        self,
        run_directory: str | Path,
        scene_config_path: str | Path,
        output_directory: str | Path,
    ) -> EventReprocessResult:
        source_directory = Path(run_directory)
        if not source_directory.is_dir():
            raise EventReprocessingError(
                f"Parent Stage 4 run directory does not exist: {source_directory}"
            )
        scene_path = Path(scene_config_path)
        scene = load_scene_configuration(scene_path)
        source = _resolve_source(source_directory, scene_path, scene)
        metadata = _read_model(
            source.perception_directory / "video_metadata.json",
            VideoMetadata,
            "source video metadata",
        )
        assignment_path = source.scene_directory / SCENE_ASSIGNMENT_FILENAME
        trajectory_path = source.scene_directory / TRAJECTORY_POINT_FILENAME
        gate_path = source.scene_directory / GATE_STATE_FILENAME
        tracks_path = source.perception_directory / TRACK_ARTIFACT_FILENAME
        lifecycle_path = source.perception_directory / TRACK_LIFECYCLE_FILENAME
        _validate_parquet(
            assignment_path,
            SCENE_ASSIGNMENT_SCHEMA,
            source.assignment_rows,
            "scene assignments",
        )
        _validate_parquet(
            trajectory_path,
            TRAJECTORY_POINT_SCHEMA,
            source.trajectory_rows,
            "trajectory points",
        )
        _validate_parquet(gate_path, GATE_STATE_SCHEMA, source.gate_rows, "gate states")
        _validate_parquet(
            tracks_path, TRACK_SCHEMA, source.observation_rows, "track observations"
        )
        lifecycle_available = lifecycle_path.is_file()
        if lifecycle_available:
            _validate_parquet(
                lifecycle_path,
                TRACK_LIFECYCLE_SCHEMA,
                source.lifecycle_rows,
                "track lifecycle",
            )

        run_id = self._run_id_factory()
        if not isinstance(run_id, str) or not run_id:
            raise EventReprocessingError(
                "Derived event run ID factory returned an invalid value."
            )
        store = LocalArtifactStore(output_directory)
        derived: Path | None = None
        try:
            derived = store.create_run_directory(run_id)
            reference = EventSourceRunReference(
                source_run_id=source.parent_id,
                source_run_directory=str(source.scene_directory),
                source_manifest_name=source.manifest_name,
                source_manifest_sha256=calculate_file_sha256(source.manifest_path),
                scene_assignments_sha256=calculate_file_sha256(assignment_path),
                trajectory_points_sha256=calculate_file_sha256(trajectory_path),
                gate_states_sha256=calculate_file_sha256(gate_path),
                track_observations_path=str(tracks_path),
                track_observations_sha256=calculate_file_sha256(tracks_path),
                track_lifecycle_path=str(lifecycle_path)
                if lifecycle_available
                else None,
                track_lifecycle_sha256=calculate_file_sha256(lifecycle_path)
                if lifecycle_available
                else None,
                scene_sha256=calculate_file_sha256(scene_path),
            )
            store.write_json(derived, SOURCE_RUN_REFERENCE_FILENAME, reference)
            store.write_yaml(derived, RESOLVED_SCENE_FILENAME, scene)
            processor = EventProcessor(
                scene,
                width_px=metadata.width_px,
                height_px=metadata.height_px,
                run_id=run_id,
            )
            accumulator = _EventSummaryAccumulator()
            lifecycle_iter = (
                _grouped_rows(
                    lifecycle_path, "event_frame_index", _lifecycle_from_row, run_id
                )
                if lifecycle_available
                else iter(())
            )
            next_lifecycle = next(lifecycle_iter, None)
            assignment_iter = _grouped_rows(
                assignment_path, "frame_index", _assignment_from_row, run_id
            )
            trajectory_iter = _grouped_rows(
                trajectory_path, "frame_index", _trajectory_from_row, run_id
            )
            gate_iter = _grouped_rows(
                gate_path, "frame_index", _gate_from_row, run_id
            )
            next_assignment = next(assignment_iter, None)
            next_trajectory = next(trajectory_iter, None)
            next_gate = next(gate_iter, None)
            crossing_writer = CrossingEventArtifactWriter(derived)
            zone_writer = ZoneEventArtifactWriter(derived)
            movement_writer = MovementEventArtifactWriter(derived)
            diagnostic_writer = EventDiagnosticArtifactWriter(derived)
            with ExitStack() as stack:
                diagnostic_sink = stack.enter_context(diagnostic_writer)
                movement_sink = stack.enter_context(movement_writer)
                zone_sink = stack.enter_context(zone_writer)
                crossing_sink = stack.enter_context(crossing_writer)
                for frame_index, observations_any in _grouped_rows(
                    tracks_path, "frame_index", _observation_from_row, run_id
                ):
                    observations = _typed(observations_any, TrackObservation)
                    while (
                        next_lifecycle is not None
                        and next_lifecycle[0] < frame_index
                    ):
                        result = processor.apply_lifecycle_events(
                            _typed(next_lifecycle[1], TrackLifecycleEvent)
                        )
                        _write_result(
                            result,
                            crossing_sink,
                            zone_sink,
                            movement_sink,
                            diagnostic_sink,
                            accumulator,
                        )
                        next_lifecycle = next(lifecycle_iter, None)
                    assignments, next_assignment = _take_frame(
                        frame_index, next_assignment, assignment_iter, "assignments"
                    )
                    trajectories, next_trajectory = _take_frame(
                        frame_index, next_trajectory, trajectory_iter, "trajectories"
                    )
                    gate_states, next_gate = _take_optional_frame(
                        frame_index, next_gate, gate_iter
                    )
                    result = processor.process(
                        observations,
                        _typed(assignments, SceneAssignment),
                        _typed(trajectories, TrajectoryPoint),
                        _typed(gate_states, GateState),
                    )
                    _write_result(
                        result,
                        crossing_sink,
                        zone_sink,
                        movement_sink,
                        diagnostic_sink,
                        accumulator,
                    )
                    if (
                        next_lifecycle is not None
                        and next_lifecycle[0] == frame_index
                    ):
                        result = processor.apply_lifecycle_events(
                            _typed(next_lifecycle[1], TrackLifecycleEvent)
                        )
                        _write_result(
                            result,
                            crossing_sink,
                            zone_sink,
                            movement_sink,
                            diagnostic_sink,
                            accumulator,
                        )
                        next_lifecycle = next(lifecycle_iter, None)
                if next_assignment is not None or next_trajectory is not None:
                    raise EventReprocessingError(
                        "Stage 4 artifacts contain frames without TrackObservation rows."
                    )
                while next_lifecycle is not None:
                    result = processor.apply_lifecycle_events(
                        _typed(next_lifecycle[1], TrackLifecycleEvent)
                    )
                    _write_result(
                        result,
                        crossing_sink,
                        zone_sink,
                        movement_sink,
                        diagnostic_sink,
                        accumulator,
                    )
                    next_lifecycle = next(lifecycle_iter, None)

            warnings = (
                []
                if lifecycle_available
                else [
                    "Source lifecycle artifact is absent; incomplete movements "
                    "cannot be finalized at track termination."
                ]
            )
            summary = accumulator.finish(warnings)
            summary_path = store.write_json(derived, EVENT_SUMMARY_FILENAME, summary)
            artifacts = [
                SOURCE_RUN_REFERENCE_FILENAME,
                RESOLVED_SCENE_FILENAME,
                CROSSING_EVENT_FILENAME,
                ZONE_EVENT_FILENAME,
                MOVEMENT_EVENT_FILENAME,
                EVENT_DIAGNOSTIC_FILENAME,
                EVENT_SUMMARY_FILENAME,
                EVENT_MANIFEST_FILENAME,
            ]
            artifact_checksums = {
                filename: calculate_file_sha256(derived / filename)
                for filename in artifacts
                if filename != EVENT_MANIFEST_FILENAME
            }
            manifest = EventManifest(
                derived_run_id=run_id,
                parent_run_id=source.parent_id,
                created_at_utc=datetime.now(UTC),
                scene_id=scene.scene_id,
                scene_sha256=calculate_file_sha256(scene_path),
                perception_artifacts_reused=True,
                scene_artifacts_reused=True,
                source_run_reference=SOURCE_RUN_REFERENCE_FILENAME,
                event_summary=EVENT_SUMMARY_FILENAME,
                generated_artifacts=artifacts,
                artifact_checksums=artifact_checksums,
                schema_versions={
                    "source_scene_assignments": SCENE_ASSIGNMENT_SCHEMA_VERSION,
                    "source_trajectory_points": TRAJECTORY_POINT_SCHEMA_VERSION,
                    "source_gate_states": GATE_STATE_SCHEMA_VERSION,
                    "crossing_events": CROSSING_EVENT_SCHEMA_VERSION,
                    "zone_events": ZONE_EVENT_SCHEMA_VERSION,
                    "movement_events": MOVEMENT_EVENT_SCHEMA_VERSION,
                    "event_diagnostics": EVENT_DIAGNOSTIC_SCHEMA_VERSION,
                },
                warnings=warnings,
            )
            manifest_path = store.write_json(
                derived, EVENT_MANIFEST_FILENAME, manifest
            )
        except (Exception, KeyboardInterrupt):
            if derived is not None:
                store.cleanup_run_directory(derived)
            raise
        return EventReprocessResult(
            run_id, source.parent_id, derived, manifest_path, summary_path, summary
        )


class _EventSummaryAccumulator:
    def __init__(self) -> None:
        self.crossings = 0
        self.zones = 0
        self.movements = 0
        self.diagnostics = 0
        self.gates: Counter[str] = Counter()
        self.directions: Counter[CrossingDirection] = Counter()
        self.zone_types: Counter[EventType] = Counter()
        self.movement_types: Counter[MovementType] = Counter()
        self.movement_statuses: Counter[MovementStatus] = Counter()
        self.reasons: Counter[DiagnosticReason] = Counter()

    def add(self, result: EventFrameResult) -> None:
        self.crossings += len(result.crossing_events)
        self.zones += len(result.zone_events)
        self.movements += len(result.movement_events)
        self.diagnostics += len(result.diagnostics)
        self.gates.update(event.gate_id for event in result.crossing_events)
        self.directions.update(
            event.crossing_direction for event in result.crossing_events
        )
        self.zone_types.update(event.event_type for event in result.zone_events)
        self.movement_types.update(
            event.movement_type for event in result.movement_events
        )
        self.movement_statuses.update(
            event.movement_status for event in result.movement_events
        )
        self.reasons.update(event.reason for event in result.diagnostics)

    def finish(self, warnings: Sequence[str]) -> EventRunSummary:
        return EventRunSummary(
            crossing_event_row_count=self.crossings,
            zone_event_row_count=self.zones,
            movement_event_row_count=self.movements,
            diagnostic_row_count=self.diagnostics,
            accepted_crossing_count=self.crossings,
            complete_movement_count=self.movement_statuses[MovementStatus.COMPLETE],
            incomplete_movement_count=self.movements
            - self.movement_statuses[MovementStatus.COMPLETE],
            crossing_counts_by_gate=dict(self.gates),
            crossing_counts_by_direction=dict(self.directions),
            zone_counts_by_type=dict(self.zone_types),
            movement_counts_by_type=dict(self.movement_types),
            movement_counts_by_status=dict(self.movement_statuses),
            diagnostic_counts_by_reason=dict(self.reasons),
            crossing_schema_version=CROSSING_EVENT_SCHEMA_VERSION,
            zone_schema_version=ZONE_EVENT_SCHEMA_VERSION,
            movement_schema_version=MOVEMENT_EVENT_SCHEMA_VERSION,
            diagnostic_schema_version=EVENT_DIAGNOSTIC_SCHEMA_VERSION,
            warnings=list(warnings),
        )


def _write_result(
    result: EventFrameResult,
    crossing_sink: Any,
    zone_sink: Any,
    movement_sink: Any,
    diagnostic_sink: Any,
    accumulator: _EventSummaryAccumulator,
) -> None:
    crossing_sink.write_batch(result.crossing_events)
    zone_sink.write_batch(result.zone_events)
    movement_sink.write_batch(result.movement_events)
    diagnostic_sink.write_batch(result.diagnostics)
    accumulator.add(result)


def _resolve_source(
    directory: Path,
    scene_path: Path,
    scene: SceneConfiguration,
) -> _Source:
    calibration_path = directory / "calibration_manifest.json"
    if calibration_path.is_file():
        manifest = _read_model(
            calibration_path, CalibrationManifest, "calibration manifest"
        )
        if manifest.derived_run_id != directory.name:
            raise EventReprocessingError(
                "Calibration manifest run ID does not match its directory."
            )
        if manifest.scene_sha256 != _source_checksum(scene_path, "scene"):
            raise EventReprocessingError(
                "Scene checksum does not match the parent calibration run."
            )
        summary = _read_model(
            directory / "calibration_summary.json",
            CalibrationSummary,
            "calibration summary",
        )
        reference = _read_model(
            directory / manifest.source_run_reference,
            SourceRunReference,
            "source run reference",
        )
        perception = Path(reference.source_run_directory)
        referenced_manifest_path = perception / "manifest.json"
        referenced_metadata_path = perception / "video_metadata.json"
        referenced_tracks_path = perception / TRACK_ARTIFACT_FILENAME
        if (
            _source_checksum(referenced_manifest_path, "perception manifest")
            != reference.manifest_sha256
        ):
            raise EventReprocessingError(
                "Referenced perception manifest checksum does not match."
            )
        if (
            _source_checksum(referenced_metadata_path, "video metadata")
            != reference.video_metadata_sha256
        ):
            raise EventReprocessingError(
                "Referenced video metadata checksum does not match."
            )
        if (
            _source_checksum(referenced_tracks_path, "TrackObservation artifact")
            != reference.track_observations_sha256
        ):
            raise EventReprocessingError(
                "Referenced TrackObservation checksum does not match."
            )
        referenced_lifecycle_path = perception / TRACK_LIFECYCLE_FILENAME
        if reference.track_lifecycle_sha256 is not None and (
            _source_checksum(referenced_lifecycle_path, "lifecycle artifact")
            != reference.track_lifecycle_sha256
        ):
            raise EventReprocessingError(
                "Referenced lifecycle checksum does not match."
            )
        source_manifest = _read_model(
            referenced_manifest_path, RunManifest, "perception manifest"
        )
        if source_manifest.tracking is None:
            raise EventReprocessingError(
                "Referenced perception run has no completed tracking stage."
            )
        if reference.source_run_id != source_manifest.analysis_run.run_id:
            raise EventReprocessingError(
                "Source reference run ID does not match its manifest."
            )
        if (
            manifest.schema_versions.get("scene_assignments")
            != SCENE_ASSIGNMENT_SCHEMA_VERSION
            or manifest.schema_versions.get("trajectory_points")
            != TRAJECTORY_POINT_SCHEMA_VERSION
            or manifest.schema_versions.get("gate_states")
            != GATE_STATE_SCHEMA_VERSION
        ):
            raise EventReprocessingError(
                "Parent calibration run uses unsupported Stage 4 schema versions."
            )
        return _Source(
            manifest.derived_run_id,
            directory,
            perception,
            calibration_path,
            calibration_path.name,
            summary.active_observations_processed,
            summary.active_observations_processed,
            summary.gate_state_rows,
            source_manifest.tracking.observation_row_count,
            source_manifest.tracking.lifecycle_event_row_count,
        )
    manifest_path = directory / "manifest.json"
    run_manifest = _read_model(manifest_path, RunManifest, "parent manifest")
    if run_manifest.analysis_run.run_id != directory.name:
        raise EventReprocessingError("Parent manifest run ID does not match directory.")
    if run_manifest.tracking is None or run_manifest.scene_processing is None:
        raise EventReprocessingError(
            "Parent manifest must declare completed tracking and Stage 4 processing."
        )
    if (
        run_manifest.scene_processing.assignment_schema_version
        != SCENE_ASSIGNMENT_SCHEMA_VERSION
        or run_manifest.scene_processing.trajectory_schema_version
        != TRAJECTORY_POINT_SCHEMA_VERSION
        or run_manifest.scene_processing.gate_state_schema_version
        != GATE_STATE_SCHEMA_VERSION
    ):
        raise EventReprocessingError(
            "Parent run uses unsupported Stage 4 schema versions."
        )
    resolved_path = directory / "resolved_config.yaml"
    if resolved_path.is_file():
        import yaml

        with resolved_path.open("r", encoding="utf-8") as stream:
            resolved = yaml.safe_load(stream)
        if not isinstance(resolved, dict) or resolved.get("scene") != scene.model_dump(
            mode="json"
        ):
            raise EventReprocessingError(
                "Provided scene does not match the parent resolved configuration."
            )
    return _Source(
        run_manifest.analysis_run.run_id,
        directory,
        directory,
        manifest_path,
        manifest_path.name,
        run_manifest.scene_processing.assignment_row_count,
        run_manifest.scene_processing.trajectory_row_count,
        run_manifest.scene_processing.gate_state_row_count,
        run_manifest.tracking.observation_row_count,
        run_manifest.tracking.lifecycle_event_row_count,
    )


def _read_model(path: Path, model: type[ModelType], label: str) -> ModelType:
    if not path.is_file():
        raise EventReprocessingError(f"Missing {label}: {path}")
    try:
        return model.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError, ValueError) as exc:
        raise EventReprocessingError(f"Invalid {label} {path}: {exc}") from exc


def _source_checksum(path: Path, label: str) -> str:
    try:
        return calculate_file_sha256(path)
    except Exception as exc:
        raise EventReprocessingError(
            f"Could not checksum source {label} {path}: {exc}"
        ) from exc


def _validate_parquet(
    path: Path,
    schema: pa.Schema,
    expected_rows: int | None,
    label: str,
) -> None:
    if expected_rows is None:
        raise EventReprocessingError(f"Missing expected row count for {label}.")
    try:
        validate_parquet_candidate(
            path,
            expected_schema=schema,
            expected_row_count=expected_rows,
            artifact_label=label,
        )
    except Exception as exc:
        raise EventReprocessingError(f"Invalid {label}: {exc}") from exc


def _grouped_rows(
    path: Path,
    frame_field: str,
    parser: Callable[[dict[str, Any], str], BaseModel],
    run_id: str,
) -> Iterator[tuple[int, list[BaseModel]]]:
    current_frame: int | None = None
    current: list[BaseModel] = []
    previous_frame = -1
    for batch in pq.ParquetFile(path).iter_batches(batch_size=4096):
        for row in batch.to_pylist():
            frame = int(row[frame_field])
            if frame < previous_frame:
                raise EventReprocessingError(f"{path.name} is not frame ordered.")
            if current_frame is not None and frame != current_frame:
                yield current_frame, current
                current = []
            current_frame = frame
            previous_frame = frame
            current.append(parser(row, run_id))
    if current_frame is not None:
        yield current_frame, current


def _take_frame(
    frame: int,
    current: tuple[int, list[BaseModel]] | None,
    iterator: Iterator[tuple[int, list[BaseModel]]],
    label: str,
) -> tuple[list[BaseModel], tuple[int, list[BaseModel]] | None]:
    if current is None or current[0] != frame:
        raise EventReprocessingError(f"Missing {label} for frame {frame}.")
    return current[1], next(iterator, None)


def _take_optional_frame(
    frame: int,
    current: tuple[int, list[BaseModel]] | None,
    iterator: Iterator[tuple[int, list[BaseModel]]],
) -> tuple[list[BaseModel], tuple[int, list[BaseModel]] | None]:
    if current is not None and current[0] < frame:
        raise EventReprocessingError("Gate states contain an unmatched earlier frame.")
    if current is not None and current[0] == frame:
        return current[1], next(iterator, None)
    return [], current


def _typed(values: Sequence[BaseModel], model: type[ModelType]) -> list[ModelType]:
    if not all(isinstance(value, model) for value in values):
        raise EventReprocessingError("Internal event replay row type mismatch.")
    return [value for value in values if isinstance(value, model)]


def _observation_from_row(row: dict[str, Any], run_id: str) -> TrackObservation:
    return TrackObservation(
        run_id=run_id,
        frame_index=row["frame_index"],
        timestamp_s=row["timestamp_s"],
        track_id=row["track_id"],
        vehicle_class=row["vehicle_class"],
        confidence=row["confidence"],
        bbox=BoundingBox(
            x1=row["x1"], y1=row["y1"], x2=row["x2"], y2=row["y2"]
        ),
        representative_x=row["representative_x"],
        representative_y=row["representative_y"],
        tracking_state=row["tracking_state"],
        source_detection_id=row.get("source_detection_id") or "reprocessed",
    )


def _assignment_from_row(row: dict[str, Any], run_id: str) -> SceneAssignment:
    row = dict(row)
    row["run_id"] = run_id
    return SceneAssignment.model_validate(row)


def _trajectory_from_row(row: dict[str, Any], run_id: str) -> TrajectoryPoint:
    row = dict(row)
    row["run_id"] = run_id
    return TrajectoryPoint.model_validate(row)


def _gate_from_row(row: dict[str, Any], run_id: str) -> GateState:
    row = dict(row)
    row["run_id"] = run_id
    return GateState.model_validate(row)


def _lifecycle_from_row(row: dict[str, Any], run_id: str) -> TrackLifecycleEvent:
    row = dict(row)
    row["run_id"] = run_id
    return TrackLifecycleEvent.model_validate(row)


__all__ = [
    "EVENT_MANIFEST_FILENAME",
    "EVENT_SUMMARY_FILENAME",
    "EventReprocessResult",
    "EventReprocessService",
]
