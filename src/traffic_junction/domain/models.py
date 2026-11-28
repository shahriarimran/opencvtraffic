"""Canonical, dependency-neutral domain models."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from traffic_junction.domain.enums import (
    AnalysisStatus,
    AssignmentStatus,
    CalibrationStatus,
    CoordinateSystem,
    CrossingDirection,
    DiagnosticReason,
    EventAcceptance,
    EventType,
    GateSide,
    MotionState,
    MovementStatus,
    MovementType,
    TrackingState,
    TrackLifecycleReason,
    TravelDirection,
    VehicleClass,
    ZoneType,
)

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
FiniteFloat = Annotated[float, Field(allow_inf_nan=False)]


class DomainModel(BaseModel):
    """Base settings for canonical serialized models."""

    model_config = ConfigDict(extra="forbid")


class AnalysisRun(DomainModel):
    """Identity, provenance, and lifecycle state for one batch analysis run."""

    run_id: NonEmptyStr
    created_at_utc: datetime
    status: AnalysisStatus
    video_id: NonEmptyStr
    video_path: NonEmptyStr
    scene_config_id: NonEmptyStr
    cv_config_id: NonEmptyStr
    engineering_config_id: NonEmptyStr
    software_version: NonEmptyStr
    artifact_directory: NonEmptyStr


class VideoMetadata(DomainModel):
    """Metadata and file identity extracted without retaining a video handle."""

    video_id: NonEmptyStr
    source_path: NonEmptyStr
    checksum_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    width_px: int = Field(gt=0)
    height_px: int = Field(gt=0)
    fps: FiniteFloat = Field(gt=0)
    frame_count: int = Field(gt=0)
    duration_s: FiniteFloat = Field(gt=0)
    file_size_bytes: int = Field(ge=0)


class DetectionRunSummary(DomainModel):
    """Manifest facts for one Stage 2 detector execution."""

    detector_type: NonEmptyStr
    model_identifier: NonEmptyStr
    confidence_threshold: FiniteFloat = Field(ge=0, le=1)
    iou_threshold: FiniteFloat = Field(ge=0, le=1)
    device: NonEmptyStr
    processed_frame_count: int = Field(ge=0)
    detection_row_count: int = Field(ge=0)
    detection_schema_version: NonEmptyStr
    annotated_video_generated: bool
    class_counts: dict[VehicleClass, int]
    package_versions: dict[str, str]


class TrackingRunSummary(DomainModel):
    """Manifest facts for one Stage 3 tracker execution."""

    tracker_type: NonEmptyStr
    tracker_backend: NonEmptyStr
    tracker_version: NonEmptyStr
    track_high_threshold: FiniteFloat = Field(ge=0, le=1)
    track_low_threshold: FiniteFloat = Field(ge=0, le=1)
    match_threshold: FiniteFloat = Field(ge=0, le=1)
    track_buffer_frames: int = Field(ge=0)
    observation_row_count: int = Field(ge=0)
    lifecycle_event_row_count: int = Field(ge=0)
    unique_track_count: int = Field(ge=0)
    active_observation_count: int = Field(ge=0)
    lost_event_count: int = Field(ge=0)
    terminated_track_count: int = Field(ge=0)
    track_schema_version: NonEmptyStr
    lifecycle_schema_version: NonEmptyStr


class SceneRunSummary(DomainModel):
    """Manifest facts for Stage 4 scene and trajectory processing."""

    coordinate_system: CoordinateSystem
    reference_width_px: int = Field(gt=0)
    reference_height_px: int = Field(gt=0)
    assignment_row_count: int = Field(ge=0)
    trajectory_row_count: int = Field(ge=0)
    gate_state_row_count: int = Field(ge=0)
    assigned_observation_count: int = Field(ge=0)
    partial_observation_count: int = Field(ge=0)
    ambiguous_observation_count: int = Field(ge=0)
    excluded_observation_count: int = Field(ge=0)
    unassigned_observation_count: int = Field(ge=0)
    direction_valid_count: int = Field(ge=0)
    assignment_schema_version: NonEmptyStr
    trajectory_schema_version: NonEmptyStr
    gate_state_schema_version: NonEmptyStr
    scene_preview_generated: bool
    scene_overlay_generated: bool
    warnings: list[str]


class EventRunSummary(DomainModel):
    """Manifest and standalone summary facts for Stage 5."""

    crossing_event_row_count: int = Field(ge=0)
    zone_event_row_count: int = Field(ge=0)
    movement_event_row_count: int = Field(ge=0)
    diagnostic_row_count: int = Field(ge=0)
    accepted_crossing_count: int = Field(ge=0)
    complete_movement_count: int = Field(ge=0)
    incomplete_movement_count: int = Field(ge=0)
    crossing_counts_by_gate: dict[str, int] = Field(default_factory=dict)
    crossing_counts_by_direction: dict[CrossingDirection, int] = Field(
        default_factory=dict
    )
    zone_counts_by_type: dict[EventType, int] = Field(default_factory=dict)
    movement_counts_by_type: dict[MovementType, int] = Field(default_factory=dict)
    movement_counts_by_status: dict[MovementStatus, int] = Field(default_factory=dict)
    diagnostic_counts_by_reason: dict[DiagnosticReason, int] = Field(
        default_factory=dict
    )
    crossing_schema_version: NonEmptyStr
    zone_schema_version: NonEmptyStr
    movement_schema_version: NonEmptyStr
    diagnostic_schema_version: NonEmptyStr
    event_overlay_generated: bool = False
    warnings: list[str] = Field(default_factory=list)


class AggregationRunSummary(DomainModel):
    """Manifest facts for deterministic Stage 6 demand aggregation."""

    aggregation_schema_version: NonEmptyStr
    configured_interval_durations_s: list[int]
    accepted_crossing_event_input_rows: int = Field(ge=0)
    accepted_complete_movement_event_input_rows: int = Field(ge=0)
    excluded_incomplete_movement_rows: int = Field(ge=0)
    interval_count_rows: int = Field(ge=0)
    movement_demand_rows: int = Field(ge=0)
    headway_observation_rows: int = Field(ge=0)
    valid_headway_rows: int = Field(ge=0)
    travel_time_observation_rows: int = Field(ge=0)
    valid_travel_time_rows: int = Field(ge=0)
    pcu_demand_rows: int = Field(ge=0)
    statistics_rows: int = Field(ge=0)
    diagnostics_rows: int = Field(ge=0)
    total_accepted_crossing_events: int = Field(ge=0)
    total_complete_movements: int = Field(ge=0)
    counts_by_vehicle_class: dict[VehicleClass, int] = Field(default_factory=dict)
    total_pcu_demand: FiniteFloat = Field(ge=0)
    peak_interval_by_duration: dict[
        str, dict[str, str | int | float | bool | None]
    ] = Field(default_factory=dict)
    phf: FiniteFloat | None = Field(default=None, ge=0, le=1)
    phf_unavailable_reason: NonEmptyStr | None = None
    partial_interval_count: int = Field(ge=0)
    missing_pcu_factor_count: int = Field(ge=0)
    source_run_id: NonEmptyStr
    aggregation_configuration_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    warnings: list[str] = Field(default_factory=list)


class RunManifest(DomainModel):
    """Complete provenance record for an initialized or analyzed run."""

    analysis_run: AnalysisRun
    input_files: dict[str, str]
    configuration_files: dict[str, str]
    generated_artifacts: list[str]
    warnings: list[str]
    pipeline_stage_reached: NonEmptyStr
    created_at_utc: datetime
    detection: DetectionRunSummary | None = None
    tracking: TrackingRunSummary | None = None
    scene_processing: SceneRunSummary | None = None
    event_processing: EventRunSummary | None = None
    aggregation: AggregationRunSummary | None = None
    engineering: dict[str, object] | None = None
    artifact_checksums: dict[str, str] = Field(default_factory=dict)


class SourceRunReference(DomainModel):
    """Checksummed references to immutable Stage 3 source artifacts."""

    source_run_id: NonEmptyStr
    source_run_directory: NonEmptyStr
    manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    video_metadata_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    track_observations_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    track_lifecycle_sha256: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{64}$",
    )
    source_video_path: NonEmptyStr
    source_video_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class CalibrationSummary(DomainModel):
    """Descriptive scene-fit diagnostics from reused canonical tracks."""

    source_run_id: NonEmptyStr
    derived_run_id: NonEmptyStr
    scene_id: NonEmptyStr
    calibration_status: CalibrationStatus | None
    active_observations_processed: int = Field(ge=0)
    approach_assigned_observations: int = Field(ge=0)
    lane_assigned_observations: int = Field(ge=0)
    zone_assigned_observations: int = Field(ge=0)
    fully_unassigned_observations: int = Field(ge=0)
    ambiguous_observations: int = Field(ge=0)
    excluded_observations: int = Field(ge=0)
    gate_state_rows: int = Field(ge=0)
    toward_junction_rows: int = Field(ge=0)
    away_from_junction_rows: int = Field(ge=0)
    cross_traffic_rows: int = Field(ge=0)
    stationary_rows: int = Field(ge=0)
    unknown_direction_rows: int = Field(ge=0)
    approach_assignment_rate: FiniteFloat = Field(ge=0, le=1)
    lane_assignment_rate: FiniteFloat = Field(ge=0, le=1)
    unassigned_rate: FiniteFloat = Field(ge=0, le=1)
    observed_entry_zone_ids: list[NonEmptyStr] = Field(default_factory=list)
    observed_exit_zone_ids: list[NonEmptyStr] = Field(default_factory=list)
    warnings: list[NonEmptyStr] = Field(default_factory=list)


class CalibrationManifest(DomainModel):
    """Provenance record written last for a derived calibration run."""

    derived_run_id: NonEmptyStr
    parent_run_id: NonEmptyStr
    created_at_utc: datetime
    scene_id: NonEmptyStr
    scene_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    calibration_status: CalibrationStatus | None
    perception_artifacts_reused: bool
    source_run_reference: NonEmptyStr
    generated_artifacts: list[NonEmptyStr]
    schema_versions: dict[NonEmptyStr, NonEmptyStr]
    warnings: list[NonEmptyStr] = Field(default_factory=list)


class EventSourceRunReference(DomainModel):
    """Checksummed references consumed by immutable Stage 5 reprocessing."""

    source_run_id: NonEmptyStr
    source_run_directory: NonEmptyStr
    source_manifest_name: NonEmptyStr
    source_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    scene_assignments_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    trajectory_points_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    gate_states_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    track_observations_path: NonEmptyStr
    track_observations_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    track_lifecycle_path: NonEmptyStr | None = None
    track_lifecycle_sha256: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    scene_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class EventManifest(DomainModel):
    """Provenance record written last for a derived Stage 5 event run."""

    derived_run_id: NonEmptyStr
    parent_run_id: NonEmptyStr
    created_at_utc: datetime
    scene_id: NonEmptyStr
    scene_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    perception_artifacts_reused: bool
    scene_artifacts_reused: bool
    source_run_reference: NonEmptyStr
    event_summary: NonEmptyStr
    generated_artifacts: list[NonEmptyStr]
    schema_versions: dict[NonEmptyStr, NonEmptyStr]
    warnings: list[NonEmptyStr] = Field(default_factory=list)
    artifact_checksums: dict[NonEmptyStr, str] = Field(default_factory=dict)


class AggregationSourceRunReference(DomainModel):
    """Checksummed immutable Stage 5 inputs for an aggregation replay."""

    source_run_id: NonEmptyStr
    source_run_directory: NonEmptyStr
    source_manifest_name: NonEmptyStr
    source_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    crossing_events_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    movement_events_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    zone_events_sha256: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    observation_window_start_s: FiniteFloat = Field(ge=0)
    observation_window_end_s: FiniteFloat = Field(gt=0)


class AggregationManifest(DomainModel):
    """Completion marker for one immutable derived Stage 6 run."""

    derived_run_id: NonEmptyStr
    parent_run_id: NonEmptyStr
    created_at_utc: datetime
    perception_artifacts_reused: bool
    scene_artifacts_reused: bool
    event_artifacts_reused: bool
    source_run_reference: NonEmptyStr
    aggregation_summary: NonEmptyStr
    resolved_aggregation: NonEmptyStr
    aggregation_configuration_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    generated_artifacts: list[NonEmptyStr]
    artifact_checksums: dict[NonEmptyStr, str]
    schema_versions: dict[NonEmptyStr, NonEmptyStr]
    warnings: list[NonEmptyStr] = Field(default_factory=list)


class FrameContext(DomainModel):
    """Frame identity and geometry passed separately from an image array."""

    run_id: NonEmptyStr
    frame_index: int = Field(ge=0)
    timestamp_s: FiniteFloat = Field(ge=0)
    width_px: int = Field(gt=0)
    height_px: int = Field(gt=0)


class BoundingBox(DomainModel):
    """Finite axis-aligned pixel box using top-left/bottom-right coordinates."""

    x1: FiniteFloat
    y1: FiniteFloat
    x2: FiniteFloat
    y2: FiniteFloat

    @model_validator(mode="after")
    def validate_extent(self) -> BoundingBox:
        """Require positive width and height."""
        if self.x2 <= self.x1 or self.y2 <= self.y1:
            raise ValueError("BoundingBox x2/y2 must exceed x1/y1.")
        return self


class Detection(DomainModel):
    """Detector-neutral observation for a single video frame."""

    run_id: NonEmptyStr
    frame_index: int = Field(ge=0)
    timestamp_s: FiniteFloat = Field(ge=0)
    detection_id: NonEmptyStr
    source_class_id: int = Field(ge=0)
    source_class_name: NonEmptyStr
    vehicle_class: VehicleClass
    confidence: FiniteFloat = Field(ge=0, le=1)
    bbox: BoundingBox


class TrackObservation(DomainModel):
    """One detection-associated, tracker-neutral state on one frame."""

    run_id: NonEmptyStr
    frame_index: int = Field(ge=0)
    timestamp_s: FiniteFloat = Field(ge=0)
    track_id: NonEmptyStr
    vehicle_class: VehicleClass
    confidence: FiniteFloat = Field(ge=0, le=1)
    bbox: BoundingBox
    representative_x: FiniteFloat
    representative_y: FiniteFloat
    tracking_state: TrackingState
    source_detection_id: NonEmptyStr

    @model_validator(mode="after")
    def validate_active_observation(self) -> TrackObservation:
        """Keep lost and terminated transitions out of trajectory rows."""

        if self.tracking_state is not TrackingState.ACTIVE:
            raise ValueError("TrackObservation rows must represent active associations.")
        return self


class TrackLifecycleEvent(DomainModel):
    """A semantically separate state transition without fabricated geometry."""

    run_id: NonEmptyStr
    track_id: NonEmptyStr
    event_frame_index: int = Field(ge=0)
    event_timestamp_s: FiniteFloat = Field(ge=0)
    previous_state: TrackingState | None
    new_state: TrackingState
    reason: TrackLifecycleReason


class SceneAssignment(DomainModel):
    """Deterministic geometric context for one active track observation."""

    run_id: NonEmptyStr
    frame_index: int = Field(ge=0)
    timestamp_s: FiniteFloat = Field(ge=0)
    track_id: NonEmptyStr
    representative_x: FiniteFloat
    representative_y: FiniteFloat
    coordinate_system: CoordinateSystem
    assignment_status: AssignmentStatus
    approach_id: NonEmptyStr | None = None
    lane_id: NonEmptyStr | None = None
    zone_ids: list[NonEmptyStr] = Field(default_factory=list)
    ambiguity_reason: NonEmptyStr | None = None


class TrajectoryPoint(DomainModel):
    """One bounded-history pixel-trajectory estimate for an active track."""

    run_id: NonEmptyStr
    frame_index: int = Field(ge=0)
    timestamp_s: FiniteFloat = Field(ge=0)
    track_id: NonEmptyStr
    representative_x: FiniteFloat
    representative_y: FiniteFloat
    approach_id: NonEmptyStr | None = None
    lane_id: NonEmptyStr | None = None
    sample_count: int = Field(ge=1)
    elapsed_s: FiniteFloat = Field(ge=0)
    displacement_px: FiniteFloat = Field(ge=0)
    velocity_x_px_per_s: FiniteFloat | None = None
    velocity_y_px_per_s: FiniteFloat | None = None
    heading_degrees: FiniteFloat | None = Field(default=None, ge=0, lt=360)
    motion_state: MotionState
    travel_direction: TravelDirection
    direction_valid: bool
    direction_reason: NonEmptyStr


class GateState(DomainModel):
    """Geometric state relative to one relevant directed gate."""

    run_id: NonEmptyStr
    frame_index: int = Field(ge=0)
    timestamp_s: FiniteFloat = Field(ge=0)
    track_id: NonEmptyStr
    gate_id: NonEmptyStr
    signed_distance_px: FiniteFloat
    projection_fraction: FiniteFloat
    within_segment_extent: bool
    within_proximity_buffer: bool
    side: GateSide
    relevance_scope: NonEmptyStr


class CrossingEvent(DomainModel):
    """Accepted finite-segment crossing inferred from stable gate sides."""

    run_id: NonEmptyStr
    event_id: NonEmptyStr
    event_key: NonEmptyStr
    event_type: EventType = EventType.CROSSING
    acceptance: EventAcceptance = EventAcceptance.ACCEPTED
    track_id: NonEmptyStr
    vehicle_class: VehicleClass
    gate_id: NonEmptyStr
    crossing_direction: CrossingDirection
    travel_direction: TravelDirection
    event_frame_index: int = Field(ge=0)
    event_timestamp_s: FiniteFloat = Field(ge=0)
    crossing_x: FiniteFloat
    crossing_y: FiniteFloat
    coordinate_system: CoordinateSystem
    previous_frame_index: int = Field(ge=0)
    current_frame_index: int = Field(ge=0)
    previous_signed_distance_px: FiniteFloat
    current_signed_distance_px: FiniteFloat
    gate_projection_fraction: FiniteFloat
    confidence: FiniteFloat = Field(ge=0, le=1)
    origin_approach_id: NonEmptyStr | None = None
    lane_id: NonEmptyStr | None = None


class ZoneEvent(DomainModel):
    """Stable primary-zone entry or exit."""

    run_id: NonEmptyStr
    event_id: NonEmptyStr
    event_key: NonEmptyStr
    event_type: EventType
    track_id: NonEmptyStr
    vehicle_class: VehicleClass
    zone_id: NonEmptyStr
    zone_type: ZoneType
    approach_id: NonEmptyStr | None = None
    previous_zone_id: NonEmptyStr | None = None
    next_zone_id: NonEmptyStr | None = None
    event_frame_index: int = Field(ge=0)
    event_timestamp_s: FiniteFloat = Field(ge=0)
    confirmation_frame_index: int = Field(ge=0)
    confirmation_timestamp_s: FiniteFloat = Field(ge=0)
    representative_x: FiniteFloat
    representative_y: FiniteFloat
    coordinate_system: CoordinateSystem
    confidence: FiniteFloat = Field(ge=0, le=1)

    @model_validator(mode="after")
    def validate_zone_event_type(self) -> ZoneEvent:
        if self.event_type not in {EventType.ZONE_ENTRY, EventType.ZONE_EXIT}:
            raise ValueError("ZoneEvent event_type must be zone_entry or zone_exit.")
        return self


class MovementEvent(DomainModel):
    """Configured or explicitly incomplete entry-to-exit movement."""

    run_id: NonEmptyStr
    event_id: NonEmptyStr
    event_key: NonEmptyStr
    event_type: EventType = EventType.MOVEMENT
    track_id: NonEmptyStr
    vehicle_class: VehicleClass
    movement_definition_id: NonEmptyStr | None = None
    movement_type: MovementType
    movement_status: MovementStatus
    origin_zone_id: NonEmptyStr | None = None
    destination_zone_id: NonEmptyStr | None = None
    origin_approach_id: NonEmptyStr | None = None
    destination_approach_id: NonEmptyStr | None = None
    origin_zone_event_id: NonEmptyStr | None = None
    destination_zone_event_id: NonEmptyStr | None = None
    junction_zone_event_id: NonEmptyStr | None = None
    event_frame_index: int = Field(ge=0)
    event_timestamp_s: FiniteFloat = Field(ge=0)
    started_frame_index: int | None = Field(default=None, ge=0)
    started_timestamp_s: FiniteFloat | None = Field(default=None, ge=0)
    travel_time_s: FiniteFloat | None = Field(default=None, ge=0)
    confidence: FiniteFloat = Field(ge=0, le=1)
    uncertainty_reason: NonEmptyStr | None = None


class EventDiagnostic(DomainModel):
    """Actionable Stage 5 rejection or incomplete-state diagnostic."""

    run_id: NonEmptyStr
    diagnostic_id: NonEmptyStr
    event_type: EventType = EventType.DIAGNOSTIC
    track_id: NonEmptyStr
    event_frame_index: int = Field(ge=0)
    event_timestamp_s: FiniteFloat = Field(ge=0)
    reason: DiagnosticReason
    severity: NonEmptyStr
    gate_id: NonEmptyStr | None = None
    zone_id: NonEmptyStr | None = None
    movement_definition_id: NonEmptyStr | None = None
    candidate_event_key: NonEmptyStr | None = None
    details: dict[str, str | int | float | bool | None] = Field(
        default_factory=dict
    )


class IntervalCount(DomainModel):
    """A future time-binned vehicle count for one movement and class."""

    interval_start_utc: datetime
    interval_end_utc: datetime
    movement_id: NonEmptyStr
    vehicle_class: NonEmptyStr
    count: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_interval(self) -> IntervalCount:
        """Require a forward-moving interval."""
        if self.interval_end_utc <= self.interval_start_utc:
            raise ValueError("interval_end_utc must be later than interval_start_utc.")
        return self


class CapacityResult(DomainModel):
    """A future methodology-neutral junction capacity result."""

    methodology_name: NonEmptyStr
    movement_id: NonEmptyStr
    demand_veh_per_h: FiniteFloat = Field(ge=0)
    capacity_veh_per_h: FiniteFloat = Field(gt=0)
    degree_of_saturation: FiniteFloat = Field(ge=0)


class ValidationResult(DomainModel):
    """A future comparison between automated and manual counts."""

    sample_id: NonEmptyStr
    automated_count: int = Field(ge=0)
    manual_count: int = Field(ge=0)
    absolute_error: int = Field(ge=0)
    percent_error: FiniteFloat | None = Field(default=None, ge=0)
