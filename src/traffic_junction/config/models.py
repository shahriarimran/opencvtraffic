"""Validated models for scene, computer-vision, and engineering YAML files."""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Annotated, Any

from pydantic import (
    AliasChoices,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    field_validator,
    model_validator,
)

from traffic_junction.domain.enums import (
    CalibrationStatus,
    CoordinateSystem,
    MovementType,
    TravelDirection,
    VehicleClass,
    ZoneType,
)


def _validate_finite_number(value: object) -> float:
    """Accept YAML integers/floats while rejecting strings, booleans, and infinities."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Input must be a numeric value.")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Input must be a finite numeric value.")
    return number


def _validate_coordinate(value: object) -> tuple[float, float]:
    """Validate and normalize one YAML coordinate pair."""
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError("A coordinate must contain exactly two numeric values.")
    return (
        _validate_finite_number(value[0]),
        _validate_finite_number(value[1]),
    )


NonEmptyStr = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, strict=True),
]
FiniteFloat = Annotated[float, BeforeValidator(_validate_finite_number)]
Coordinate = Annotated[tuple[float, float], BeforeValidator(_validate_coordinate)]
Polygon = Annotated[list[Coordinate], Field(min_length=3)]


class ConfigurationModel(BaseModel):
    """Base settings shared by all configuration models."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class ZoneConfiguration(ConfigurationModel):
    """Named polygonal region in a traffic scene."""

    id: NonEmptyStr
    polygon: Polygon
    zone_type: ZoneType = ZoneType.GENERAL
    approach_id: NonEmptyStr | None = None
    priority: StrictInt = 0

    @field_validator("polygon")
    @classmethod
    def validate_polygon(cls, value: list[Coordinate]) -> list[Coordinate]:
        return _validate_polygon_shape(value)


class ApproachConfiguration(ConfigurationModel):
    """Logical entry approach and its possible exit zones."""

    id: NonEmptyStr
    entry_zone: NonEmptyStr | None = None
    exit_zones: list[NonEmptyStr] = Field(default_factory=list)
    polygon: Polygon | None = None
    priority: StrictInt = 0
    toward_junction_vector: Coordinate | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "toward_junction_vector",
            "direction_vector",
        ),
    )

    @field_validator("polygon")
    @classmethod
    def validate_polygon(cls, value: list[Coordinate] | None) -> list[Coordinate] | None:
        return _validate_polygon_shape(value) if value is not None else None

    @model_validator(mode="after")
    def validate_direction_vector(self) -> ApproachConfiguration:
        if self.toward_junction_vector == (0.0, 0.0):
            raise ValueError(
                f"Approach {self.id} has a zero toward_junction_vector."
            )
        return self

    @property
    def direction_vector(self) -> Coordinate | None:
        """Compatibility alias retained for Stage 4 callers."""

        return self.toward_junction_vector


class LaneConfiguration(ConfigurationModel):
    """Polygonal lane assigned to an approach."""

    id: NonEmptyStr
    approach_id: NonEmptyStr
    polygon: Polygon
    priority: StrictInt = 0

    @field_validator("polygon")
    @classmethod
    def validate_polygon(cls, value: list[Coordinate]) -> list[Coordinate]:
        return _validate_polygon_shape(value)


class GateConfiguration(ConfigurationModel):
    """Directed line used by future crossing-event extraction."""

    id: NonEmptyStr
    approach_id: NonEmptyStr | None = None
    lane_ids: list[NonEmptyStr] = Field(default_factory=list)
    p1: Coordinate = Field(validation_alias=AliasChoices("p1", "start"))
    p2: Coordinate = Field(validation_alias=AliasChoices("p2", "end"))
    allowed_direction: NonEmptyStr | None = None
    proximity_buffer_px: FiniteFloat = Field(default=8.0, ge=0)
    event_policy: GateEventPolicyConfiguration = Field(
        default_factory=lambda: GateEventPolicyConfiguration()
    )

    @model_validator(mode="after")
    def validate_endpoints(self) -> GateConfiguration:
        """Reject a degenerate line."""
        if self.p1 == self.p2:
            raise ValueError(f"Gate {self.id} has identical start and end coordinates.")
        return self

    @property
    def start(self) -> Coordinate:
        """Compatibility alias for pre-Stage-4 callers."""

        return self.p1

    @property
    def end(self) -> Coordinate:
        """Compatibility alias for pre-Stage-4 callers."""

        return self.p2


