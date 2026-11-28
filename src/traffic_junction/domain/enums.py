"""Enumerations shared across traffic-junction modules."""

from enum import StrEnum


class AnalysisStatus(StrEnum):
    """Lifecycle status of an analysis run."""

    INITIALIZED = "initialized"
    FAILED = "failed"
    COMPLETED = "completed"


class CoordinateSystem(StrEnum):
    """Coordinate system used by scene geometry."""

    PIXEL = "pixel"
    NORMALIZED_IMAGE = "normalized_image"
    WORLD = "world"


class VehicleClass(StrEnum):
    """Canonical vehicle taxonomy emitted by Stage 2 detection."""

    CAR = "car"
    MOTORCYCLE = "motorcycle"
    BUS = "bus"
    TRUCK = "truck"
    OTHER_VEHICLE = "other_vehicle"


class TrackingState(StrEnum):
    """Project-owned lifecycle state for one canonical track."""

    ACTIVE = "active"
    LOST = "lost"
    TERMINATED = "terminated"


class TrackLifecycleReason(StrEnum):
    """Reason for a canonical track lifecycle transition."""

    CREATED = "created"
    MISSING_DETECTION = "missing_detection"
    RECOVERED = "recovered"
    BUFFER_EXPIRED = "buffer_expired"
    END_OF_VIDEO = "end_of_video"


class ZoneType(StrEnum):
    """Semantic role of a configured scene polygon."""

    ENTRY = "entry"
    JUNCTION = "junction"
    EXIT = "exit"
    EXCLUSION = "exclusion"
    OTHER = "other"
    GENERAL = "general"


class CalibrationStatus(StrEnum):
    """Declared manual-calibration maturity of a scene file."""

    PLACEHOLDER = "placeholder"
    DRAFT = "draft"
    CALIBRATED = "calibrated"
    VALIDATED = "validated"


class AssignmentStatus(StrEnum):
    """Quality of a deterministic point-to-scene assignment."""

    ASSIGNED = "assigned"
    PARTIAL = "partial"
    AMBIGUOUS = "ambiguous"
    EXCLUDED = "excluded"
    UNASSIGNED = "unassigned"


class MotionState(StrEnum):
    """Pixel-trajectory motion classification."""

    MOVING = "moving"
    STATIONARY = "stationary"
    UNKNOWN = "unknown"


class TravelDirection(StrEnum):
    """Direction relative to a configured approach vector."""

    TOWARD_JUNCTION = "toward_junction"
    AWAY_FROM_JUNCTION = "away_from_junction"
    CROSSWISE = "crosswise"
    STATIONARY = "stationary"
    UNKNOWN = "unknown"


class GateSide(StrEnum):
    """Side of a directed gate line occupied by a representative point."""

    NEGATIVE = "negative"
    ON_LINE = "on_line"
    POSITIVE = "positive"


class EventType(StrEnum):
    """Canonical Stage 5 event and diagnostic categories."""

    CROSSING = "crossing"
    ZONE_ENTRY = "zone_entry"
    ZONE_EXIT = "zone_exit"
    MOVEMENT = "movement"
    DIAGNOSTIC = "diagnostic"


class CrossingDirection(StrEnum):
    """Direction of a signed gate-side transition."""

    NEGATIVE_TO_POSITIVE = "negative_to_positive"
    POSITIVE_TO_NEGATIVE = "positive_to_negative"


class EventAcceptance(StrEnum):
    """Whether an event candidate was accepted."""

    ACCEPTED = "accepted"
    REJECTED = "rejected"


class MovementType(StrEnum):
    """Configured semantic movement type."""

    LEFT = "left"
    THROUGH = "through"
    RIGHT = "right"
    U_TURN = "u_turn"
    UNKNOWN = "unknown"


class MovementStatus(StrEnum):
    """Completion status of a movement attempt."""

    COMPLETE = "complete"
    UNCONFIGURED = "unconfigured"
    PROHIBITED = "prohibited"
    INCOMPLETE_ORIGIN = "incomplete_origin"
    INCOMPLETE_DESTINATION = "incomplete_destination"
    MISSING_JUNCTION_TRANSITION = "missing_junction_transition"
    DURATION_EXCEEDED = "duration_exceeded"


class DiagnosticReason(StrEnum):
    """Stable machine-readable Stage 5 rejection and uncertainty reasons."""

    INSUFFICIENT_HYSTERESIS = "insufficient_hysteresis"
    INSUFFICIENT_DISPLACEMENT = "insufficient_displacement"
    TRANSITION_GAP_EXCEEDED = "transition_gap_exceeded"
    NO_SEGMENT_INTERSECTION = "no_segment_intersection"
    OUTSIDE_SEGMENT_EXTENT = "outside_segment_extent"
    PROXIMITY_NOT_OBSERVED = "proximity_not_observed"
    DIRECTION_NOT_ALLOWED = "direction_not_allowed"
    UNKNOWN_TRAVEL_DIRECTION = "unknown_travel_direction"
    DUPLICATE_CROSSING = "duplicate_crossing"
    LINE_TOUCH_ONLY = "line_touch_only"
    UNSTABLE_NEW_SIDE = "unstable_new_side"
    INVALID_INTERPOLATION = "invalid_interpolation"
    LONG_UNASSIGNED_GAP = "long_unassigned_gap"
    EXCLUSION_ZONE_INTERRUPTION = "exclusion_zone_interruption"
    UNCONFIGURED_MOVEMENT = "unconfigured_movement"
    PROHIBITED_MOVEMENT = "prohibited_movement"
    MISSING_ORIGIN = "missing_origin"
    MISSING_DESTINATION = "missing_destination"
    MISSING_JUNCTION = "missing_junction"
    MOVEMENT_DURATION_EXCEEDED = "movement_duration_exceeded"
    TRACK_TERMINATED_INCOMPLETE = "track_terminated_incomplete"
    VEHICLE_CLASS_CHANGED = "vehicle_class_changed"
    INCONSISTENT_STAGE4_INPUT = "inconsistent_stage4_input"
