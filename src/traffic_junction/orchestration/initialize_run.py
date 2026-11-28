"""Stage 0–6 orchestration for reproducible traffic-demand processing."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator, Sequence
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Protocol, cast

from traffic_junction import __version__
from traffic_junction.aggregation.configuration import (
    AggregationConfiguration,
    aggregation_configuration_sha256,
    load_aggregation_configuration,
)
from traffic_junction.aggregation.models import AggregationResult, ObservationWindow
from traffic_junction.aggregation.processor import AggregationProcessor
from traffic_junction.aggregation.summary import build_aggregation_summary
from traffic_junction.config.loader import load_resolved_configuration
from traffic_junction.config.models import (
    ComputerVisionConfiguration,
    ResolvedConfiguration,
    SceneConfiguration,
)
from traffic_junction.detection.class_mapper import VehicleClassMapper
from traffic_junction.detection.interfaces import Detector
from traffic_junction.detection.yolo_detector import YoloDetector
from traffic_junction.domain.enums import (
    AnalysisStatus,
    AssignmentStatus,
    TrackingState,
    VehicleClass,
)
from traffic_junction.domain.exceptions import (
    ArtifactStorageError,
    ConfigurationError,
    EngineeringAssessmentError,
)
from traffic_junction.domain.models import (
    AggregationRunSummary,
    AnalysisRun,
    CrossingEvent,
    Detection,
    DetectionRunSummary,
    EventRunSummary,
    FrameContext,
    GateState,
    MovementEvent,
    RunManifest,
    SceneAssignment,
    SceneRunSummary,
    TrackingRunSummary,
    TrackLifecycleEvent,
    TrackObservation,
    TrajectoryPoint,
    VideoMetadata,
    ZoneEvent,
)
from traffic_junction.engineering.configuration import (
    engineering_configuration_sha256,
    load_engineering_assessment_configuration,
)
from traffic_junction.engineering.demand_selection import select_design_demand
from traffic_junction.engineering.inputs import build_method_inputs
from traffic_junction.engineering.methods.seaa3842_pretimed import (
    SEAA3842PreTimedSignalMethod,
)
from traffic_junction.engineering.models import EngineeringRunSummary
from traffic_junction.events.processor import EventFrameResult, EventProcessor
from traffic_junction.orchestration.reprocess_engineering import (
    CYCLE_RESULTS_FILENAME,
    ENGINEERING_SUMMARY_FILENAME,
    RESERVE_CAPACITY_FILENAME,
    RESOLVED_ENGINEERING_FILENAME,
    TIMING_PLAN_FILENAME,
    _build_summary,
    _write_parquet_artifacts,
)
from traffic_junction.orchestration.reprocess_events import _EventSummaryAccumulator
from traffic_junction.reporting.aggregation_summary import (
    DEMAND_SUMMARY_FILENAME,
    write_demand_summary,
)
from traffic_junction.reporting.annotated_video import (
    ANNOTATED_VIDEO_FILENAME,
    AnnotatedVideoWriter,
)
from traffic_junction.reporting.scene_overlay import SceneOverlayRenderer
from traffic_junction.reporting.timing_diagram import (
    TIMING_CSV_FILENAME,
    TIMING_PNG_FILENAME,
    write_timing_diagram,
)
from traffic_junction.scene.calibration import require_analysis_ready
from traffic_junction.scene.processor import SceneFrameResult, SceneProcessor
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
from traffic_junction.storage.artifact_store import (
    LocalArtifactStore,
    generate_run_id,
)
from traffic_junction.storage.detection_artifact import (
    DETECTION_ARTIFACT_FILENAME,
    DETECTION_SCHEMA_VERSION,
    DetectionArtifactWriter,
)
from traffic_junction.storage.event_artifact import (
    CROSSING_EVENT_FILENAME,
    EVENT_DIAGNOSTIC_FILENAME,
    MOVEMENT_EVENT_FILENAME,
    ZONE_EVENT_FILENAME,
    CrossingEventArtifactWriter,
    EventDiagnosticArtifactWriter,
    MovementEventArtifactWriter,
    ZoneEventArtifactWriter,
)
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
    TRACK_LIFECYCLE_SCHEMA_VERSION,
    TRACK_SCHEMA_VERSION,
    TrackArtifactWriter,
    TrackLifecycleArtifactWriter,
)
from traffic_junction.tracking.bytetrack_tracker import (
    TRACKER_BACKEND_NAME,
    ByteTrackAdapter,
)
from traffic_junction.tracking.interfaces import Tracker
from traffic_junction.tracking.lifecycle import TrackLifecycleManager
from traffic_junction.video_io.checksum import calculate_file_sha256
from traffic_junction.video_io.frame_stream import FrameStream
from traffic_junction.video_io.probe import VideoProbe, probe_video

logger = logging.getLogger(__name__)

PIPELINE_STAGE = "video_ingestion"
DETECTION_PIPELINE_STAGE = "vehicle_detection"
TRACKING_PIPELINE_STAGE = "multi_object_tracking"
SCENE_PIPELINE_STAGE = "scene_and_trajectory_processing"
EVENT_PIPELINE_STAGE = "traffic_event_extraction"
AGGREGATION_PIPELINE_STAGE = "traffic_aggregation"
ENGINEERING_PIPELINE_STAGE = "junction_engineering_assessment"
MANIFEST_FILENAME = "manifest.json"
RESOLVED_CONFIGURATION_FILENAME = "resolved_config.yaml"
VIDEO_METADATA_FILENAME = "video_metadata.json"
RESOLVED_AGGREGATION_FILENAME = "resolved_aggregation.yaml"

ConfigurationLoader = Callable[
    [str | Path, str | Path, str | Path],
    ResolvedConfiguration,
]
RunIdFactory = Callable[[], str]
ArtifactStoreFactory = Callable[[str | Path], LocalArtifactStore]


class VideoProbeCallable(Protocol):
    """Callable alternative to an object implementing :class:`VideoProbe`."""

    def __call__(
        self,
        video_path: str | Path,
    ) -> VideoMetadata:
        """Open, inspect, and checksum a video into canonical metadata."""


class FrameStreamLike(Protocol):
    """Context-managed stream consumed by the Stage 2 orchestrator."""

    def __enter__(self) -> FrameStreamLike:
        """Open the stream."""

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        """Close the stream."""

    def __iter__(self) -> Iterator[tuple[object, FrameContext]]:
        """Yield frames and canonical context."""


class DetectionWriterLike(Protocol):
    """Bounded-batch detection artifact writer."""

    target_path: Path
    row_count: int

    def __enter__(self) -> DetectionWriterLike:
        """Open the temporary artifact."""

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        """Finalize or abort the artifact."""

    def write_batch(self, detections: Sequence[Detection]) -> None:
        """Append canonical detections."""


class TrackWriterLike(Protocol):
    """Bounded-batch active track artifact writer."""

    target_path: Path
    row_count: int

    def __enter__(self) -> TrackWriterLike:
        """Open the temporary artifact."""

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        """Finalize or abort the artifact."""

    def write_batch(self, observations: Sequence[TrackObservation]) -> None:
        """Append canonical active observations."""


class LifecycleWriterLike(Protocol):
    """Bounded-batch lifecycle transition writer."""

    target_path: Path
    row_count: int
    lost_event_count: int
    terminated_event_count: int

    def __enter__(self) -> LifecycleWriterLike:
        """Open the temporary artifact."""

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        """Finalize or abort the artifact."""

    def write_batch(self, events: Sequence[TrackLifecycleEvent]) -> None:
        """Append canonical lifecycle events."""


class AnnotatedWriterLike(Protocol):
    """Canonical detection/tracking video writer consumed by orchestration."""

    target_path: Path

    def __enter__(self) -> AnnotatedWriterLike:
        """Open the temporary video."""

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        """Finalize or abort the video."""

    def write(
        self,
        frame: object,
        detections: Sequence[Detection],
        *,
        frame_index: int,
        track_observations: Sequence[TrackObservation] | None = None,
        scene_assignments: Sequence[SceneAssignment] | None = None,
        trajectory_points: Sequence[TrajectoryPoint] | None = None,
        crossing_events: Sequence[CrossingEvent] | None = None,
        zone_events: Sequence[ZoneEvent] | None = None,
        movement_events: Sequence[MovementEvent] | None = None,
    ) -> None:
        """Append one annotated frame."""


class SceneWriterLike(Protocol):
    """Bounded-batch writer shared by Stage 4 canonical artifacts."""

    target_path: Path
    row_count: int

    def __enter__(self) -> SceneWriterLike:
        """Open the temporary artifact."""

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        """Finalize or abort the artifact."""


class SceneAssignmentWriterLike(SceneWriterLike, Protocol):
    """Writer for canonical scene assignments."""

    def __enter__(self) -> SceneAssignmentWriterLike:
        """Open the temporary artifact."""

    def write_batch(self, values: Sequence[SceneAssignment]) -> None:
        """Append assignments."""


class TrajectoryWriterLike(SceneWriterLike, Protocol):
    """Writer for canonical trajectory estimates."""

    def __enter__(self) -> TrajectoryWriterLike:
        """Open the temporary artifact."""

    def write_batch(self, values: Sequence[TrajectoryPoint]) -> None:
        """Append trajectory rows."""


class GateStateWriterLike(SceneWriterLike, Protocol):
    """Writer for geometric gate states."""

    def __enter__(self) -> GateStateWriterLike:
        """Open the temporary artifact."""

    def write_batch(self, values: Sequence[GateState]) -> None:
        """Append gate-state rows."""


class SceneProcessorLike(Protocol):
    """Canonical Stage 4 processing surface."""

    def process(
        self,
        observations: Sequence[TrackObservation],
    ) -> SceneFrameResult:
        """Process one frame's active track observations."""

    def apply_lifecycle_events(
        self,
        events: Sequence[TrackLifecycleEvent],
    ) -> None:
        """Release state for terminated tracks."""