class GateEventPolicyConfiguration(ConfigurationModel):
    """Per-gate Stage 5 crossing policy."""

    enabled: StrictBool = True
    allowed_travel_directions: list[TravelDirection] | None = None

    @field_validator("allowed_travel_directions")
    @classmethod
    def validate_directions(
        cls, value: list[TravelDirection] | None
    ) -> list[TravelDirection] | None:
        if value is not None and len(set(value)) != len(value):
            raise ValueError("allowed_travel_directions must not contain duplicates.")
        return value


class CrossingEventConfiguration(ConfigurationModel):
    """Deterministic gate-crossing acceptance thresholds."""

    side_hysteresis_px: FiniteFloat = Field(default=3.0, ge=0)
    minimum_displacement_px: FiniteFloat = Field(default=5.0, ge=0)
    maximum_transition_gap_frames: StrictInt = Field(default=10, ge=1)
    stable_side_observations: StrictInt = Field(default=2, ge=1)
    require_segment_intersection: StrictBool = True
    require_within_segment_extent: StrictBool = True
    segment_projection_tolerance: FiniteFloat = Field(default=0.02, ge=0)
    require_proximity_observation: StrictBool = True


class ZoneEventConfiguration(ConfigurationModel):
    """Stable primary-zone transition policy."""

    stable_zone_observations: StrictInt = Field(default=2, ge=1)
    unassigned_gap_tolerance_frames: StrictInt = Field(default=3, ge=0)
    emit_initial_zone_entry: StrictBool = True


class MovementEventConfiguration(ConfigurationModel):
    """Track-level movement-sequence policy."""

    require_origin_entry_zone: StrictBool = True
    require_destination_exit_zone: StrictBool = True
    require_junction_zone: StrictBool = True
    maximum_movement_duration_s: FiniteFloat = Field(default=300.0, gt=0)
    allow_multiple_complete_movements_per_track: StrictBool = False


class EventsConfiguration(ConfigurationModel):
    """Versioned Stage 5 event extraction configuration."""

    schema_version: StrictInt = Field(default=1, ge=1, le=1)
    crossing: CrossingEventConfiguration = Field(
        default_factory=CrossingEventConfiguration
    )
    zones: ZoneEventConfiguration = Field(default_factory=ZoneEventConfiguration)
    movements: MovementEventConfiguration = Field(
        default_factory=MovementEventConfiguration
    )


class MovementDefinitionConfiguration(ConfigurationModel):
    """Declarative origin-zone to destination-zone movement mapping."""

    id: NonEmptyStr
    origin_entry_zone_id: NonEmptyStr
    destination_exit_zone_id: NonEmptyStr
    movement_type: MovementType
    permitted: StrictBool = True


class ReferenceFrameConfiguration(ConfigurationModel):
    """Pixel dimensions against which scene geometry was authored."""

    width_px: StrictInt = Field(gt=0)
    height_px: StrictInt = Field(gt=0)


class SceneGeometryConfiguration(ConfigurationModel):
    """Numerical tolerances for Stage 4 geometric interpretation."""

    boundary_tolerance_px: FiniteFloat = Field(default=1.0, ge=0)


class TrajectoryConfiguration(ConfigurationModel):
    """Bounded per-track history and direction-estimation policy."""

    history_length: StrictInt = Field(default=30, ge=2)
    direction_window: StrictInt = Field(default=8, ge=2)
    maximum_gap_frames: StrictInt = Field(
        default=30,
        ge=1,
        validation_alias=AliasChoices("maximum_gap_frames", "max_gap_frames"),
    )
    minimum_displacement_px: FiniteFloat = Field(default=3.0, ge=0)
    direction_cosine_threshold: FiniteFloat = Field(default=0.5, ge=0, le=1)

    @model_validator(mode="after")
    def validate_window(self) -> TrajectoryConfiguration:
        if self.direction_window > self.history_length:
            raise ValueError("direction_window must not exceed history_length.")
        return self

    @property
    def max_gap_frames(self) -> int:
        """Compatibility alias retained for Stage 4 callers."""

        return self.maximum_gap_frames


