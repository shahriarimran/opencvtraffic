"""Immutable Stage 4 reprocessing from canonical Stage 3 track artifacts."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterator, Sequence
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel

from traffic_junction.config.loader import load_scene_configuration
from traffic_junction.config.models import SceneConfiguration
from traffic_junction.domain.enums import (
    AssignmentStatus,
    TrackingState,
    TrackLifecycleReason,
    TravelDirection,
    VehicleClass,
    ZoneType,
)
from traffic_junction.domain.exceptions import ArtifactStorageError, ConfigurationError
from traffic_junction.domain.models import (
    BoundingBox,
    CalibrationManifest,
    CalibrationSummary,
    RunManifest,
    SourceRunReference,
    TrackLifecycleEvent,
    TrackObservation,
    VideoMetadata,
)
from traffic_junction.reporting.scene_preview import create_scene_preview
from traffic_junction.scene.calibration import validate_scene_for_video
from traffic_junction.scene.processor import SceneFrameResult, SceneProcessor
from traffic_junction.storage.artifact_store import LocalArtifactStore, generate_run_id
from traffic_junction.storage.parquet_validation import validate_parquet_candidate
from traffic_junction.storage.scene_artifact import (
    GATE_STATE_FILENAME,
    GATE_STATE_SCHEMA_VERSION,
    SCENE_ASSIGNMENT_FILENAME,
    SCENE_ASSIGNMENT_SCHEMA_VERSION,
    TRAJECTORY_POINT_FILENAME,
    TRAJECTORY_POINT_SCHEMA_VERSION,
    GateStateArtifactWriter,
    SceneAssignmentArtifactWriter,
    TrajectoryPointArtifactWriter,
)
from traffic_junction.storage.track_artifact import (
    TRACK_ARTIFACT_FILENAME,
    TRACK_LIFECYCLE_FILENAME,
    TRACK_LIFECYCLE_SCHEMA,
    TRACK_LIFECYCLE_SCHEMA_VERSION,
    TRACK_SCHEMA,
    TRACK_SCHEMA_VERSION,
)
from traffic_junction.video_io.checksum import calculate_file_sha256

CALIBRATION_MANIFEST_FILENAME = "calibration_manifest.json"
CALIBRATION_SUMMARY_FILENAME = "calibration_summary.json"
RESOLVED_SCENE_FILENAME = "resolved_scene.yaml"
SCENE_PREVIEW_FILENAME = "scene_preview.png"
SOURCE_RUN_REFERENCE_FILENAME = "source_run_reference.json"
ModelType = TypeVar("ModelType", bound=BaseModel)


@dataclass(frozen=True, slots=True)
class SceneReprocessResult:
    """Paths and diagnostics from a completed derived calibration run."""

    derived_run_id: str
    parent_run_id: str
    output_directory: Path
    manifest_path: Path
    summary_path: Path
    summary: CalibrationSummary


class SceneReprocessService:
    """Reapply scene geometry without importing or invoking perception adapters."""

    def __init__(
        self,
        *,
        run_id_factory: Callable[[], str] = generate_run_id,
    ) -> None:
        self._run_id_factory = run_id_factory

    def reprocess(
        self,
        run_directory: str | Path,
        scene_config_path: str | Path,
        output_directory: str | Path,
    ) -> SceneReprocessResult:
        """Read canonical tracks and publish a new immutable derived run."""

        source_directory = Path(run_directory)
        if not source_directory.is_dir():
            raise ArtifactStorageError(
                f"Parent run directory does not exist: {source_directory}"
            )
        manifest_path = source_directory / "manifest.json"
        metadata_path = source_directory / "video_metadata.json"
        tracks_path = source_directory / TRACK_ARTIFACT_FILENAME
        lifecycle_path = source_directory / TRACK_LIFECYCLE_FILENAME
        manifest = _read_model_json(manifest_path, RunManifest, "parent manifest")
        metadata = _read_model_json(metadata_path, VideoMetadata, "video metadata")
        if manifest.analysis_run.run_id != source_directory.name:
            raise ArtifactStorageError(
                "Parent manifest run_id does not match its directory name."
            )
        if manifest.tracking is None:
            raise ArtifactStorageError(
                "Parent manifest does not declare a completed tracking stage."
            )
        if manifest.tracking.track_schema_version != TRACK_SCHEMA_VERSION:
            raise ArtifactStorageError(
                "Unsupported parent track schema version "
                f"{manifest.tracking.track_schema_version!r}; expected "
                f"{TRACK_SCHEMA_VERSION!r}."
            )
        _validate_source_parquet(
            tracks_path,
            expected_schema=TRACK_SCHEMA,
            expected_rows=manifest.tracking.observation_row_count,
            label="track observations",
        )

        lifecycle_available = lifecycle_path.is_file()
        if lifecycle_available:
            if (
                manifest.tracking.lifecycle_schema_version
                != TRACK_LIFECYCLE_SCHEMA_VERSION
            ):
                raise ArtifactStorageError(
                    "Unsupported parent lifecycle schema version "
                    f"{manifest.tracking.lifecycle_schema_version!r}; expected "
                    f"{TRACK_LIFECYCLE_SCHEMA_VERSION!r}."
                )
            _validate_source_parquet(
                lifecycle_path,
                expected_schema=TRACK_LIFECYCLE_SCHEMA,
                expected_rows=manifest.tracking.lifecycle_event_row_count,
                label="track lifecycle",
            )

        source_video = Path(metadata.source_path)
        if not source_video.is_file():
            raise ArtifactStorageError(
                f"Source video referenced by the parent run is missing: {source_video}"
            )
        actual_video_sha256 = calculate_file_sha256(source_video)
        if actual_video_sha256 != metadata.checksum_sha256:
            raise ArtifactStorageError(
                "Source video checksum no longer matches parent video metadata."
            )

        scene_path = Path(scene_config_path)
        scene = load_scene_configuration(scene_path)
        validation = validate_scene_for_video(scene, metadata)
        if not validation.video_compatible:
            raise ConfigurationError(
                "Scene is not compatible with the parent run video: "
                + "; ".join(validation.compatibility_errors)
            )

        derived_run_id = self._new_run_id()
        store = LocalArtifactStore(output_directory)
        derived_directory: Path | None = None
        try:
            derived_directory = store.create_run_directory(derived_run_id)
            source_reference = SourceRunReference(
                source_run_id=manifest.analysis_run.run_id,
                source_run_directory=str(source_directory),
                manifest_sha256=calculate_file_sha256(manifest_path),
                video_metadata_sha256=calculate_file_sha256(metadata_path),
                track_observations_sha256=calculate_file_sha256(tracks_path),
                track_lifecycle_sha256=(
                    calculate_file_sha256(lifecycle_path)
                    if lifecycle_available
                    else None
                ),
                source_video_path=str(source_video),
                source_video_sha256=actual_video_sha256,
            )
            store.write_json(
                derived_directory,
                SOURCE_RUN_REFERENCE_FILENAME,
                source_reference,
            )
            store.write_yaml(
                derived_directory,
                RESOLVED_SCENE_FILENAME,
                scene,
            )

            lifecycle_by_frame = (
                _read_lifecycle_events(lifecycle_path, derived_run_id)
                if lifecycle_available
                else {}
            )
            processor = SceneProcessor(
                scene,
                width_px=metadata.width_px,
                height_px=metadata.height_px,
            )
            summary_counts = _SummaryAccumulator(
                source_run_id=manifest.analysis_run.run_id,
                derived_run_id=derived_run_id,
                scene=scene,
            )
            assignment_writer = SceneAssignmentArtifactWriter(derived_directory)
            trajectory_writer = TrajectoryPointArtifactWriter(derived_directory)
            gate_writer = GateStateArtifactWriter(derived_directory)
            event_frames = iter(sorted(lifecycle_by_frame))
            next_event_frame = next(event_frames, None)
            last_frame = -1
            with ExitStack() as stack:
                gate_sink = stack.enter_context(gate_writer)
                trajectory_sink = stack.enter_context(trajectory_writer)
                assignment_sink = stack.enter_context(assignment_writer)
                for frame_index, observations in _iter_observation_frames(
                    tracks_path,
                    derived_run_id,
                ):
                    if frame_index < last_frame:
                        raise ArtifactStorageError(
                            "Track observations are not ordered by frame_index."
                        )
                    while next_event_frame is not None and next_event_frame < frame_index:
                        processor.apply_lifecycle_events(
                            lifecycle_by_frame[next_event_frame]
                        )
                        next_event_frame = next(event_frames, None)
                    frame_result = processor.process(observations)
                    assignment_sink.write_batch(frame_result.assignments)
                    trajectory_sink.write_batch(frame_result.trajectories)
                    gate_sink.write_batch(frame_result.gate_states)
                    summary_counts.add(frame_result)
                    if next_event_frame == frame_index:
                        processor.apply_lifecycle_events(
                            lifecycle_by_frame[next_event_frame]
                        )
                        next_event_frame = next(event_frames, None)
                    last_frame = frame_index
                while next_event_frame is not None:
                    processor.apply_lifecycle_events(
                        lifecycle_by_frame[next_event_frame]
                    )
                    next_event_frame = next(event_frames, None)

            summary = summary_counts.finish(
                gate_rows=gate_writer.row_count,
                base_warnings=[
                    *validation.warnings,
                    *(
                        []
                        if lifecycle_available
                        else [
                            "Parent lifecycle artifact is absent; terminated "
                            "trajectory histories could not be released early."
                        ]
                    ),
                ],
            )
            summary_path = store.write_json(
                derived_directory,
                CALIBRATION_SUMMARY_FILENAME,
                summary,
            )
            preview_frame = (
                scene.calibration.source_frame_index
                if scene.calibration is not None
                and scene.calibration.source_frame_index is not None
                else 0
            )
            create_scene_preview(
                source_video,
                scene_path,
                derived_directory / SCENE_PREVIEW_FILENAME,
                frame_index=preview_frame,
            )

            generated_artifacts = [
                SOURCE_RUN_REFERENCE_FILENAME,
                RESOLVED_SCENE_FILENAME,
                SCENE_ASSIGNMENT_FILENAME,
                TRAJECTORY_POINT_FILENAME,
                GATE_STATE_FILENAME,
                CALIBRATION_SUMMARY_FILENAME,
                SCENE_PREVIEW_FILENAME,
                CALIBRATION_MANIFEST_FILENAME,
            ]
            calibration_manifest = CalibrationManifest(
                derived_run_id=derived_run_id,
                parent_run_id=manifest.analysis_run.run_id,
                created_at_utc=datetime.now(UTC),
                scene_id=scene.scene_id,
                scene_sha256=calculate_file_sha256(scene_path),
                calibration_status=(
                    scene.calibration.status if scene.calibration is not None else None
                ),
                perception_artifacts_reused=True,
                source_run_reference=SOURCE_RUN_REFERENCE_FILENAME,
                generated_artifacts=generated_artifacts,
                schema_versions={
                    "source_tracks": TRACK_SCHEMA_VERSION,
                    "source_lifecycle": TRACK_LIFECYCLE_SCHEMA_VERSION,
                    "scene_assignments": SCENE_ASSIGNMENT_SCHEMA_VERSION,
                    "trajectory_points": TRAJECTORY_POINT_SCHEMA_VERSION,
                    "gate_states": GATE_STATE_SCHEMA_VERSION,
                },
                warnings=summary.warnings,
            )
            # Completion marker and provenance are deliberately written last.
            derived_manifest_path = store.write_json(
                derived_directory,
                CALIBRATION_MANIFEST_FILENAME,
                calibration_manifest,
            )
        except (Exception, KeyboardInterrupt):
            if derived_directory is not None:
                store.cleanup_run_directory(derived_directory)
            raise

        return SceneReprocessResult(
            derived_run_id=derived_run_id,
            parent_run_id=manifest.analysis_run.run_id,
            output_directory=derived_directory,
            manifest_path=derived_manifest_path,
            summary_path=summary_path,
            summary=summary,
        )

    def _new_run_id(self) -> str:
        value = self._run_id_factory()
        if not isinstance(value, str):
            raise ArtifactStorageError("Derived run ID factory returned a non-string.")
        return value


class _SummaryAccumulator:
    def __init__(
        self,
        *,
        source_run_id: str,
        derived_run_id: str,
        scene: SceneConfiguration,
    ) -> None:
        self.source_run_id = source_run_id
        self.derived_run_id = derived_run_id
        self.scene = scene
        self.active = 0
        self.approach_assigned = 0
        self.lane_assigned = 0
        self.zone_assigned = 0
        self.unassigned = 0
        self.ambiguous = 0
        self.excluded = 0
        self.direction_counts: Counter[TravelDirection] = Counter()
        self.approach_counts: Counter[str] = Counter()
        self.lane_counts: Counter[str] = Counter()
        self.observed_zone_ids: set[str] = set()

    def add(self, result: SceneFrameResult) -> None:
        self.active += len(result.assignments)
        for assignment in result.assignments:
            if assignment.approach_id is not None:
                self.approach_assigned += 1
                self.approach_counts[assignment.approach_id] += 1
            if assignment.lane_id is not None:
                self.lane_assigned += 1
                self.lane_counts[assignment.lane_id] += 1
            if assignment.zone_ids:
                self.zone_assigned += 1
                self.observed_zone_ids.update(assignment.zone_ids)
            if assignment.assignment_status is AssignmentStatus.UNASSIGNED:
                self.unassigned += 1
            elif assignment.assignment_status is AssignmentStatus.AMBIGUOUS:
                self.ambiguous += 1
            elif assignment.assignment_status is AssignmentStatus.EXCLUDED:
                self.excluded += 1
        self.direction_counts.update(
            trajectory.travel_direction for trajectory in result.trajectories
        )

    def finish(
        self,
        *,
        gate_rows: int,
        base_warnings: Sequence[str],
    ) -> CalibrationSummary:
        entry_ids = {
            item.id
            for item in self.scene.zones or []
            if item.zone_type is ZoneType.ENTRY
        }
        exit_ids = {
            item.id
            for item in self.scene.zones or []
            if item.zone_type is ZoneType.EXIT
        }
        observed_entry = sorted(entry_ids & self.observed_zone_ids)
        observed_exit = sorted(exit_ids & self.observed_zone_ids)
        warnings = list(base_warnings)
        if self.active == 0:
            warnings.append("No active observations were available for diagnostics.")
        if self.active > 0 and self.unassigned == self.active:
            warnings.append("All observations are unassigned.")
        if gate_rows == 0:
            warnings.append("No gate states were generated.")
        if not observed_entry:
            warnings.append("No entry zone was observed.")
        if not observed_exit:
            warnings.append("No exit zone was observed.")
        if (
            self.active > 0
            and self.direction_counts[TravelDirection.UNKNOWN] == self.active
        ):
            warnings.append("All direction results are unknown.")
        if self.active > 0 and self.ambiguous / self.active >= 0.25:
            warnings.append(
                "A high share of observations is geometrically ambiguous."
            )
        for label, counts in (
            ("approach polygon", self.approach_counts),
            ("lane polygon", self.lane_counts),
        ):
            assigned = sum(counts.values())
            if assigned >= 10 and counts and max(counts.values()) / assigned >= 0.9:
                warnings.append(f"One {label} receives nearly all assignments.")
        calibration = self.scene.calibration
        if calibration is None:
            warnings.append("Calibration status is unspecified.")
        elif calibration.status.value in {"draft", "placeholder"}:
            warnings.append(
                f"Calibration is still marked {calibration.status.value}."
            )

        denominator = self.active

        def rate(value: int) -> float:
            return value / denominator if denominator else 0.0

        return CalibrationSummary(
            source_run_id=self.source_run_id,
            derived_run_id=self.derived_run_id,
            scene_id=self.scene.scene_id,
            calibration_status=calibration.status if calibration is not None else None,
            active_observations_processed=self.active,
            approach_assigned_observations=self.approach_assigned,
            lane_assigned_observations=self.lane_assigned,
            zone_assigned_observations=self.zone_assigned,
            fully_unassigned_observations=self.unassigned,
            ambiguous_observations=self.ambiguous,
            excluded_observations=self.excluded,
            gate_state_rows=gate_rows,
            toward_junction_rows=self.direction_counts[
                TravelDirection.TOWARD_JUNCTION
            ],
            away_from_junction_rows=self.direction_counts[
                TravelDirection.AWAY_FROM_JUNCTION
            ],
            cross_traffic_rows=self.direction_counts[TravelDirection.CROSSWISE],
            stationary_rows=self.direction_counts[TravelDirection.STATIONARY],
            unknown_direction_rows=self.direction_counts[TravelDirection.UNKNOWN],
            approach_assignment_rate=rate(self.approach_assigned),
            lane_assignment_rate=rate(self.lane_assigned),
            unassigned_rate=rate(self.unassigned),
            observed_entry_zone_ids=observed_entry,
            observed_exit_zone_ids=observed_exit,
            warnings=list(dict.fromkeys(warnings)),
        )


def _read_model_json(
    path: Path,
    model_type: type[ModelType],
    label: str,
) -> ModelType:
    if not path.is_file():
        raise ArtifactStorageError(f"Missing {label}: {path}")
    try:
        raw = path.read_text(encoding="utf-8")
        return model_type.model_validate_json(raw)
    except ArtifactStorageError:
        raise
    except Exception as exc:
        raise ArtifactStorageError(f"Could not read {label} {path}: {exc}") from exc


def _validate_source_parquet(
    path: Path,
    *,
    expected_schema: pa.Schema,
    expected_rows: int,
    label: str,
) -> None:
    if not path.is_file():
        raise ArtifactStorageError(f"Missing parent {label} artifact: {path}")
    validate_parquet_candidate(
        path,
        expected_schema=expected_schema,
        expected_row_count=expected_rows,
        artifact_label=label,
    )


def _iter_observation_frames(
    path: Path,
    derived_run_id: str,
) -> Iterator[tuple[int, list[TrackObservation]]]:
    pending_index: int | None = None
    pending: list[TrackObservation] = []
    try:
        parquet_file = pq.ParquetFile(path)
        for batch in parquet_file.iter_batches(batch_size=4096):
            for row in batch.to_pylist():
                observation = _observation_from_row(row, derived_run_id)
                if pending_index is None:
                    pending_index = observation.frame_index
                if observation.frame_index != pending_index:
                    yield pending_index, pending
                    pending_index = observation.frame_index
                    pending = []
                pending.append(observation)
    except ArtifactStorageError:
        raise
    except Exception as exc:
        raise ArtifactStorageError(
            f"Could not stream canonical track observations {path}: {exc}"
        ) from exc
    if pending_index is not None:
        yield pending_index, pending


def _observation_from_row(row: dict[str, Any], run_id: str) -> TrackObservation:
    return TrackObservation(
        run_id=run_id,
        frame_index=row["frame_index"],
        timestamp_s=row["timestamp_s"],
        track_id=row["track_id"],
        source_detection_id=row["source_detection_id"],
        vehicle_class=VehicleClass(row["vehicle_class"]),
        confidence=row["confidence"],
        bbox=BoundingBox(
            x1=row["x1"],
            y1=row["y1"],
            x2=row["x2"],
            y2=row["y2"],
        ),
        representative_x=row["representative_x"],
        representative_y=row["representative_y"],
        tracking_state=TrackingState(row["tracking_state"]),
    )


def _read_lifecycle_events(
    path: Path,
    derived_run_id: str,
) -> dict[int, list[TrackLifecycleEvent]]:
    events: defaultdict[int, list[TrackLifecycleEvent]] = defaultdict(list)
    try:
        for row in pq.read_table(path).to_pylist():
            event = TrackLifecycleEvent(
                run_id=derived_run_id,
                track_id=row["track_id"],
                event_frame_index=row["event_frame_index"],
                event_timestamp_s=row["event_timestamp_s"],
                previous_state=(
                    TrackingState(row["previous_state"])
                    if row["previous_state"] is not None
                    else None
                ),
                new_state=TrackingState(row["new_state"]),
                reason=TrackLifecycleReason(row["reason"]),
            )
            events[event.event_frame_index].append(event)
    except Exception as exc:
        raise ArtifactStorageError(
            f"Could not read canonical track lifecycle {path}: {exc}"
        ) from exc
    return dict(events)


__all__ = [
    "CALIBRATION_MANIFEST_FILENAME",
    "CALIBRATION_SUMMARY_FILENAME",
    "RESOLVED_SCENE_FILENAME",
    "SCENE_PREVIEW_FILENAME",
    "SOURCE_RUN_REFERENCE_FILENAME",
    "SceneReprocessResult",
    "SceneReprocessService",
]