FrameStreamFactory = Callable[[Path, str, int | None], FrameStreamLike]
DetectorFactory = Callable[[ComputerVisionConfiguration], Detector]
TrackerFactory = Callable[[ComputerVisionConfiguration, str], Tracker]
DetectionWriterFactory = Callable[[Path], DetectionWriterLike]
TrackWriterFactory = Callable[[Path], TrackWriterLike]
LifecycleWriterFactory = Callable[[Path], LifecycleWriterLike]
AnnotatedWriterFactory = Callable[[Path, int, int, float], AnnotatedWriterLike]
SceneProcessorFactory = Callable[[SceneConfiguration, int, int], SceneProcessorLike]
SceneAssignmentWriterFactory = Callable[[Path], SceneAssignmentWriterLike]
TrajectoryWriterFactory = Callable[[Path], TrajectoryWriterLike]
GateStateWriterFactory = Callable[[Path], GateStateWriterLike]
PackageVersionsProvider = Callable[[], dict[str, str]]


@dataclass(frozen=True, slots=True)
class InitializeRunResult:
    """Models and paths produced by a successful initialization."""

    analysis_run: AnalysisRun
    video_metadata: VideoMetadata
    manifest: RunManifest
    resolved_configuration: ResolvedConfiguration
    manifest_path: Path
    resolved_configuration_path: Path
    video_metadata_path: Path

    @property
    def run_id(self) -> str:
        """Return the initialized run ID."""

        return self.analysis_run.run_id

    @property
    def artifact_directory(self) -> Path:
        """Return the run's artifact directory."""

        return Path(self.analysis_run.artifact_directory)

    @property
    def pipeline_stage_reached(self) -> str:
        """Return the furthest completed pipeline stage."""

        return self.manifest.pipeline_stage_reached

    @property
    def run(self) -> AnalysisRun:
        """Return the analysis run using a concise compatibility name."""

        return self.analysis_run


# Both names read naturally in callers; keep one implementation.
InitializationResult = InitializeRunResult


@dataclass(frozen=True, slots=True)
class AnalyzeRunResult:
    """Canonical summary and paths from a successful Stage 6 run."""

    analysis_run: AnalysisRun
    video_metadata: VideoMetadata
    manifest: RunManifest
    resolved_configuration: ResolvedConfiguration
    manifest_path: Path
    resolved_configuration_path: Path
    video_metadata_path: Path
    resolved_aggregation_path: Path
    detection_artifact_path: Path
    track_artifact_path: Path
    track_lifecycle_artifact_path: Path
    scene_assignment_artifact_path: Path
    trajectory_point_artifact_path: Path
    gate_state_artifact_path: Path
    crossing_event_artifact_path: Path
    zone_event_artifact_path: Path
    movement_event_artifact_path: Path
    event_diagnostic_artifact_path: Path
    interval_count_artifact_path: Path
    movement_demand_artifact_path: Path
    headway_artifact_path: Path
    travel_time_artifact_path: Path
    pcu_demand_artifact_path: Path
    aggregate_statistics_artifact_path: Path
    aggregation_diagnostics_artifact_path: Path
    demand_summary_path: Path
    annotated_video_path: Path | None
    processed_frame_count: int
    detection_row_count: int
    track_observation_row_count: int
    unique_track_count: int
    lost_event_count: int
    terminated_track_count: int
    scene_assignment_row_count: int
    trajectory_point_row_count: int
    gate_state_row_count: int
    crossing_event_row_count: int
    zone_event_row_count: int
    movement_event_row_count: int
    event_diagnostic_row_count: int
    interval_count_row_count: int
    movement_demand_row_count: int
    headway_observation_row_count: int
    travel_time_observation_row_count: int
    pcu_demand_row_count: int
    statistics_row_count: int
    aggregation_diagnostic_row_count: int
    aggregation_summary: AggregationRunSummary
    direction_valid_count: int
    class_counts: dict[VehicleClass, int]
    engineering_summary: EngineeringRunSummary | None = None

    @property
    def run_id(self) -> str:
        """Return the completed run ID."""

        return self.analysis_run.run_id

    @property
    def artifact_directory(self) -> Path:
        """Return the immutable run directory."""

        return Path(self.analysis_run.artifact_directory)

    @property
    def pipeline_stage_reached(self) -> str:
        """Return the completed pipeline stage."""

        return self.manifest.pipeline_stage_reached


def _default_frame_stream_factory(
    video_path: Path,
    run_id: str,
    max_frames: int | None,
) -> FrameStream:
    return FrameStream(video_path, run_id, max_frames=max_frames)


def _default_detector_factory(configuration: ComputerVisionConfiguration) -> Detector:
    if configuration.detector.type.lower() != "yolo":
        raise ConfigurationError(
            f"Unsupported detector type {configuration.detector.type!r}; "
            "Stage 2 supports only 'yolo'."
        )
    return YoloDetector(
        configuration.detector,
        VehicleClassMapper(configuration.classes.source_mapping),
    )


def _default_detection_writer_factory(run_directory: Path) -> DetectionArtifactWriter:
    return DetectionArtifactWriter(run_directory)


def _default_tracker_factory(
    configuration: ComputerVisionConfiguration,
    run_id: str,
) -> Tracker:
    return ByteTrackAdapter(configuration.tracker, run_id)


def _default_track_writer_factory(run_directory: Path) -> TrackWriterLike:
    return cast(TrackWriterLike, TrackArtifactWriter(run_directory))


def _default_lifecycle_writer_factory(
    run_directory: Path,
) -> TrackLifecycleArtifactWriter:
    return TrackLifecycleArtifactWriter(run_directory)


def _default_scene_processor_factory(
    configuration: SceneConfiguration,
    width_px: int,
    height_px: int,
) -> SceneProcessor:
    return SceneProcessor(
        configuration,
        width_px=width_px,
        height_px=height_px,
    )


def _default_scene_assignment_writer_factory(
    run_directory: Path,
) -> SceneAssignmentArtifactWriter:
    return SceneAssignmentArtifactWriter(run_directory)


def _default_trajectory_writer_factory(
    run_directory: Path,
) -> TrajectoryPointArtifactWriter:
    return TrajectoryPointArtifactWriter(run_directory)


def _default_gate_state_writer_factory(
    run_directory: Path,
) -> GateStateArtifactWriter:
    return GateStateArtifactWriter(run_directory)


def _default_annotated_writer_factory(
    run_directory: Path,
    width_px: int,
    height_px: int,
    fps: float,
) -> AnnotatedVideoWriter:
    return AnnotatedVideoWriter(
        run_directory,
        width_px=width_px,
        height_px=height_px,
        fps=fps,
    )