class CalibrationConfiguration(ConfigurationModel):
    """Explicit provenance and maturity for manual scene calibration."""

    status: CalibrationStatus
    source_video_name: NonEmptyStr | None = None
    source_video_sha256: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{64}$",
    )
    source_frame_index: StrictInt | None = Field(default=None, ge=0)
    reference_image: NonEmptyStr | None = None
    calibrated_by: NonEmptyStr | None = None
    calibrated_at_utc: datetime | None = None
    notes: list[NonEmptyStr] = Field(default_factory=list)
    validation_summary_reference: NonEmptyStr | None = None

    @model_validator(mode="after")
    def validate_status_requirements(self) -> CalibrationConfiguration:
        if (
            self.status
            in {CalibrationStatus.CALIBRATED, CalibrationStatus.VALIDATED}
            and self.source_frame_index is None
        ):
            raise ValueError(
                f"Calibration status {self.status.value!r} requires "
                "source_frame_index."
            )
        if (
            self.status is CalibrationStatus.VALIDATED
            and not self.notes
            and self.validation_summary_reference is None
        ):
            raise ValueError(
                "Validated calibration requires non-empty notes or "
                "validation_summary_reference."
            )
        if (
            self.calibrated_at_utc is not None
            and (
                self.calibrated_at_utc.tzinfo is None
                or self.calibrated_at_utc.utcoffset() != timedelta(0)
            )
        ):
            raise ValueError("calibrated_at_utc must use a UTC offset.")
        return self


class SceneConfiguration(ConfigurationModel):
    """Fixed-camera scene geometry and logical road layout."""

    scene_id: NonEmptyStr
    coordinate_system: CoordinateSystem
    reference_frame: ReferenceFrameConfiguration | None = None
    calibration: CalibrationConfiguration | None = None
    approach_only_mode: StrictBool = False
    geometry: SceneGeometryConfiguration = Field(
        default_factory=SceneGeometryConfiguration
    )
    trajectory: TrajectoryConfiguration = Field(
        default_factory=TrajectoryConfiguration
    )
    events: EventsConfiguration = Field(default_factory=EventsConfiguration)
    approaches: list[ApproachConfiguration] = Field(default_factory=list)
    lanes: list[LaneConfiguration] = Field(default_factory=list)
    gates: list[GateConfiguration] = Field(default_factory=list)
    zones: list[ZoneConfiguration] | None = None
    movement_definitions: list[MovementDefinitionConfiguration] = Field(
        default_factory=list
    )

    @model_validator(mode="after")
    def validate_references_and_ids(self) -> SceneConfiguration:
        """Require unique IDs and defined approach references."""
        _require_unique_ids("approach", [item.id for item in self.approaches])
        _require_unique_ids("lane", [item.id for item in self.lanes])
        _require_unique_ids("gate", [item.id for item in self.gates])
        if self.zones is not None:
            _require_unique_ids("zone", [item.id for item in self.zones])
        _require_unique_ids(
            "movement definition",
            [item.id for item in self.movement_definitions],
        )

        approach_ids = {item.id for item in self.approaches}
        for lane in self.lanes:
            if lane.approach_id not in approach_ids:
                raise ValueError(
                    f"Lane {lane.id} references unknown approach {lane.approach_id}."
                )
        for gate in self.gates:
            if gate.approach_id is not None and gate.approach_id not in approach_ids:
                raise ValueError(
                    f"Gate {gate.id} references unknown approach {gate.approach_id}."
                )
        lane_ids = {item.id for item in self.lanes}
        for gate in self.gates:
            unknown_lane_ids = sorted(set(gate.lane_ids) - lane_ids)
            if unknown_lane_ids:
                raise ValueError(
                    f"Gate {gate.id} references unknown lane(s): "
                    f"{', '.join(unknown_lane_ids)}."
                )
        zone_ids = {item.id for item in self.zones or []}
        for approach in self.approaches:
            referenced_zone_ids = [
                zone_id
                for zone_id in [approach.entry_zone, *approach.exit_zones]
                if zone_id is not None
            ]
            unknown_zone_ids = sorted(set(referenced_zone_ids) - zone_ids)
            if unknown_zone_ids and self.zones is not None:
                raise ValueError(
                    f"Approach {approach.id} references unknown zone(s): "
                    f"{', '.join(unknown_zone_ids)}."
                )
        for zone in self.zones or []:
            if zone.approach_id is not None and zone.approach_id not in approach_ids:
                raise ValueError(
                    f"Zone {zone.id} references unknown approach {zone.approach_id}."
                )
        zone_by_id = {item.id: item for item in self.zones or []}
        movement_pairs: set[tuple[str, str]] = set()
        for movement in self.movement_definitions:
            origin = zone_by_id.get(movement.origin_entry_zone_id)
            destination = zone_by_id.get(movement.destination_exit_zone_id)
            if origin is None or origin.zone_type is not ZoneType.ENTRY:
                raise ValueError(
                    f"Movement {movement.id} origin must reference an entry zone."
                )
            if destination is None or destination.zone_type is not ZoneType.EXIT:
                raise ValueError(
                    f"Movement {movement.id} destination must reference an exit zone."
                )
            pair = (
                movement.origin_entry_zone_id,
                movement.destination_exit_zone_id,
            )
            if movement.permitted and pair in movement_pairs:
                raise ValueError(
                    "Active movement origin/destination pairs must be unique."
                )
            if movement.permitted:
                movement_pairs.add(pair)
        self._validate_coordinate_ranges()
        return self

    def _validate_coordinate_ranges(self) -> None:
        coordinates = list(_scene_coordinates(self))
        if self.coordinate_system is CoordinateSystem.NORMALIZED_IMAGE:
            if any(x < 0 or x > 1 or y < 0 or y > 1 for x, y in coordinates):
                raise ValueError(
                    "Normalized-image geometry coordinates must be within [0, 1]."
                )
        if self.coordinate_system is CoordinateSystem.PIXEL:
            if any(x < 0 or y < 0 for x, y in coordinates):
                raise ValueError("Pixel geometry coordinates must be non-negative.")
            if self.reference_frame is not None:
                width = self.reference_frame.width_px
                height = self.reference_frame.height_px
                if any(x > width or y > height for x, y in coordinates):
                    raise ValueError(
                        "Pixel geometry coordinates must lie within reference_frame."
                    )


