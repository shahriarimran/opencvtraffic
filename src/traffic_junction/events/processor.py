"""Deterministic, bounded Stage 5 event state machines."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence
from dataclasses import dataclass, field

from traffic_junction.config.models import (
    GateConfiguration,
    MovementDefinitionConfiguration,
    SceneConfiguration,
)
from traffic_junction.domain.enums import (
    CrossingDirection,
    DiagnosticReason,
    EventType,
    GateSide,
    MovementStatus,
    MovementType,
    TrackingState,
    TravelDirection,
    VehicleClass,
    ZoneType,
)
from traffic_junction.domain.models import (
    CrossingEvent,
    EventDiagnostic,
    GateState,
    MovementEvent,
    SceneAssignment,
    TrackLifecycleEvent,
    TrackObservation,
    TrajectoryPoint,
    ZoneEvent,
)
from traffic_junction.events.geometry import (
    finite_segment_intersection,
    signed_distance_interpolation,
)
from traffic_junction.scene.geometry import SceneGeometry


def _stable_id(prefix: str, *parts: object) -> str:
    source = "|".join(str(part) for part in parts)
    return f"{prefix}_{hashlib.sha256(source.encode('utf-8')).hexdigest()[:24]}"


@dataclass(frozen=True, slots=True)
class _Snapshot:
    frame_index: int
    timestamp_s: float
    x: float
    y: float
    confidence: float
    vehicle_class: VehicleClass
    signed_distance: float = 0.0
    travel_direction: TravelDirection = TravelDirection.UNKNOWN
    approach_id: str | None = None
    lane_id: str | None = None
    proximity: bool = False


@dataclass(slots=True)
class _GateTrackState:
    stable_side: GateSide | None = None
    stable_snapshot: _Snapshot | None = None
    candidate_side: GateSide | None = None
    candidate_count: int = 0
    candidate_snapshot: _Snapshot | None = None
    proximity_since_stable: bool = False
    saw_on_line: bool = False


@dataclass(slots=True)
class _ZoneTrackState:
    stable_zone_id: str | None = None
    candidate_zone_id: str | None = None
    candidate_count: int = 0
    candidate_snapshot: _Snapshot | None = None
    unassigned_count: int = 0
    unassigned_snapshot: _Snapshot | None = None


@dataclass(slots=True)
class _MovementTrackState:
    vehicle_class: VehicleClass
    origin_event: ZoneEvent | None = None
    junction_event: ZoneEvent | None = None
    completed: bool = False
    confidence: float = 1.0


@dataclass(frozen=True, slots=True)
class EventFrameResult:
    """All Stage 5 rows emitted while processing one frame or termination."""

    crossing_events: list[CrossingEvent] = field(default_factory=list)
    zone_events: list[ZoneEvent] = field(default_factory=list)
    movement_events: list[MovementEvent] = field(default_factory=list)
    diagnostics: list[EventDiagnostic] = field(default_factory=list)


class EventProcessor:
    """Shared online/offline event processor with per-track bounded state."""

    def __init__(
        self,
        configuration: SceneConfiguration,
        *,
        width_px: int,
        height_px: int,
        run_id: str | None = None,
    ) -> None:
        self.configuration = configuration
        self.geometry = SceneGeometry(
            configuration, width_px=width_px, height_px=height_px
        )
        self.run_id = run_id
        self._width_px = width_px
        self._height_px = height_px
        self._gate_by_id = {gate.id: gate for gate in configuration.gates}
        self._compiled_gate_by_id = {gate.id: gate for gate in self.geometry.gates}
        self._zone_by_id = {zone.id: zone for zone in configuration.zones or []}
        self._movement_by_pair = {
            (item.origin_entry_zone_id, item.destination_exit_zone_id): item
            for item in configuration.movement_definitions
        }
        self._gate_states: dict[tuple[str, str], _GateTrackState] = {}
        self._zone_states: dict[str, _ZoneTrackState] = {}
        self._movement_states: dict[str, _MovementTrackState] = {}
        self._classes: dict[str, VehicleClass] = {}
        self._accepted_crossing_keys: set[str] = set()
        self._movement_keys: set[str] = set()
        self._diagnostic_sequence = 0
        self._last_frame = -1

    def process(
        self,
        observations: Sequence[TrackObservation],
        assignments: Sequence[SceneAssignment],
        trajectories: Sequence[TrajectoryPoint],
        gate_states: Sequence[GateState],
    ) -> EventFrameResult:
        """Consume one canonical Stage 4 frame in deterministic track order."""

        assignment_by_track = {item.track_id: item for item in assignments}
        trajectory_by_track = {item.track_id: item for item in trajectories}
        gates_by_track: dict[str, list[GateState]] = {}
        for state in gate_states:
            gates_by_track.setdefault(state.track_id, []).append(state)
        crossings: list[CrossingEvent] = []
        zone_events: list[ZoneEvent] = []
        movements: list[MovementEvent] = []
        diagnostics: list[EventDiagnostic] = []

        for observation in sorted(observations, key=lambda item: item.track_id):
            if observation.frame_index < self._last_frame:
                raise ValueError("Event input frames must be monotonically ordered.")
            run_id = self.run_id or observation.run_id
            assignment = assignment_by_track.get(observation.track_id)
            trajectory = trajectory_by_track.get(observation.track_id)
            if assignment is None or trajectory is None:
                diagnostics.append(
                    self._diagnostic(
                        run_id,
                        observation.track_id,
                        observation.frame_index,
                        observation.timestamp_s,
                        DiagnosticReason.INCONSISTENT_STAGE4_INPUT,
                        details={"missing": "assignment_or_trajectory"},
                    )
                )
                continue
            known_class = self._classes.setdefault(
                observation.track_id, observation.vehicle_class
            )
            if known_class is not observation.vehicle_class:
                diagnostics.append(
                    self._diagnostic(
                        run_id,
                        observation.track_id,
                        observation.frame_index,
                        observation.timestamp_s,
                        DiagnosticReason.VEHICLE_CLASS_CHANGED,
                        details={
                            "previous": known_class.value,
                            "current": observation.vehicle_class.value,
                        },
                    )
                )
            for gate_state in sorted(
                gates_by_track.get(observation.track_id, []),
                key=lambda item: item.gate_id,
            ):
                event, diagnostic = self._process_gate(
                    run_id, observation, assignment, trajectory, gate_state
                )
                if event is not None:
                    crossings.append(event)
                if diagnostic is not None:
                    diagnostics.append(diagnostic)
            emitted_zones, zone_diagnostics = self._process_zone(
                run_id, observation, assignment
            )
            zone_events.extend(emitted_zones)
            diagnostics.extend(zone_diagnostics)
            for zone_event in emitted_zones:
                movement, movement_diagnostic = self._process_movement(zone_event)
                if movement is not None:
                    movements.append(movement)
                if movement_diagnostic is not None:
                    diagnostics.append(movement_diagnostic)
        if observations:
            self._last_frame = max(self._last_frame, observations[0].frame_index)
        return EventFrameResult(crossings, zone_events, movements, diagnostics)

    def apply_lifecycle_events(
        self,
        lifecycle_events: Sequence[TrackLifecycleEvent],
    ) -> EventFrameResult:
        """Finalize and release per-track state for terminated tracks."""

        movements: list[MovementEvent] = []
        diagnostics: list[EventDiagnostic] = []
        for lifecycle in sorted(lifecycle_events, key=lambda item: item.track_id):
            if lifecycle.new_state is not TrackingState.TERMINATED:
                continue
            movement_state = self._movement_states.get(lifecycle.track_id)
            if movement_state is not None and movement_state.origin_event is not None:
                movement = self._incomplete_movement(
                    lifecycle.run_id,
                    lifecycle.track_id,
                    lifecycle.event_frame_index,
                    lifecycle.event_timestamp_s,
                    movement_state,
                )
                movements.append(movement)
                diagnostics.append(
                    self._diagnostic(
                        lifecycle.run_id,
                        lifecycle.track_id,
                        lifecycle.event_frame_index,
                        lifecycle.event_timestamp_s,
                        DiagnosticReason.TRACK_TERMINATED_INCOMPLETE,
                        candidate_event_key=movement.event_key,
                        details={"movement_status": movement.movement_status.value},
                    )
                )
            self._release_track(lifecycle.track_id)
        return EventFrameResult(movement_events=movements, diagnostics=diagnostics)

    def reset(self) -> None:
        """Discard all bounded state and duplicate registries."""

        self._gate_states.clear()
        self._zone_states.clear()
        self._movement_states.clear()
        self._classes.clear()
        self._accepted_crossing_keys.clear()
        self._movement_keys.clear()
        self._last_frame = -1

    def _process_gate(
        self,
        run_id: str,
        observation: TrackObservation,
        assignment: SceneAssignment,
        trajectory: TrajectoryPoint,
        gate_state: GateState,
    ) -> tuple[CrossingEvent | None, EventDiagnostic | None]:
        gate = self._gate_by_id.get(gate_state.gate_id)
        compiled_gate = self._compiled_gate_by_id.get(gate_state.gate_id)
        if gate is None or compiled_gate is None or not gate.event_policy.enabled:
            return None, None
        state = self._gate_states.setdefault(
            (observation.track_id, gate.id), _GateTrackState()
        )
        snapshot = _Snapshot(
            observation.frame_index,
            observation.timestamp_s,
            observation.representative_x,
            observation.representative_y,
            observation.confidence,
            observation.vehicle_class,
            gate_state.signed_distance_px,
            trajectory.travel_direction,
            assignment.approach_id,
            assignment.lane_id,
            gate_state.within_proximity_buffer,
        )
        state.proximity_since_stable |= gate_state.within_proximity_buffer
        if gate_state.side is GateSide.ON_LINE:
            state.saw_on_line = True
            return None, None
        cfg = self.configuration.events.crossing
        if abs(gate_state.signed_distance_px) < cfg.side_hysteresis_px:
            return None, None
        if state.stable_side is None:
            if state.candidate_side is gate_state.side:
                state.candidate_count += 1
            else:
                state.candidate_side = gate_state.side
                state.candidate_count = 1
                state.candidate_snapshot = snapshot
            if state.candidate_count >= cfg.stable_side_observations:
                state.stable_side = gate_state.side
                state.stable_snapshot = snapshot
                state.candidate_side = None
                state.candidate_count = 0
                state.proximity_since_stable = gate_state.within_proximity_buffer
                state.saw_on_line = False
            return None, None
        if gate_state.side is state.stable_side:
            diagnostic = None
            if state.candidate_side is not None:
                diagnostic = self._diagnostic(
                    run_id,
                    observation.track_id,
                    observation.frame_index,
                    observation.timestamp_s,
                    DiagnosticReason.UNSTABLE_NEW_SIDE,
                    gate_id=gate.id,
                )
            elif state.saw_on_line:
                diagnostic = self._diagnostic(
                    run_id,
                    observation.track_id,
                    observation.frame_index,
                    observation.timestamp_s,
                    DiagnosticReason.LINE_TOUCH_ONLY,
                    gate_id=gate.id,
                )
            state.candidate_side = None
            state.candidate_count = 0
            state.candidate_snapshot = None
            state.stable_snapshot = snapshot
            state.proximity_since_stable = gate_state.within_proximity_buffer
            state.saw_on_line = False
            return None, diagnostic
        if state.candidate_side is gate_state.side:
            state.candidate_count += 1
        else:
            state.candidate_side = gate_state.side
            state.candidate_count = 1
            state.candidate_snapshot = snapshot
        if state.candidate_count < cfg.stable_side_observations:
            return None, None
        previous = state.stable_snapshot
        current = state.candidate_snapshot
        previous_side = state.stable_side
        state.stable_side = gate_state.side
        state.stable_snapshot = snapshot
        state.candidate_side = None
        state.candidate_count = 0
        proximity_seen = state.proximity_since_stable or snapshot.proximity
        state.proximity_since_stable = snapshot.proximity
        state.saw_on_line = False
        if previous is None or current is None:
            return None, None
        direction = (
            CrossingDirection.NEGATIVE_TO_POSITIVE
            if previous_side is GateSide.NEGATIVE
            else CrossingDirection.POSITIVE_TO_NEGATIVE
        )
        key = f"{run_id}|{observation.track_id}|{gate.id}|{direction.value}"
        reason = self._crossing_rejection(
            gate, compiled_gate.p1, compiled_gate.p2, previous, current, proximity_seen
        )
        if reason is not None:
            return None, self._diagnostic(
                run_id,
                observation.track_id,
                current.frame_index,
                current.timestamp_s,
                reason,
                gate_id=gate.id,
                candidate_event_key=key,
            )
        if key in self._accepted_crossing_keys:
            return None, self._diagnostic(
                run_id,
                observation.track_id,
                current.frame_index,
                current.timestamp_s,
                DiagnosticReason.DUPLICATE_CROSSING,
                gate_id=gate.id,
                candidate_event_key=key,
            )
        alpha = signed_distance_interpolation(
            previous.signed_distance, current.signed_distance
        )
        if alpha is None:
            return None, self._diagnostic(
                run_id,
                observation.track_id,
                current.frame_index,
                current.timestamp_s,
                DiagnosticReason.INVALID_INTERPOLATION,
                gate_id=gate.id,
                candidate_event_key=key,
            )
        intersection = finite_segment_intersection(
            (previous.x, previous.y),
            (current.x, current.y),
            compiled_gate.p1,
            compiled_gate.p2,
            projection_tolerance=cfg.segment_projection_tolerance,
        )
        crossing_x = previous.x + alpha * (current.x - previous.x)
        crossing_y = previous.y + alpha * (current.y - previous.y)
        projection = intersection.gate_projection_fraction
        if projection is None:
            projection = gate_state.projection_fraction
        if self.configuration.coordinate_system.value == "normalized_image":
            crossing_x /= self._width_px
            crossing_y /= self._height_px
        event = CrossingEvent(
            run_id=run_id,
            event_id=_stable_id("crossing", key),
            event_key=key,
            track_id=observation.track_id,
            vehicle_class=previous.vehicle_class,
            gate_id=gate.id,
            crossing_direction=direction,
            travel_direction=current.travel_direction,
            event_frame_index=current.frame_index,
            event_timestamp_s=previous.timestamp_s
            + alpha * (current.timestamp_s - previous.timestamp_s),
            crossing_x=crossing_x,
            crossing_y=crossing_y,
            coordinate_system=self.configuration.coordinate_system,
            previous_frame_index=previous.frame_index,
            current_frame_index=current.frame_index,
            previous_signed_distance_px=previous.signed_distance,
            current_signed_distance_px=current.signed_distance,
            gate_projection_fraction=projection,
            confidence=min(previous.confidence, current.confidence),
            origin_approach_id=current.approach_id,
            lane_id=current.lane_id,
        )
        self._accepted_crossing_keys.add(key)
        return event, None

    def _crossing_rejection(
        self,
        gate: GateConfiguration,
        gate_p1: tuple[float, float],
        gate_p2: tuple[float, float],
        previous: _Snapshot,
        current: _Snapshot,
        proximity_seen: bool,
    ) -> DiagnosticReason | None:
        cfg = self.configuration.events.crossing
        if current.frame_index - previous.frame_index > cfg.maximum_transition_gap_frames:
            return DiagnosticReason.TRANSITION_GAP_EXCEEDED
        if (
            abs(previous.signed_distance) < cfg.side_hysteresis_px
            or abs(current.signed_distance) < cfg.side_hysteresis_px
        ):
            return DiagnosticReason.INSUFFICIENT_HYSTERESIS
        if math.hypot(current.x - previous.x, current.y - previous.y) < (
            cfg.minimum_displacement_px
        ):
            return DiagnosticReason.INSUFFICIENT_DISPLACEMENT
        intersection = finite_segment_intersection(
            (previous.x, previous.y),
            (current.x, current.y),
            gate_p1,
            gate_p2,
            projection_tolerance=cfg.segment_projection_tolerance,
        )
        if cfg.require_segment_intersection and not intersection.intersects:
            return (
                DiagnosticReason.OUTSIDE_SEGMENT_EXTENT
                if intersection.gate_projection_fraction is not None
                else DiagnosticReason.NO_SEGMENT_INTERSECTION
            )
        if (
            cfg.require_within_segment_extent
            and intersection.gate_projection_fraction is not None
            and not (
                -cfg.segment_projection_tolerance
                <= intersection.gate_projection_fraction
                <= 1.0 + cfg.segment_projection_tolerance
            )
        ):
            return DiagnosticReason.OUTSIDE_SEGMENT_EXTENT
        if cfg.require_proximity_observation and not proximity_seen:
            return DiagnosticReason.PROXIMITY_NOT_OBSERVED
        allowed = gate.event_policy.allowed_travel_directions
        if allowed is not None:
            if current.travel_direction is TravelDirection.UNKNOWN:
                return DiagnosticReason.UNKNOWN_TRAVEL_DIRECTION
            if current.travel_direction not in allowed:
                return DiagnosticReason.DIRECTION_NOT_ALLOWED
        return None

    def _process_zone(
        self,
        run_id: str,
        observation: TrackObservation,
        assignment: SceneAssignment,
    ) -> tuple[list[ZoneEvent], list[EventDiagnostic]]:
        cfg = self.configuration.events.zones
        state = self._zone_states.setdefault(observation.track_id, _ZoneTrackState())
        primary = assignment.zone_ids[0] if assignment.zone_ids else None
        snapshot = _Snapshot(
            observation.frame_index,
            observation.timestamp_s,
            observation.representative_x,
            observation.representative_y,
            observation.confidence,
            observation.vehicle_class,
            approach_id=assignment.approach_id,
            lane_id=assignment.lane_id,
        )
        if primary is None:
            state.unassigned_count += 1
            state.unassigned_snapshot = state.unassigned_snapshot or snapshot
            if (
                state.stable_zone_id is not None
                and state.unassigned_count > cfg.unassigned_gap_tolerance_frames
            ):
                first = state.unassigned_snapshot
                event = self._zone_event(
                    run_id,
                    observation.track_id,
                    state.stable_zone_id,
                    EventType.ZONE_EXIT,
                    first,
                    snapshot,
                    next_zone_id=None,
                )
                state.stable_zone_id = None
                state.candidate_zone_id = None
                state.candidate_count = 0
                return [event], [
                    self._diagnostic(
                        run_id,
                        observation.track_id,
                        snapshot.frame_index,
                        snapshot.timestamp_s,
                        DiagnosticReason.LONG_UNASSIGNED_GAP,
                        zone_id=event.zone_id,
                    )
                ]
            return [], []
        state.unassigned_count = 0
        state.unassigned_snapshot = None
        if primary == state.stable_zone_id:
            state.candidate_zone_id = None
            state.candidate_count = 0
            return [], []
        if primary == state.candidate_zone_id:
            state.candidate_count += 1
        else:
            state.candidate_zone_id = primary
            state.candidate_count = 1
            state.candidate_snapshot = snapshot
        if state.candidate_count < cfg.stable_zone_observations:
            return [], []
        first = state.candidate_snapshot or snapshot
        previous = state.stable_zone_id
        state.stable_zone_id = primary
        state.candidate_zone_id = None
        state.candidate_count = 0
        emitted: list[ZoneEvent] = []
        if previous is not None:
            emitted.append(
                self._zone_event(
                    run_id,
                    observation.track_id,
                    previous,
                    EventType.ZONE_EXIT,
                    first,
                    snapshot,
                    next_zone_id=primary,
                )
            )
        if previous is not None or cfg.emit_initial_zone_entry:
            emitted.append(
                self._zone_event(
                    run_id,
                    observation.track_id,
                    primary,
                    EventType.ZONE_ENTRY,
                    first,
                    snapshot,
                    previous_zone_id=previous,
                )
            )
        diagnostics: list[EventDiagnostic] = []
        zone = self._zone_by_id[primary]
        if zone.zone_type is ZoneType.EXCLUSION:
            diagnostics.append(
                self._diagnostic(
                    run_id,
                    observation.track_id,
                    first.frame_index,
                    first.timestamp_s,
                    DiagnosticReason.EXCLUSION_ZONE_INTERRUPTION,
                    zone_id=primary,
                )
            )
            self._movement_states.pop(observation.track_id, None)
        return emitted, diagnostics

    def _zone_event(
        self,
        run_id: str,
        track_id: str,
        zone_id: str,
        event_type: EventType,
        first: _Snapshot,
        confirmation: _Snapshot,
        *,
        previous_zone_id: str | None = None,
        next_zone_id: str | None = None,
    ) -> ZoneEvent:
        zone = self._zone_by_id[zone_id]
        key = (
            f"{run_id}|{track_id}|{event_type.value}|{zone_id}|{first.frame_index}"
        )
        x, y = first.x, first.y
        if self.configuration.coordinate_system.value == "normalized_image":
            x /= self._width_px
            y /= self._height_px
        return ZoneEvent(
            run_id=run_id,
            event_id=_stable_id("zone", key),
            event_key=key,
            event_type=event_type,
            track_id=track_id,
            vehicle_class=first.vehicle_class,
            zone_id=zone_id,
            zone_type=zone.zone_type,
            approach_id=zone.approach_id,
            previous_zone_id=previous_zone_id,
            next_zone_id=next_zone_id,
            event_frame_index=first.frame_index,
            event_timestamp_s=first.timestamp_s,
            confirmation_frame_index=confirmation.frame_index,
            confirmation_timestamp_s=confirmation.timestamp_s,
            representative_x=x,
            representative_y=y,
            coordinate_system=self.configuration.coordinate_system,
            confidence=min(first.confidence, confirmation.confidence),
        )

    def _process_movement(
        self, event: ZoneEvent
    ) -> tuple[MovementEvent | None, EventDiagnostic | None]:
        if event.event_type is not EventType.ZONE_ENTRY:
            return None, None
        state = self._movement_states.get(event.track_id)
        if state is None:
            state = _MovementTrackState(event.vehicle_class)
            self._movement_states[event.track_id] = state
        state.confidence = min(state.confidence, event.confidence)
        if event.zone_type is ZoneType.EXCLUSION:
            self._movement_states.pop(event.track_id, None)
            return None, None
        if event.zone_type is ZoneType.ENTRY:
            if state.origin_event is None or (
                self.configuration.events.movements.allow_multiple_complete_movements_per_track
                and state.completed
            ):
                state.origin_event = event
                state.junction_event = None
                state.completed = False
                state.confidence = event.confidence
            return None, None
        if event.zone_type is ZoneType.JUNCTION:
            if state.origin_event is not None:
                state.junction_event = event
                state.confidence = min(state.confidence, event.confidence)
            return None, None
        if event.zone_type is not ZoneType.EXIT:
            return None, None
        movement, reason = self._movement_for_exit(event, state)
        if movement is None:
            return None, None
        diagnostic = (
            self._diagnostic(
                event.run_id,
                event.track_id,
                event.event_frame_index,
                event.event_timestamp_s,
                reason,
                zone_id=event.zone_id,
                movement_definition_id=movement.movement_definition_id,
                candidate_event_key=movement.event_key,
            )
            if reason is not None
            else None
        )
        state.completed = movement.movement_status is MovementStatus.COMPLETE
        if self.configuration.events.movements.allow_multiple_complete_movements_per_track:
            state.origin_event = None
            state.junction_event = None
        return movement, diagnostic

    def _movement_for_exit(
        self, destination: ZoneEvent, state: _MovementTrackState
    ) -> tuple[MovementEvent | None, DiagnosticReason | None]:
        cfg = self.configuration.events.movements
        origin = state.origin_event
        definition: MovementDefinitionConfiguration | None = None
        status = MovementStatus.COMPLETE
        reason: DiagnosticReason | None = None
        if origin is None and cfg.require_origin_entry_zone:
            status = MovementStatus.INCOMPLETE_ORIGIN
            reason = DiagnosticReason.MISSING_ORIGIN
        elif origin is not None:
            definition = self._movement_by_pair.get((origin.zone_id, destination.zone_id))
            duration = destination.event_timestamp_s - origin.event_timestamp_s
            if duration > cfg.maximum_movement_duration_s:
                status = MovementStatus.DURATION_EXCEEDED
                reason = DiagnosticReason.MOVEMENT_DURATION_EXCEEDED
            elif cfg.require_junction_zone and state.junction_event is None:
                status = MovementStatus.MISSING_JUNCTION_TRANSITION
                reason = DiagnosticReason.MISSING_JUNCTION
            elif definition is None:
                status = MovementStatus.UNCONFIGURED
                reason = DiagnosticReason.UNCONFIGURED_MOVEMENT
            elif not definition.permitted:
                status = MovementStatus.PROHIBITED
                reason = DiagnosticReason.PROHIBITED_MOVEMENT
        key = (
            f"{destination.run_id}|{destination.track_id}|"
            f"{origin.zone_id if origin else 'unknown'}|{destination.zone_id}"
        )
        if key in self._movement_keys:
            return None, None
        self._movement_keys.add(key)
        event = MovementEvent(
            run_id=destination.run_id,
            event_id=_stable_id("movement", key),
            event_key=key,
            track_id=destination.track_id,
            vehicle_class=state.vehicle_class,
            movement_definition_id=definition.id if definition else None,
            movement_type=definition.movement_type
            if definition
            else MovementType.UNKNOWN,
            movement_status=status,
            origin_zone_id=origin.zone_id if origin else None,
            destination_zone_id=destination.zone_id,
            origin_approach_id=origin.approach_id if origin else None,
            destination_approach_id=destination.approach_id,
            origin_zone_event_id=origin.event_id if origin else None,
            destination_zone_event_id=destination.event_id,
            junction_zone_event_id=state.junction_event.event_id
            if state.junction_event
            else None,
            event_frame_index=destination.event_frame_index,
            event_timestamp_s=destination.event_timestamp_s,
            started_frame_index=origin.event_frame_index if origin else None,
            started_timestamp_s=origin.event_timestamp_s if origin else None,
            travel_time_s=(
                destination.event_timestamp_s - origin.event_timestamp_s
                if origin
                else None
            ),
            confidence=min(state.confidence, destination.confidence),
            uncertainty_reason=reason.value if reason else None,
        )
        return event, reason

    def _incomplete_movement(
        self,
        run_id: str,
        track_id: str,
        frame_index: int,
        timestamp_s: float,
        state: _MovementTrackState,
    ) -> MovementEvent:
        origin = state.origin_event
        assert origin is not None
        key = f"{run_id}|{track_id}|{origin.zone_id}|missing_destination"
        return MovementEvent(
            run_id=run_id,
            event_id=_stable_id("movement", key),
            event_key=key,
            track_id=track_id,
            vehicle_class=state.vehicle_class,
            movement_type=MovementType.UNKNOWN,
            movement_status=MovementStatus.INCOMPLETE_DESTINATION,
            origin_zone_id=origin.zone_id,
            origin_approach_id=origin.approach_id,
            origin_zone_event_id=origin.event_id,
            junction_zone_event_id=state.junction_event.event_id
            if state.junction_event
            else None,
            event_frame_index=frame_index,
            event_timestamp_s=timestamp_s,
            started_frame_index=origin.event_frame_index,
            started_timestamp_s=origin.event_timestamp_s,
            travel_time_s=max(0.0, timestamp_s - origin.event_timestamp_s),
            confidence=state.confidence,
            uncertainty_reason=DiagnosticReason.MISSING_DESTINATION.value,
        )

    def _diagnostic(
        self,
        run_id: str,
        track_id: str,
        frame_index: int,
        timestamp_s: float,
        reason: DiagnosticReason,
        *,
        gate_id: str | None = None,
        zone_id: str | None = None,
        movement_definition_id: str | None = None,
        candidate_event_key: str | None = None,
        details: dict[str, str | int | float | bool | None] | None = None,
    ) -> EventDiagnostic:
        self._diagnostic_sequence += 1
        return EventDiagnostic(
            run_id=run_id,
            diagnostic_id=_stable_id(
                "diagnostic",
                run_id,
                track_id,
                frame_index,
                reason.value,
                self._diagnostic_sequence,
            ),
            track_id=track_id,
            event_frame_index=frame_index,
            event_timestamp_s=timestamp_s,
            reason=reason,
            severity="warning",
            gate_id=gate_id,
            zone_id=zone_id,
            movement_definition_id=movement_definition_id,
            candidate_event_key=candidate_event_key,
            details=details or {},
        )

    def _release_track(self, track_id: str) -> None:
        for key in [key for key in self._gate_states if key[0] == track_id]:
            del self._gate_states[key]
        self._zone_states.pop(track_id, None)
        self._movement_states.pop(track_id, None)
        self._classes.pop(track_id, None)


__all__ = ["EventFrameResult", "EventProcessor"]