def _default_package_versions() -> dict[str, str]:
    packages = {
        "traffic-junction-analysis": __version__,
    }
    for distribution in (
        "opencv-python",
        "pydantic",
        "pyarrow",
        "shapely",
        "supervision",
        "trackers",
        "ultralytics",
    ):
        try:
            packages[distribution] = version(distribution)
        except PackageNotFoundError:
            continue
    return packages


class InitializeRunService:
    """Coordinate configuration, video ingestion, and immutable artifacts."""

    def __init__(
        self,
        *,
        configuration_loader: ConfigurationLoader = load_resolved_configuration,
        video_probe: VideoProbe | VideoProbeCallable = probe_video,
        run_id_factory: RunIdFactory = generate_run_id,
        artifact_store_factory: ArtifactStoreFactory = LocalArtifactStore,
        artifact_store: LocalArtifactStore | None = None,
        software_version: str = __version__,
        frame_stream_factory: FrameStreamFactory = _default_frame_stream_factory,
        detector_factory: DetectorFactory = _default_detector_factory,
        tracker_factory: TrackerFactory = _default_tracker_factory,
        detection_writer_factory: DetectionWriterFactory = (
            _default_detection_writer_factory
        ),
        track_writer_factory: TrackWriterFactory = _default_track_writer_factory,
        lifecycle_writer_factory: LifecycleWriterFactory = (
            _default_lifecycle_writer_factory
        ),
        scene_processor_factory: SceneProcessorFactory = (
            _default_scene_processor_factory
        ),
        scene_assignment_writer_factory: SceneAssignmentWriterFactory = (
            _default_scene_assignment_writer_factory
        ),
        trajectory_writer_factory: TrajectoryWriterFactory = (
            _default_trajectory_writer_factory
        ),
        gate_state_writer_factory: GateStateWriterFactory = (
            _default_gate_state_writer_factory
        ),
        annotated_writer_factory: AnnotatedWriterFactory = (
            _default_annotated_writer_factory
        ),
        package_versions_provider: PackageVersionsProvider = _default_package_versions,
    ) -> None:
        """Configure dependencies, which may be replaced by tests or adapters."""

        self._configuration_loader = configuration_loader
        self._video_probe = video_probe
        self._run_id_factory = run_id_factory
        self._artifact_store_factory = artifact_store_factory
        self._artifact_store = artifact_store
        self._software_version = software_version
        self._frame_stream_factory = frame_stream_factory
        self._detector_factory = detector_factory
        self._tracker_factory = tracker_factory
        self._detection_writer_factory = detection_writer_factory
        self._track_writer_factory = track_writer_factory
        self._lifecycle_writer_factory = lifecycle_writer_factory
        self._scene_processor_factory = scene_processor_factory
        self._scene_assignment_writer_factory = scene_assignment_writer_factory
        self._trajectory_writer_factory = trajectory_writer_factory
        self._gate_state_writer_factory = gate_state_writer_factory
        self._annotated_writer_factory = annotated_writer_factory
        self._package_versions_provider = package_versions_provider

    def initialize(
        self,
        video_path: str | Path,
        scene_config_path: str | Path,
        cv_config_path: str | Path,
        engineering_config_path: str | Path,
        output_directory: str | Path = "artifacts",
    ) -> InitializeRunResult:
        """Validate inputs and persist one initialized analysis run.

        This initialization-only method performs no detection, tracking, event
        extraction, or engineering calculation.
        """

        video = Path(video_path)
        scene_config = Path(scene_config_path)
        cv_config = Path(cv_config_path)
        engineering_config = Path(engineering_config_path)

        resolved_configuration = self._configuration_loader(
            scene_config,
            cv_config,
            engineering_config,
        )
        # The video boundary validates the MP4 extension, opens and probes the
        # container, releases the capture, and only then streams the checksum.
        video_metadata = self._invoke_video_probe(video)

        run_id = self._run_id_factory()
        store = self._artifact_store or self._artifact_store_factory(
            Path(output_directory)
        )
        run_directory: Path | None = None

        try:
            run_directory = store.create_run_directory(run_id)
            created_at_utc = datetime.now(UTC)
            analysis_run = AnalysisRun(
                run_id=run_id,
                created_at_utc=created_at_utc,
                status=AnalysisStatus.INITIALIZED,
                video_id=video_metadata.video_id,
                video_path=str(video),
                scene_config_id=resolved_configuration.scene.scene_id,
                cv_config_id=(
                    resolved_configuration.computer_vision.cv_config_id
                ),
                engineering_config_id=(
                    resolved_configuration.engineering.engineering_config_id
                ),
                software_version=self._software_version,
                artifact_directory=str(run_directory),
            )
            manifest = RunManifest(
                analysis_run=analysis_run,
                input_files={"video": str(video)},
                configuration_files={
                    "scene": str(scene_config),
                    "computer_vision": str(cv_config),
                    "engineering": str(engineering_config),
                },
                generated_artifacts=[
                    MANIFEST_FILENAME,
                    RESOLVED_CONFIGURATION_FILENAME,
                    VIDEO_METADATA_FILENAME,
                ],
                warnings=[],
                pipeline_stage_reached=PIPELINE_STAGE,
                created_at_utc=created_at_utc,
            )

            resolved_configuration_path = store.write_yaml(
                run_directory,
                RESOLVED_CONFIGURATION_FILENAME,
                resolved_configuration,
            )
            video_metadata_path = store.write_json(
                run_directory,
                VIDEO_METADATA_FILENAME,
                video_metadata,
            )
            # Write the manifest last so its presence signals a complete
            # initialization rather than a partial directory.
            manifest_path = store.write_json(
                run_directory,
                MANIFEST_FILENAME,
                manifest,
            )
        except (Exception, KeyboardInterrupt) as exc:
            if run_directory is not None:
                try:
                    store.cleanup_run_directory(run_directory)
                except ArtifactStorageError as cleanup_error:
                    logger.error(
                        "Could not clean partial run directory %s: %s",
                        run_directory,
                        cleanup_error,
                    )
                    if hasattr(exc, "add_note"):
                        exc.add_note(
                            f"Partial artifact cleanup also failed: {cleanup_error}"
                        )
            raise

        return InitializeRunResult(
            analysis_run=analysis_run,
            video_metadata=video_metadata,
            manifest=manifest,
            resolved_configuration=resolved_configuration,
            manifest_path=manifest_path,
            resolved_configuration_path=resolved_configuration_path,
            video_metadata_path=video_metadata_path,
        )

    def analyze(
        self,
        video_path: str | Path,
        scene_config_path: str | Path,
        cv_config_path: str | Path,
        engineering_config_path: str | Path,
        output_directory: str | Path = "artifacts",
        *,
        aggregation_config_path: str | Path | None = None,
        stage7_engineering_config_path: str | Path | None = None,
        max_frames: int | None = None,
        generate_annotated_video: bool = True,
    ) -> AnalyzeRunResult:
        """Run Stage 0–6 and optionally finalize a Stage 7 assessment."""

        if max_frames is not None and (
            isinstance(max_frames, bool) or not isinstance(max_frames, int) or max_frames <= 0
        ):
            raise ConfigurationError("max_frames must be a positive integer.")

        video = Path(video_path)
        scene_config = Path(scene_config_path)
        cv_config = Path(cv_config_path)
        engineering_config = Path(engineering_config_path)
        aggregation_config = (
            Path(aggregation_config_path)
            if aggregation_config_path is not None
            else None
        )
        stage7_engineering_config = (
            Path(stage7_engineering_config_path)
            if stage7_engineering_config_path is not None
            else None
        )
        aggregation_configuration = (
            load_aggregation_configuration(aggregation_config)
            if aggregation_config is not None
            else AggregationConfiguration()
        )
        aggregation_config_sha = aggregation_configuration_sha256(
            aggregation_configuration
        )
        resolved_configuration = self._configuration_loader(
            scene_config,
            cv_config,
            engineering_config,
        )
        video_metadata = self._invoke_video_probe(video)
        scene_validation = require_analysis_ready(
            resolved_configuration.scene,
            video_metadata,
        )

        run_id = self._run_id_factory()
        store = self._artifact_store or self._artifact_store_factory(Path(output_directory))
        run_directory: Path | None = None
        base_artifacts_ready = False
        created_at_utc = datetime.now(UTC)
        analysis_run: AnalysisRun | None = None
        resolved_configuration_path: Path | None = None
        video_metadata_path: Path | None = None
        resolved_aggregation_path: Path | None = None
        processed_frame_count = 0
        detection_row_count = 0
        track_observation_row_count = 0
        lifecycle_event_row_count = 0
        lost_event_count = 0
        terminated_track_count = 0
        scene_assignment_row_count = 0
        trajectory_point_row_count = 0
        gate_state_row_count = 0
        crossing_event_row_count = 0
        zone_event_row_count = 0
        movement_event_row_count = 0
        event_diagnostic_row_count = 0
        interval_count_row_count = 0
        movement_demand_row_count = 0
        headway_observation_row_count = 0
        travel_time_observation_row_count = 0
        pcu_demand_row_count = 0
        statistics_row_count = 0
        aggregation_diagnostic_row_count = 0
        direction_valid_count = 0
        assignment_status_counts = {
            status: 0 for status in AssignmentStatus
        }
        scene_overlay_enabled = False
        scene_warnings: list[str] = list(scene_validation.warnings)
        unique_track_count = 0
        class_counts = {vehicle_class: 0 for vehicle_class in VehicleClass}
        package_versions = {"traffic-junction-analysis": self._software_version}
        lifecycle_manager: TrackLifecycleManager | None = None
        event_accumulator: _EventSummaryAccumulator | None = None
        accepted_crossings: list[CrossingEvent] = []
        aggregation_movements: list[MovementEvent] = []
        aggregation_result: AggregationResult | None = None
        engineering_summary: EngineeringRunSummary | None = None
        last_frame_context: FrameContext | None = None

        try:
            run_directory = store.create_run_directory(run_id)
            analysis_run = AnalysisRun(
                run_id=run_id,
                created_at_utc=created_at_utc,
                status=AnalysisStatus.INITIALIZED,
                video_id=video_metadata.video_id,
                video_path=str(video),
                scene_config_id=resolved_configuration.scene.scene_id,
                cv_config_id=resolved_configuration.computer_vision.cv_config_id,
                engineering_config_id=(
                    resolved_configuration.engineering.engineering_config_id
                ),
                software_version=self._software_version,
                artifact_directory=str(run_directory),
            )
            resolved_configuration_path = store.write_yaml(
                run_directory,
                RESOLVED_CONFIGURATION_FILENAME,
                resolved_configuration,
            )
            video_metadata_path = store.write_json(
                run_directory,
                VIDEO_METADATA_FILENAME,
                video_metadata,
            )
            resolved_aggregation_path = store.write_yaml(
                run_directory,
                RESOLVED_AGGREGATION_FILENAME,
                aggregation_configuration,
            )
            base_artifacts_ready = True
            package_versions = self._package_versions_provider()

            detector = self._detector_factory(resolved_configuration.computer_vision)
            tracker = self._tracker_factory(
                resolved_configuration.computer_vision,
                run_id,
            )
            tracker.reset()
            lifecycle_manager = TrackLifecycleManager(
                run_id,
                resolved_configuration.computer_vision.tracker.track_buffer_frames,
            )
            detection_writer = self._detection_writer_factory(run_directory)
            track_writer = self._track_writer_factory(run_directory)
            lifecycle_writer = self._lifecycle_writer_factory(run_directory)
            scene_processor = self._scene_processor_factory(
                resolved_configuration.scene,
                video_metadata.width_px,
                video_metadata.height_px,
            )
            assignment_writer = self._scene_assignment_writer_factory(run_directory)
            trajectory_writer = self._trajectory_writer_factory(run_directory)
            gate_state_writer = self._gate_state_writer_factory(run_directory)
            event_processor = EventProcessor(
                resolved_configuration.scene,
                width_px=video_metadata.width_px,
                height_px=video_metadata.height_px,
                run_id=run_id,
            )
            event_accumulator = _EventSummaryAccumulator()
            crossing_writer = CrossingEventArtifactWriter(run_directory)
            zone_writer = ZoneEventArtifactWriter(run_directory)
            movement_writer = MovementEventArtifactWriter(run_directory)
            event_diagnostic_writer = EventDiagnosticArtifactWriter(run_directory)
            aggregation_processor = AggregationProcessor(
                aggregation_configuration
            )
            interval_count_writer = IntervalCountArtifactWriter(run_directory)
            movement_demand_writer = MovementDemandArtifactWriter(run_directory)
            headway_writer = HeadwayArtifactWriter(run_directory)
            travel_time_writer = TravelTimeArtifactWriter(run_directory)
            pcu_writer = PcuDemandArtifactWriter(run_directory)
            statistics_writer = AggregateStatisticsArtifactWriter(run_directory)
            aggregation_diagnostic_writer = (
                AggregationDiagnosticsArtifactWriter(run_directory)
            )
            if isinstance(scene_processor, SceneProcessor):
                scene_warnings = list(
                    dict.fromkeys(
                        [*scene_warnings, *scene_processor.geometry.warnings]
                    )
                )
            annotated_writer: AnnotatedWriterLike | None = None

            with ExitStack() as stack:
                # Contexts exit in reverse order. Enter downstream outputs first
                # so foundational artifacts publish first on a clean exit:
                # detections, tracks, lifecycle, assignments, trajectories,
                # gate states, then optional annotation.
                if generate_annotated_video:
                    annotated_writer = stack.enter_context(
                        self._annotated_writer_factory(
                            run_directory,
                            video_metadata.width_px,
                            video_metadata.height_px,
                            video_metadata.fps,
                        )
                    )
                    if isinstance(annotated_writer, AnnotatedVideoWriter) and isinstance(
                        scene_processor,
                        SceneProcessor,
                    ):
                        annotated_writer.scene_overlay = SceneOverlayRenderer(
                            scene_processor.geometry
                        )
                        scene_overlay_enabled = True
                aggregation_diagnostic_sink = stack.enter_context(
                    aggregation_diagnostic_writer
                )
                statistics_sink = stack.enter_context(statistics_writer)
                pcu_sink = stack.enter_context(pcu_writer)
                travel_time_sink = stack.enter_context(travel_time_writer)
                headway_sink = stack.enter_context(headway_writer)
                movement_demand_sink = stack.enter_context(
                    movement_demand_writer
                )
                interval_count_sink = stack.enter_context(interval_count_writer)
                event_diagnostic_sink = stack.enter_context(event_diagnostic_writer)
                movement_sink = stack.enter_context(movement_writer)
                zone_sink = stack.enter_context(zone_writer)
                crossing_sink = stack.enter_context(crossing_writer)
                gate_state_sink = stack.enter_context(gate_state_writer)
                trajectory_sink = stack.enter_context(trajectory_writer)
                assignment_sink = stack.enter_context(assignment_writer)
                lifecycle_sink = stack.enter_context(lifecycle_writer)
                track_sink = stack.enter_context(track_writer)
                detection_sink = stack.enter_context(detection_writer)
                frame_stream = stack.enter_context(
                    self._frame_stream_factory(video, run_id, max_frames)
                )

                for frame, frame_context in frame_stream:
                    detections = detector.detect(frame, frame_context)
                    observations = tracker.update(detections, frame_context)
                    lifecycle_events = lifecycle_manager.update(
                        observations,
                        frame_context,
                    )
                    scene_frame = scene_processor.process(observations)
                    detection_sink.write_batch(detections)
                    track_sink.write_batch(observations)
                    lifecycle_sink.write_batch(lifecycle_events)
                    assignment_sink.write_batch(scene_frame.assignments)
                    trajectory_sink.write_batch(scene_frame.trajectories)
                    gate_state_sink.write_batch(scene_frame.gate_states)
                    event_frame = event_processor.process(
                        observations,
                        scene_frame.assignments,
                        scene_frame.trajectories,
                        scene_frame.gate_states,
                    )
                    self._write_event_frame(
                        event_frame,
                        crossing_sink,
                        zone_sink,
                        movement_sink,
                        event_diagnostic_sink,
                        event_accumulator,
                    )
                    accepted_crossings.extend(event_frame.crossing_events)
                    aggregation_movements.extend(event_frame.movement_events)
                    scene_processor.apply_lifecycle_events(lifecycle_events)
                    lifecycle_event_frame = event_processor.apply_lifecycle_events(
                        lifecycle_events
                    )
                    self._write_event_frame(
                        lifecycle_event_frame,
                        crossing_sink,
                        zone_sink,
                        movement_sink,
                        event_diagnostic_sink,
                        event_accumulator,
                    )
                    accepted_crossings.extend(
                        lifecycle_event_frame.crossing_events
                    )
                    aggregation_movements.extend(
                        lifecycle_event_frame.movement_events
                    )
                    if annotated_writer is not None:
                        self._write_annotated_frame(
                            annotated_writer,
                            frame=frame,
                            detections=detections,
                            frame_index=frame_context.frame_index,
                            observations=observations,
                            scene_frame=scene_frame,
                            event_frame=event_frame,
                        )
                    processed_frame_count += 1
                    detection_row_count += len(detections)
                    track_observation_row_count += len(observations)
                    lifecycle_event_row_count += len(lifecycle_events)
                    scene_assignment_row_count += len(scene_frame.assignments)
                    trajectory_point_row_count += len(scene_frame.trajectories)
                    gate_state_row_count += len(scene_frame.gate_states)
                    direction_valid_count += sum(
                        item.direction_valid for item in scene_frame.trajectories
                    )
                    for assignment in scene_frame.assignments:
                        assignment_status_counts[assignment.assignment_status] += 1
                    lost_event_count += sum(
                        event.new_state is TrackingState.LOST
                        for event in lifecycle_events
                    )
                    last_frame_context = frame_context
                    for detection in detections:
                        class_counts[detection.vehicle_class] += 1

                final_events = lifecycle_manager.finalize(last_frame_context)
                lifecycle_sink.write_batch(final_events)
                scene_processor.apply_lifecycle_events(final_events)
                final_event_frame = event_processor.apply_lifecycle_events(final_events)
                self._write_event_frame(
                    final_event_frame,
                    crossing_sink,
                    zone_sink,
                    movement_sink,
                    event_diagnostic_sink,
                    event_accumulator,
                )
                accepted_crossings.extend(final_event_frame.crossing_events)
                aggregation_movements.extend(final_event_frame.movement_events)
                lifecycle_event_row_count += len(final_events)
                for crossing in sorted(
                    accepted_crossings,
                    key=lambda item: (item.event_timestamp_s, item.event_id),
                ):
                    aggregation_processor.process_crossing_event(crossing)
                for movement in sorted(
                    aggregation_movements,
                    key=lambda item: (item.event_timestamp_s, item.event_id),
                ):
                    aggregation_processor.process_movement_event(movement)
                observation_duration = processed_frame_count / video_metadata.fps
                aggregation_result = aggregation_processor.finalize(
                    ObservationWindow(
                        run_id=run_id,
                        start_s=0.0,
                        end_s=observation_duration,
                    )
                )
                interval_count_sink.write_batch(
                    aggregation_result.interval_counts
                )
                movement_demand_sink.write_batch(
                    aggregation_result.movement_demand
                )
                headway_sink.write_batch(aggregation_result.headways)
                travel_time_sink.write_batch(aggregation_result.travel_times)
                pcu_sink.write_batch(aggregation_result.pcu_demand)
                statistics_sink.write_batch(aggregation_result.statistics)
                aggregation_diagnostic_sink.write_batch(
                    aggregation_result.diagnostics
                )

            # Writer summaries are authoritative after their candidates were
            # reopened, schema/row-count checked, and published.
            detection_row_count = detection_writer.row_count
            track_observation_row_count = track_writer.row_count
            lifecycle_event_row_count = lifecycle_writer.row_count
            scene_assignment_row_count = assignment_writer.row_count
            trajectory_point_row_count = trajectory_writer.row_count
            gate_state_row_count = gate_state_writer.row_count
            crossing_event_row_count = crossing_writer.row_count
            zone_event_row_count = zone_writer.row_count
            movement_event_row_count = movement_writer.row_count
            event_diagnostic_row_count = event_diagnostic_writer.row_count
            interval_count_row_count = interval_count_writer.row_count
            movement_demand_row_count = movement_demand_writer.row_count
            headway_observation_row_count = headway_writer.row_count
            travel_time_observation_row_count = travel_time_writer.row_count
            pcu_demand_row_count = pcu_writer.row_count
            statistics_row_count = statistics_writer.row_count
            aggregation_diagnostic_row_count = (
                aggregation_diagnostic_writer.row_count
            )
            lost_event_count = lifecycle_writer.lost_event_count
            detection_artifact_path = detection_writer.target_path
            track_artifact_path = track_writer.target_path
            track_lifecycle_artifact_path = lifecycle_writer.target_path
            scene_assignment_artifact_path = assignment_writer.target_path
            trajectory_point_artifact_path = trajectory_writer.target_path
            gate_state_artifact_path = gate_state_writer.target_path
            crossing_event_artifact_path = crossing_writer.target_path
            zone_event_artifact_path = zone_writer.target_path
            movement_event_artifact_path = movement_writer.target_path
            event_diagnostic_artifact_path = event_diagnostic_writer.target_path
            interval_count_artifact_path = interval_count_writer.target_path
            movement_demand_artifact_path = movement_demand_writer.target_path
            headway_artifact_path = headway_writer.target_path
            travel_time_artifact_path = travel_time_writer.target_path
            pcu_demand_artifact_path = pcu_writer.target_path
            aggregate_statistics_artifact_path = statistics_writer.target_path
            aggregation_diagnostics_artifact_path = (
                aggregation_diagnostic_writer.target_path
            )
            unique_track_count = lifecycle_manager.unique_track_count
            terminated_track_count = lifecycle_writer.terminated_event_count
            annotated_video_path = (
                annotated_writer.target_path if annotated_writer is not None else None
            )
            completed_run = analysis_run.model_copy(
                update={"status": AnalysisStatus.COMPLETED}
            )
            detection_summary = self._detection_summary(
                resolved_configuration.computer_vision,
                processed_frame_count=processed_frame_count,
                detection_row_count=detection_row_count,
                annotated_video_generated=annotated_video_path is not None,
                class_counts=class_counts,
                package_versions=package_versions,
            )
            tracking_summary = self._tracking_summary(
                resolved_configuration.computer_vision,
                observation_row_count=track_observation_row_count,
                lifecycle_event_row_count=lifecycle_event_row_count,
                unique_track_count=unique_track_count,
                lost_event_count=lost_event_count,
                terminated_track_count=terminated_track_count,
                package_versions=package_versions,
            )
            scene_summary = self._scene_summary(
                resolved_configuration.scene,
                video_metadata=video_metadata,
                assignment_row_count=scene_assignment_row_count,
                trajectory_row_count=trajectory_point_row_count,
                gate_state_row_count=gate_state_row_count,
                direction_valid_count=direction_valid_count,
                assignment_status_counts=assignment_status_counts,
                scene_overlay_generated=(
                    scene_overlay_enabled and annotated_video_path is not None
                ),
                warnings=scene_warnings,
            )
            event_summary: EventRunSummary = event_accumulator.finish([])
            if aggregation_result is None:
                raise RuntimeError("Stage 6 completed without aggregation results.")
            demand_summary_path = write_demand_summary(
                run_directory, aggregation_result
            )
            aggregation_summary = build_aggregation_summary(
                aggregation_result,
                configuration=aggregation_configuration,
                configuration_sha256=aggregation_config_sha,
                source_run_id=run_id,
                crossing_events=accepted_crossings,
                movement_events=aggregation_movements,
            )
            engineering_artifacts: list[str] = []
            pipeline_stage_reached = AGGREGATION_PIPELINE_STAGE
            if stage7_engineering_config is not None:
                try:
                    assessment_configuration = (
                        load_engineering_assessment_configuration(
                            stage7_engineering_config
                        )
                    )
                    engineering_demand = select_design_demand(
                        aggregation_result.movement_demand,
                        aggregation_result.pcu_demand,
                        assessment_configuration.design_period,
                        aggregation_result.interval_counts,
                    )
                    geometry, signal_plan, assumptions = build_method_inputs(
                        assessment_configuration
                    )
                    engineering_assessment = (
                        SEAA3842PreTimedSignalMethod().assess(
                            engineering_demand,
                            geometry,
                            signal_plan,
                            assumptions,
                        )
                    )
                except (ConfigurationError, EngineeringAssessmentError) as exc:
                    scene_warnings.append(
                        "Stage 7 was not run; valid Stage 6 artifacts were "
                        f"preserved: {exc}"
                    )
                else:
                    engineering_config_sha = engineering_configuration_sha256(
                        assessment_configuration
                    )
                    store.write_yaml(
                        run_directory,
                        RESOLVED_ENGINEERING_FILENAME,
                        assessment_configuration,
                    )
                    engineering_row_counts = _write_parquet_artifacts(
                        run_directory, engineering_assessment
                    )
                    store.write_json(
                        run_directory,
                        CYCLE_RESULTS_FILENAME,
                        engineering_assessment.cycle_selection,
                    )
                    store.write_json(
                        run_directory,
                        RESERVE_CAPACITY_FILENAME,
                        engineering_assessment.reserve_capacity,
                    )
                    store.write_json(
                        run_directory,
                        TIMING_PLAN_FILENAME,
                        engineering_assessment.timing_plan,
                    )
                    write_timing_diagram(
                        run_directory, engineering_assessment.timing_plan
                    )
                    engineering_summary = _build_summary(
                        engineering_assessment,
                        assessment_configuration,
                        engineering_config_sha,
                        engineering_row_counts,
                    )
                    store.write_json(
                        run_directory,
                        ENGINEERING_SUMMARY_FILENAME,
                        engineering_summary,
                    )
                    engineering_artifacts = [
                        RESOLVED_ENGINEERING_FILENAME,
                        "design_demand.parquet",
                        "lane_group_demand.parquet",
                        "saturation_flow_results.parquet",
                        "flow_ratio_results.parquet",
                        "phase_results.parquet",
                        "lane_group_capacity.parquet",
                        CYCLE_RESULTS_FILENAME,
                        RESERVE_CAPACITY_FILENAME,
                        TIMING_PLAN_FILENAME,
                        TIMING_CSV_FILENAME,
                        TIMING_PNG_FILENAME,
                        "engineering_warnings.parquet",
                        ENGINEERING_SUMMARY_FILENAME,
                    ]
                    pipeline_stage_reached = ENGINEERING_PIPELINE_STAGE
                    scene_warnings.extend(engineering_summary.warnings)
            generated_artifacts = [
                MANIFEST_FILENAME,
                RESOLVED_CONFIGURATION_FILENAME,
                VIDEO_METADATA_FILENAME,
                RESOLVED_AGGREGATION_FILENAME,
                DETECTION_ARTIFACT_FILENAME,
                TRACK_ARTIFACT_FILENAME,
                TRACK_LIFECYCLE_FILENAME,
                SCENE_ASSIGNMENT_FILENAME,
                TRAJECTORY_POINT_FILENAME,
                GATE_STATE_FILENAME,
                CROSSING_EVENT_FILENAME,
                ZONE_EVENT_FILENAME,
                MOVEMENT_EVENT_FILENAME,
                EVENT_DIAGNOSTIC_FILENAME,
                INTERVAL_COUNT_FILENAME,
                MOVEMENT_DEMAND_FILENAME,
                HEADWAY_FILENAME,
                TRAVEL_TIME_FILENAME,
                PCU_DEMAND_FILENAME,
                AGGREGATE_STATISTICS_FILENAME,
                AGGREGATION_DIAGNOSTICS_FILENAME,
                DEMAND_SUMMARY_FILENAME,
                *engineering_artifacts,
            ]
            if annotated_video_path is not None:
                generated_artifacts.append(ANNOTATED_VIDEO_FILENAME)
            artifact_checksums = {
                filename: calculate_file_sha256(run_directory / filename)
                for filename in generated_artifacts
                if filename != MANIFEST_FILENAME
            }
            manifest = RunManifest(
                analysis_run=completed_run,
                input_files={"video": str(video)},
                configuration_files={
                    "scene": str(scene_config),
                    "computer_vision": str(cv_config),
                    "engineering": str(engineering_config),
                    "aggregation": (
                        str(aggregation_config)
                        if aggregation_config is not None
                        else "[built-in defaults]"
                    ),
                    **(
                        {"stage7_engineering": str(stage7_engineering_config)}
                        if stage7_engineering_config is not None
                        else {}
                    ),
                },
                generated_artifacts=generated_artifacts,
                warnings=scene_warnings,
                pipeline_stage_reached=pipeline_stage_reached,
                created_at_utc=created_at_utc,
                detection=detection_summary,
                tracking=tracking_summary,
                scene_processing=scene_summary,
                event_processing=event_summary,
                aggregation=aggregation_summary,
                engineering=(
                    engineering_summary.model_dump(mode="json")
                    if engineering_summary is not None
                    else None
                ),
                artifact_checksums=artifact_checksums,
            )
            manifest_path = store.write_json(run_directory, MANIFEST_FILENAME, manifest)
        except (Exception, KeyboardInterrupt) as exc:
            if run_directory is not None:
                if base_artifacts_ready and analysis_run is not None:
                    if lifecycle_manager is not None:
                        unique_track_count = lifecycle_manager.unique_track_count
                        terminated_track_count = (
                            lifecycle_manager.terminated_track_count
                        )
                    self._write_failed_analysis_manifest(
                        store=store,
                        run_directory=run_directory,
                        analysis_run=analysis_run,
                        video=video,
                        scene_config=scene_config,
                        cv_config=cv_config,
                        engineering_config=engineering_config,
                        aggregation_config=aggregation_config,
                        aggregation_configuration=aggregation_configuration,
                        aggregation_config_sha=aggregation_config_sha,
                        computer_vision=resolved_configuration.computer_vision,
                        scene_configuration=resolved_configuration.scene,
                        video_metadata=video_metadata,
                        created_at_utc=created_at_utc,
                        processed_frame_count=processed_frame_count,
                        detection_row_count=detection_row_count,
                        track_observation_row_count=track_observation_row_count,
                        lifecycle_event_row_count=lifecycle_event_row_count,
                        unique_track_count=unique_track_count,
                        lost_event_count=lost_event_count,
                        terminated_track_count=terminated_track_count,
                        scene_assignment_row_count=scene_assignment_row_count,
                        trajectory_point_row_count=trajectory_point_row_count,
                        gate_state_row_count=gate_state_row_count,
                        direction_valid_count=direction_valid_count,
                        assignment_status_counts=assignment_status_counts,
                        scene_overlay_enabled=scene_overlay_enabled,
                        scene_warnings=scene_warnings,
                        event_summary=(
                            event_accumulator.finish([])
                            if event_accumulator is not None
                            else None
                        ),
                        aggregation_result=aggregation_result,
                        crossing_events=accepted_crossings,
                        movement_events=aggregation_movements,
                        class_counts=class_counts,
                        package_versions=package_versions,
                        error=exc,
                    )
                else:
                    try:
                        store.cleanup_run_directory(run_directory)
                    except ArtifactStorageError as cleanup_error:
                        logger.error(
                            "Could not clean partial run directory %s: %s",
                            run_directory,
                            cleanup_error,
                        )
            raise

        if (
            resolved_configuration_path is None
            or video_metadata_path is None
            or resolved_aggregation_path is None
        ):
            raise RuntimeError("Stage 6 completed without initialized metadata paths.")
        return AnalyzeRunResult(
            analysis_run=completed_run,
            video_metadata=video_metadata,
            manifest=manifest,
            resolved_configuration=resolved_configuration,
            manifest_path=manifest_path,
            resolved_configuration_path=resolved_configuration_path,
            video_metadata_path=video_metadata_path,
            resolved_aggregation_path=resolved_aggregation_path,
            detection_artifact_path=detection_artifact_path,
            track_artifact_path=track_artifact_path,
            track_lifecycle_artifact_path=track_lifecycle_artifact_path,
            scene_assignment_artifact_path=scene_assignment_artifact_path,
            trajectory_point_artifact_path=trajectory_point_artifact_path,
            gate_state_artifact_path=gate_state_artifact_path,
            crossing_event_artifact_path=crossing_event_artifact_path,
            zone_event_artifact_path=zone_event_artifact_path,
            movement_event_artifact_path=movement_event_artifact_path,
            event_diagnostic_artifact_path=event_diagnostic_artifact_path,
            interval_count_artifact_path=interval_count_artifact_path,
            movement_demand_artifact_path=movement_demand_artifact_path,
            headway_artifact_path=headway_artifact_path,
            travel_time_artifact_path=travel_time_artifact_path,
            pcu_demand_artifact_path=pcu_demand_artifact_path,
            aggregate_statistics_artifact_path=aggregate_statistics_artifact_path,
            aggregation_diagnostics_artifact_path=(
                aggregation_diagnostics_artifact_path
            ),
            demand_summary_path=demand_summary_path,
            annotated_video_path=annotated_video_path,
            processed_frame_count=processed_frame_count,
            detection_row_count=detection_row_count,
            track_observation_row_count=track_observation_row_count,
            unique_track_count=unique_track_count,
            lost_event_count=lost_event_count,
            terminated_track_count=terminated_track_count,
            scene_assignment_row_count=scene_assignment_row_count,
            trajectory_point_row_count=trajectory_point_row_count,
            gate_state_row_count=gate_state_row_count,
            crossing_event_row_count=crossing_event_row_count,
            zone_event_row_count=zone_event_row_count,
            movement_event_row_count=movement_event_row_count,
            event_diagnostic_row_count=event_diagnostic_row_count,
            interval_count_row_count=interval_count_row_count,
            movement_demand_row_count=movement_demand_row_count,
            headway_observation_row_count=headway_observation_row_count,
            travel_time_observation_row_count=travel_time_observation_row_count,
            pcu_demand_row_count=pcu_demand_row_count,
            statistics_row_count=statistics_row_count,
            aggregation_diagnostic_row_count=aggregation_diagnostic_row_count,
            aggregation_summary=aggregation_summary,
            direction_valid_count=direction_valid_count,
            class_counts=class_counts,
            engineering_summary=engineering_summary,
        )

    def initialize_run(
        self,
        video_path: str | Path,
        scene_config_path: str | Path,
        cv_config_path: str | Path,
        engineering_config_path: str | Path,
        output_directory: str | Path = "artifacts",
    ) -> InitializeRunResult:
        """Alias for :meth:`initialize` for explicit application code."""

        return self.initialize(
            video_path=video_path,
            scene_config_path=scene_config_path,
            cv_config_path=cv_config_path,
            engineering_config_path=engineering_config_path,
            output_directory=output_directory,
        )

    def _detection_summary(
        self,
        computer_vision: ComputerVisionConfiguration,
        *,
        processed_frame_count: int,
        detection_row_count: int,
        annotated_video_generated: bool,
        class_counts: dict[VehicleClass, int],
        package_versions: dict[str, str],
    ) -> DetectionRunSummary:
        detector = computer_vision.detector
        return DetectionRunSummary(
            detector_type=detector.type,
            model_identifier=detector.model,
            confidence_threshold=detector.confidence_threshold,
            iou_threshold=detector.iou_threshold,
            device=detector.device,
            processed_frame_count=processed_frame_count,
            detection_row_count=detection_row_count,
            detection_schema_version=DETECTION_SCHEMA_VERSION,
            annotated_video_generated=annotated_video_generated,
            class_counts=class_counts,
            package_versions=package_versions,
        )

    def _tracking_summary(
        self,
        computer_vision: ComputerVisionConfiguration,
        *,
        observation_row_count: int,
        lifecycle_event_row_count: int,
        unique_track_count: int,
        lost_event_count: int,
        terminated_track_count: int,
        package_versions: dict[str, str],
    ) -> TrackingRunSummary:
        tracker = computer_vision.tracker
        return TrackingRunSummary(
            tracker_type=tracker.type,
            tracker_backend=TRACKER_BACKEND_NAME,
            tracker_version=package_versions.get("trackers", "unknown"),
            track_high_threshold=tracker.track_high_threshold,
            track_low_threshold=tracker.track_low_threshold,
            match_threshold=tracker.match_threshold,
            track_buffer_frames=tracker.track_buffer_frames,
            observation_row_count=observation_row_count,
            lifecycle_event_row_count=lifecycle_event_row_count,
            unique_track_count=unique_track_count,
            active_observation_count=observation_row_count,
            lost_event_count=lost_event_count,
            terminated_track_count=terminated_track_count,
            track_schema_version=TRACK_SCHEMA_VERSION,
            lifecycle_schema_version=TRACK_LIFECYCLE_SCHEMA_VERSION,
        )

    def _scene_summary(
        self,
        configuration: SceneConfiguration,
        *,
        video_metadata: VideoMetadata,
        assignment_row_count: int,
        trajectory_row_count: int,
        gate_state_row_count: int,
        direction_valid_count: int,
        assignment_status_counts: dict[AssignmentStatus, int],
        scene_overlay_generated: bool,
        warnings: list[str],
    ) -> SceneRunSummary:
        return SceneRunSummary(
            coordinate_system=configuration.coordinate_system,
            reference_width_px=video_metadata.width_px,
            reference_height_px=video_metadata.height_px,
            assignment_row_count=assignment_row_count,
            trajectory_row_count=trajectory_row_count,
            gate_state_row_count=gate_state_row_count,
            assigned_observation_count=assignment_status_counts[
                AssignmentStatus.ASSIGNED
            ],
            partial_observation_count=assignment_status_counts[
                AssignmentStatus.PARTIAL
            ],
            ambiguous_observation_count=assignment_status_counts[
                AssignmentStatus.AMBIGUOUS
            ],
            excluded_observation_count=assignment_status_counts[
                AssignmentStatus.EXCLUDED
            ],
            unassigned_observation_count=assignment_status_counts[
                AssignmentStatus.UNASSIGNED
            ],
            direction_valid_count=direction_valid_count,
            assignment_schema_version=SCENE_ASSIGNMENT_SCHEMA_VERSION,
            trajectory_schema_version=TRAJECTORY_POINT_SCHEMA_VERSION,
            gate_state_schema_version=GATE_STATE_SCHEMA_VERSION,
            scene_preview_generated=False,
            scene_overlay_generated=scene_overlay_generated,
            warnings=warnings,
        )

    @staticmethod
    def _write_event_frame(
        result: EventFrameResult,
        crossing_sink: CrossingEventArtifactWriter,
        zone_sink: ZoneEventArtifactWriter,
        movement_sink: MovementEventArtifactWriter,
        diagnostic_sink: EventDiagnosticArtifactWriter,
        accumulator: _EventSummaryAccumulator,
    ) -> None:
        """Publish one bounded Stage 5 result and update manifest counters."""

        crossing_sink.write_batch(result.crossing_events)
        zone_sink.write_batch(result.zone_events)
        movement_sink.write_batch(result.movement_events)
        diagnostic_sink.write_batch(result.diagnostics)
        accumulator.add(result)

    @staticmethod
    def _write_annotated_frame(
        writer: AnnotatedWriterLike,
        *,
        frame: object,
        detections: Sequence[Detection],
        frame_index: int,
        observations: Sequence[TrackObservation],
        scene_frame: SceneFrameResult,
        event_frame: EventFrameResult,
    ) -> None:
        """Pass Stage 4 overlays to the built-in writer while preserving adapters."""

        if isinstance(writer, AnnotatedVideoWriter):
            writer.write(
                frame,
                detections,
                frame_index=frame_index,
                track_observations=observations,
                scene_assignments=scene_frame.assignments,
                trajectory_points=scene_frame.trajectories,
                crossing_events=event_frame.crossing_events,
                zone_events=event_frame.zone_events,
                movement_events=event_frame.movement_events,
            )
        else:
            writer.write(
                frame,
                detections,
                frame_index=frame_index,
                track_observations=observations,
            )

    def _write_failed_analysis_manifest(
        self,
        *,
        store: LocalArtifactStore,
        run_directory: Path,
        analysis_run: AnalysisRun,
        video: Path,
        scene_config: Path,
        cv_config: Path,
        engineering_config: Path,
        aggregation_config: Path | None,
        aggregation_configuration: AggregationConfiguration,
        aggregation_config_sha: str,
        computer_vision: ComputerVisionConfiguration,
        scene_configuration: SceneConfiguration,
        video_metadata: VideoMetadata,
        created_at_utc: datetime,
        processed_frame_count: int,
        detection_row_count: int,
        track_observation_row_count: int,
        lifecycle_event_row_count: int,
        unique_track_count: int,
        lost_event_count: int,
        terminated_track_count: int,
        scene_assignment_row_count: int,
        trajectory_point_row_count: int,
        gate_state_row_count: int,
        direction_valid_count: int,
        assignment_status_counts: dict[AssignmentStatus, int],
        scene_overlay_enabled: bool,
        scene_warnings: list[str],
        event_summary: EventRunSummary | None,
        aggregation_result: AggregationResult | None,
        crossing_events: Sequence[CrossingEvent],
        movement_events: Sequence[MovementEvent],
        class_counts: dict[VehicleClass, int],
        package_versions: dict[str, str],
        error: BaseException,
    ) -> None:
        """Persist a truthful failed manifest while retaining valid artifacts."""

        detection_path = run_directory / DETECTION_ARTIFACT_FILENAME
        track_path = run_directory / TRACK_ARTIFACT_FILENAME
        lifecycle_path = run_directory / TRACK_LIFECYCLE_FILENAME
        assignment_path = run_directory / SCENE_ASSIGNMENT_FILENAME
        trajectory_path = run_directory / TRAJECTORY_POINT_FILENAME
        gate_state_path = run_directory / GATE_STATE_FILENAME
        annotated_path = run_directory / ANNOTATED_VIDEO_FILENAME
        crossing_path = run_directory / CROSSING_EVENT_FILENAME
        zone_event_path = run_directory / ZONE_EVENT_FILENAME
        movement_path = run_directory / MOVEMENT_EVENT_FILENAME
        event_diagnostic_path = run_directory / EVENT_DIAGNOSTIC_FILENAME
        resolved_aggregation_path = run_directory / RESOLVED_AGGREGATION_FILENAME
        aggregation_paths = [
            run_directory / INTERVAL_COUNT_FILENAME,
            run_directory / MOVEMENT_DEMAND_FILENAME,
            run_directory / HEADWAY_FILENAME,
            run_directory / TRAVEL_TIME_FILENAME,
            run_directory / PCU_DEMAND_FILENAME,
            run_directory / AGGREGATE_STATISTICS_FILENAME,
            run_directory / AGGREGATION_DIAGNOSTICS_FILENAME,
            run_directory / DEMAND_SUMMARY_FILENAME,
        ]
        generated_artifacts = [
            MANIFEST_FILENAME,
            RESOLVED_CONFIGURATION_FILENAME,
            VIDEO_METADATA_FILENAME,
        ]
        detection_exists = detection_path.is_file()
        track_exists = track_path.is_file()
        lifecycle_exists = lifecycle_path.is_file()
        assignment_exists = assignment_path.is_file()
        trajectory_exists = trajectory_path.is_file()
        gate_state_exists = gate_state_path.is_file()
        annotated_exists = annotated_path.is_file()
        crossing_exists = crossing_path.is_file()
        zone_event_exists = zone_event_path.is_file()
        movement_exists = movement_path.is_file()
        event_diagnostic_exists = event_diagnostic_path.is_file()
        aggregation_exists = events_exist = False
        tracking_exists = detection_exists and track_exists and lifecycle_exists
        scene_exists = (
            tracking_exists
            and assignment_exists
            and trajectory_exists
            and gate_state_exists
        )
        events_exist = (
            scene_exists
            and crossing_exists
            and zone_event_exists
            and movement_exists
            and event_diagnostic_exists
        )
        aggregation_exists = (
            events_exist
            and resolved_aggregation_path.is_file()
            and all(path.is_file() for path in aggregation_paths)
        )

        if detection_exists:
            generated_artifacts.append(DETECTION_ARTIFACT_FILENAME)
        if track_exists:
            generated_artifacts.append(TRACK_ARTIFACT_FILENAME)
        if lifecycle_exists:
            generated_artifacts.append(TRACK_LIFECYCLE_FILENAME)
        if assignment_exists:
            generated_artifacts.append(SCENE_ASSIGNMENT_FILENAME)
        if trajectory_exists:
            generated_artifacts.append(TRAJECTORY_POINT_FILENAME)
        if gate_state_exists:
            generated_artifacts.append(GATE_STATE_FILENAME)
        if crossing_exists:
            generated_artifacts.append(CROSSING_EVENT_FILENAME)
        if zone_event_exists:
            generated_artifacts.append(ZONE_EVENT_FILENAME)
        if movement_exists:
            generated_artifacts.append(MOVEMENT_EVENT_FILENAME)
        if event_diagnostic_exists:
            generated_artifacts.append(EVENT_DIAGNOSTIC_FILENAME)
        if resolved_aggregation_path.is_file():
            generated_artifacts.append(RESOLVED_AGGREGATION_FILENAME)
        for path in aggregation_paths:
            if path.is_file():
                generated_artifacts.append(path.name)
        if annotated_exists:
            generated_artifacts.append(ANNOTATED_VIDEO_FILENAME)
        if aggregation_exists:
            pipeline_stage_reached = AGGREGATION_PIPELINE_STAGE
        elif events_exist:
            pipeline_stage_reached = EVENT_PIPELINE_STAGE
        elif scene_exists:
            pipeline_stage_reached = SCENE_PIPELINE_STAGE
        elif tracking_exists:
            pipeline_stage_reached = TRACKING_PIPELINE_STAGE
        elif detection_exists:
            pipeline_stage_reached = DETECTION_PIPELINE_STAGE
        else:
            pipeline_stage_reached = PIPELINE_STAGE
        failed_manifest = RunManifest(
            analysis_run=analysis_run.model_copy(
                update={"status": AnalysisStatus.FAILED}
            ),
            input_files={"video": str(video)},
            configuration_files={
                "scene": str(scene_config),
                "computer_vision": str(cv_config),
                "engineering": str(engineering_config),
                "aggregation": (
                    str(aggregation_config)
                    if aggregation_config is not None
                    else "[built-in defaults]"
                ),
            },
            generated_artifacts=generated_artifacts,
            warnings=[f"{type(error).__name__}: {error}", *scene_warnings],
            pipeline_stage_reached=pipeline_stage_reached,
            created_at_utc=created_at_utc,
            detection=(
                self._detection_summary(
                    computer_vision,
                    processed_frame_count=processed_frame_count,
                    detection_row_count=detection_row_count,
                    annotated_video_generated=annotated_exists,
                    class_counts=class_counts,
                    package_versions=package_versions,
                )
                if detection_exists
                else None
            ),
            tracking=(
                self._tracking_summary(
                    computer_vision,
                    observation_row_count=track_observation_row_count,
                    lifecycle_event_row_count=lifecycle_event_row_count,
                    unique_track_count=unique_track_count,
                    lost_event_count=lost_event_count,
                    terminated_track_count=terminated_track_count,
                    package_versions=package_versions,
                )
                if tracking_exists
                else None
            ),
            scene_processing=(
                self._scene_summary(
                    scene_configuration,
                    video_metadata=video_metadata,
                    assignment_row_count=scene_assignment_row_count,
                    trajectory_row_count=trajectory_point_row_count,
                    gate_state_row_count=gate_state_row_count,
                    direction_valid_count=direction_valid_count,
                    assignment_status_counts=assignment_status_counts,
                    scene_overlay_generated=(
                        scene_overlay_enabled and annotated_exists
                    ),
                    warnings=scene_warnings,
                )
                if scene_exists
                else None
            ),
            event_processing=event_summary if events_exist else None,
            aggregation=(
                build_aggregation_summary(
                    aggregation_result,
                    configuration=aggregation_configuration,
                    configuration_sha256=aggregation_config_sha,
                    source_run_id=analysis_run.run_id,
                    crossing_events=crossing_events,
                    movement_events=movement_events,
                )
                if aggregation_exists and aggregation_result is not None
                else None
            ),
            artifact_checksums={
                filename: calculate_file_sha256(run_directory / filename)
                for filename in generated_artifacts
                if filename != MANIFEST_FILENAME
            },
        )
        try:
            store.write_json(run_directory, MANIFEST_FILENAME, failed_manifest)
        except ArtifactStorageError as manifest_error:
            logger.error(
                "Could not persist failed manifest in %s: %s",
                run_directory,
                manifest_error,
            )

    def _invoke_video_probe(
        self,
        video_path: Path,
    ) -> VideoMetadata:
        """Invoke an injected probe object or function."""

        operation = (
            self._video_probe.probe
            if isinstance(self._video_probe, VideoProbe)
            else self._video_probe
        )
        return operation(video_path)


__all__ = [
    "AGGREGATION_PIPELINE_STAGE",
    "AnalyzeRunResult",
    "DETECTION_PIPELINE_STAGE",
    "EVENT_PIPELINE_STAGE",
    "InitializationResult",
    "InitializeRunResult",
    "InitializeRunService",
    "PIPELINE_STAGE",
    "SCENE_PIPELINE_STAGE",
    "TRACKING_PIPELINE_STAGE",
]