class DetectorConfiguration(ConfigurationModel):
    """Supported Stage 2 detector selection and inference thresholds."""

    type: NonEmptyStr
    model: NonEmptyStr
    confidence_threshold: FiniteFloat = Field(ge=0, le=1)
    iou_threshold: FiniteFloat = Field(ge=0, le=1)
    device: NonEmptyStr

    @model_validator(mode="after")
    def validate_supported_type(self) -> DetectorConfiguration:
        """Reject detector types without an implemented adapter."""

        if self.type.lower() != "yolo":
            raise ValueError("Stage 2 supports only detector type 'yolo'.")
        return self


class TrackerConfiguration(ConfigurationModel):
    """Tracker selection and canonical ByteTrack association thresholds."""

    type: NonEmptyStr
    track_high_threshold: FiniteFloat = Field(ge=0, le=1)
    track_low_threshold: FiniteFloat = Field(ge=0, le=1)
    match_threshold: FiniteFloat = Field(ge=0, le=1)
    track_buffer_frames: StrictInt = Field(ge=0)

    @model_validator(mode="after")
    def validate_threshold_order(self) -> TrackerConfiguration:
        """Require an implemented adapter and non-empty association interval."""

        if self.type.lower() != "bytetrack":
            raise ValueError("Stage 3 supports only tracker type 'bytetrack'.")
        if self.track_low_threshold >= self.track_high_threshold:
            raise ValueError(
                "track_low_threshold must be lower than track_high_threshold."
            )
        return self


class ClassConfiguration(ConfigurationModel):
    """Mapping from detector labels to canonical project class names."""

    source_mapping: dict[str, str] = Field(min_length=1)

    @field_validator("source_mapping", mode="before")
    @classmethod
    def validate_mapping(cls, value: object) -> object:
        """Reject empty source or destination labels."""
        if not isinstance(value, dict):
            return value
        cleaned: dict[str, str] = {}
        for source, destination in value.items():
            if not isinstance(source, str) or not isinstance(destination, str):
                raise ValueError("Class source_mapping keys and values must be strings.")
            source_label = source.strip()
            destination_label = destination.strip()
            if not source_label or not destination_label:
                raise ValueError("Class source_mapping keys and values must be non-empty.")
            try:
                VehicleClass(destination_label)
            except ValueError as exc:
                allowed = ", ".join(item.value for item in VehicleClass)
                raise ValueError(
                    f"Invalid canonical vehicle class {destination_label!r} for "
                    f"source class {source_label!r}. Expected one of: {allowed}."
                ) from exc
            cleaned[source_label] = destination_label
        return cleaned


class ComputerVisionConfiguration(ConfigurationModel):
    """Validated configuration for implemented detection and tracking stages."""

    cv_config_id: NonEmptyStr
    detector: DetectorConfiguration
    tracker: TrackerConfiguration
    classes: ClassConfiguration


class MethodologyConfiguration(ConfigurationModel):
    """Named engineering methodology reserved for a future stage."""

    name: NonEmptyStr
    version: NonEmptyStr


class JunctionConfiguration(ConfigurationModel):
    """Junction-level signal assumptions stored for later assessment."""

    signalized: StrictBool
    lost_time_per_cycle_s: FiniteFloat = Field(ge=0)
    existing_cycle_s: FiniteFloat = Field(gt=0)


class EngineeringApproachConfiguration(ConfigurationModel):
    """Engineering geometry for one named approach."""

    lane_count: StrictInt = Field(gt=0)
    lane_width_m: FiniteFloat = Field(gt=0)
    grade_percent: FiniteFloat


class AssumptionsConfiguration(ConfigurationModel):
    """Explicit flags that qualify future engineering calculations."""

    pedestrian_phase_included: StrictBool
    parking_interference: StrictBool
    local_calibration_available: StrictBool


class EngineeringConfiguration(ConfigurationModel):
    """Validated inputs reserved for future capacity analysis."""

    engineering_config_id: NonEmptyStr
    methodology: MethodologyConfiguration
    junction: JunctionConfiguration
    approaches: dict[str, EngineeringApproachConfiguration] = Field(min_length=1)
    assumptions: AssumptionsConfiguration

    @field_validator("approaches", mode="before")
    @classmethod
    def validate_approach_ids(cls, value: object) -> object:
        """Reject blank approach identifiers."""
        if not isinstance(value, dict):
            return value
        cleaned: dict[str, object] = {}
        for approach_id, configuration in value.items():
            if not isinstance(approach_id, str):
                raise ValueError("Engineering approach IDs must be strings.")
            if not approach_id.strip():
                raise ValueError("Engineering approach IDs must be non-empty.")
            cleaned[approach_id.strip()] = configuration
        return cleaned


class ResolvedConfiguration(ConfigurationModel):
    """Exact validated combination persisted for a run."""

    scene: SceneConfiguration
    computer_vision: ComputerVisionConfiguration
    engineering: EngineeringConfiguration


def _require_unique_ids(kind: str, values: list[str]) -> None:
    duplicates = sorted({value for value in values if values.count(value) > 1})
    if duplicates:
        joined = ", ".join(duplicates)
        raise ValueError(f"Duplicate {kind} ID(s): {joined}.")


def _validate_polygon_shape(value: list[Coordinate]) -> list[Coordinate]:
    if len(set(value)) != len(value):
        raise ValueError("Polygon vertices must be unique and the ring must be open.")
    segments = list(zip(value, value[1:] + value[:1], strict=True))
    for first_index, first in enumerate(segments):
        for second_index, second in enumerate(segments):
            if second_index <= first_index + 1:
                continue
            if first_index == 0 and second_index == len(segments) - 1:
                continue
            if _segments_intersect(first, second):
                raise ValueError("Polygon must not self-intersect.")
    area_twice = sum(
        (x1 * y2) - (x2 * y1)
        for (x1, y1), (x2, y2) in zip(value, value[1:] + value[:1], strict=True)
    )
    if math.isclose(area_twice, 0.0, abs_tol=1e-12):
        raise ValueError("Polygon must have non-zero area.")
    return value


def _segments_intersect(
    first: tuple[Coordinate, Coordinate],
    second: tuple[Coordinate, Coordinate],
) -> bool:
    def orientation(a: Coordinate, b: Coordinate, c: Coordinate) -> float:
        return ((b[0] - a[0]) * (c[1] - a[1])) - (
            (b[1] - a[1]) * (c[0] - a[0])
        )

    a, b = first
    c, d = second
    values = (
        orientation(a, b, c),
        orientation(a, b, d),
        orientation(c, d, a),
        orientation(c, d, b),
    )
    if values[0] * values[1] < 0 and values[2] * values[3] < 0:
        return True

    def on_segment(a: Coordinate, b: Coordinate, c: Coordinate) -> bool:
        return (
            min(a[0], b[0]) <= c[0] <= max(a[0], b[0])
            and min(a[1], b[1]) <= c[1] <= max(a[1], b[1])
        )

    return (
        (math.isclose(values[0], 0.0, abs_tol=1e-12) and on_segment(a, b, c))
        or (math.isclose(values[1], 0.0, abs_tol=1e-12) and on_segment(a, b, d))
        or (math.isclose(values[2], 0.0, abs_tol=1e-12) and on_segment(c, d, a))
        or (math.isclose(values[3], 0.0, abs_tol=1e-12) and on_segment(c, d, b))
    )


def _scene_coordinates(scene: SceneConfiguration) -> list[Coordinate]:
    coordinates: list[Coordinate] = []
    for approach in scene.approaches:
        if approach.polygon is not None:
            coordinates.extend(approach.polygon)
    for lane in scene.lanes:
        coordinates.extend(lane.polygon)
    for zone in scene.zones or []:
        coordinates.extend(zone.polygon)
    for gate in scene.gates:
        coordinates.extend((gate.p1, gate.p2))
    return coordinates


def model_to_plain_data(model: ConfigurationModel) -> dict[str, Any]:
    """Return YAML-safe validated configuration data."""
    return model.model_dump(mode="json")
