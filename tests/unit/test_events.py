"""Deterministic Stage 5 event extraction tests."""

from __future__ import annotations

from pathlib import Path

import pyarrow.parquet as pq
import pytest
from pydantic import ValidationError

from traffic_junction.config.models import SceneConfiguration
from traffic_junction.domain.enums import (
    AssignmentStatus,
    CrossingDirection,
    DiagnosticReason,
    EventType,
    GateSide,
    MotionState,
    MovementStatus,
    MovementType,
    TrackingState,
    TrackLifecycleReason,
    TravelDirection,
    VehicleClass,
)
from traffic_junction.domain.models import (
    BoundingBox,
    GateState,
    SceneAssignment,
    TrackLifecycleEvent,
    TrackObservation,
    TrajectoryPoint,
)
from traffic_junction.events.geometry import finite_segment_intersection
from traffic_junction.events.processor import EventProcessor
from traffic_junction.storage.event_artifact import (
    CROSSING_EVENT_SCHEMA,
    EVENT_DIAGNOSTIC_SCHEMA,
    MOVEMENT_EVENT_SCHEMA,
    ZONE_EVENT_SCHEMA,
    CrossingEventArtifactWriter,
    EventDiagnosticArtifactWriter,
    MovementEventArtifactWriter,
    ZoneEventArtifactWriter,
)


def _scene(*, stable_side: int = 2, stable_zone: int = 1) -> SceneConfiguration:
    return SceneConfiguration.model_validate(
        {
            "scene_id": "event-test",
            "coordinate_system": "pixel",
            "reference_frame": {"width_px": 100, "height_px": 100},
            "events": {
                "schema_version": 1,
                "crossing": {
                    "stable_side_observations": stable_side,
                    "side_hysteresis_px": 3,
                    "minimum_displacement_px": 5,
                    "maximum_transition_gap_frames": 10,
                    "require_segment_intersection": True,
                    "require_within_segment_extent": True,
                    "segment_projection_tolerance": 0.02,
                    "require_proximity_observation": True,
                },
                "zones": {
                    "stable_zone_observations": stable_zone,
                    "unassigned_gap_tolerance_frames": 1,
                    "emit_initial_zone_entry": True,
                },
                "movements": {
                    "require_origin_entry_zone": True,
                    "require_destination_exit_zone": True,
                    "require_junction_zone": True,
                    "maximum_movement_duration_s": 30,
                    "allow_multiple_complete_movements_per_track": False,
                },
            },
            "approaches": [
                {
                    "id": "west",
                    "entry_zone": "entry",
                    "exit_zones": ["exit"],
                    "polygon": [[0, 0], [100, 0], [100, 100], [0, 100]],
                    "toward_junction_vector": [1, 0],
                }
            ],
            "lanes": [
                {
                    "id": "lane",
                    "approach_id": "west",
                    "polygon": [[0, 0], [100, 0], [100, 100], [0, 100]],
                }
            ],
            "gates": [
                {
                    "id": "gate",
                    "approach_id": "west",
                    "lane_ids": ["lane"],
                    "p1": [50, 0],
                    "p2": [50, 100],
                    "proximity_buffer_px": 20,
                }
            ],
            "zones": [
                {
                    "id": "entry",
                    "zone_type": "entry",
                    "approach_id": "west",
                    "polygon": [[0, 0], [30, 0], [30, 100], [0, 100]],
                },
                {
                    "id": "junction",
                    "zone_type": "junction",
                    "polygon": [[31, 0], [69, 0], [69, 100], [31, 100]],
                },
                {
                    "id": "exit",
                    "zone_type": "exit",
                    "approach_id": "west",
                    "polygon": [[70, 0], [100, 0], [100, 100], [70, 100]],
                },
            ],
            "movement_definitions": [
                {
                    "id": "west-through",
                    "origin_entry_zone_id": "entry",
                    "destination_exit_zone_id": "exit",
                    "movement_type": "through",
                    "permitted": True,
                }
            ],
        }
    )


def _frame(
    frame: int,
    x: float,
    *,
    zone: str | None = None,
    side: GateSide | None = None,
    direction: TravelDirection = TravelDirection.TOWARD_JUNCTION,
) -> tuple[
    list[TrackObservation],
    list[SceneAssignment],
    list[TrajectoryPoint],
    list[GateState],
]:
    observation = TrackObservation(
        run_id="run",
        frame_index=frame,
        timestamp_s=float(frame),
        track_id="car:1",
        vehicle_class=VehicleClass.CAR,
        confidence=0.9,
        bbox=BoundingBox(x1=x - 2, y1=40, x2=x + 2, y2=50),
        representative_x=x,
        representative_y=50,
        tracking_state=TrackingState.ACTIVE,
        source_detection_id=f"d{frame}",
    )
    assignment = SceneAssignment(
        run_id="run",
        frame_index=frame,
        timestamp_s=float(frame),
        track_id="car:1",
        representative_x=x,
        representative_y=50,
        coordinate_system="pixel",
        assignment_status=AssignmentStatus.ASSIGNED,
        approach_id="west",
        lane_id="lane",
        zone_ids=[zone] if zone else [],
    )
    trajectory = TrajectoryPoint(
        run_id="run",
        frame_index=frame,
        timestamp_s=float(frame),
        track_id="car:1",
        representative_x=x,
        representative_y=50,
        approach_id="west",
        lane_id="lane",
        sample_count=max(1, frame + 1),
        elapsed_s=float(frame),
        displacement_px=0,
        motion_state=MotionState.MOVING,
        travel_direction=direction,
        direction_valid=True,
        direction_reason="test",
    )
    gates = []
    if side is not None:
        signed = 50 - x
        gates.append(
            GateState(
                run_id="run",
                frame_index=frame,
                timestamp_s=float(frame),
                track_id="car:1",
                gate_id="gate",
                signed_distance_px=signed,
                projection_fraction=0.5,
                within_segment_extent=True,
                within_proximity_buffer=abs(signed) <= 20,
                side=side,
                relevance_scope="lane",
            )
        )
    return [observation], [assignment], [trajectory], gates


def test_finite_segment_intersection_accepts_endpoint_and_rejects_collinear() -> None:
    endpoint = finite_segment_intersection((0, 0), (10, 0), (10, 0), (10, 5))
    assert endpoint.intersects
    assert endpoint.gate_projection_fraction == pytest.approx(0)
    collinear = finite_segment_intersection((0, 0), (10, 0), (2, 0), (8, 0))
    assert not collinear.intersects
    assert collinear.collinear
    zero_length = finite_segment_intersection((0, 0), (0, 0), (0, 0), (1, 1))
    assert not zero_length.intersects


def test_scene_event_defaults_are_backward_compatible_and_strict() -> None:
    scene = _scene()
    assert scene.events.schema_version == 1
    assert scene.events.crossing.side_hysteresis_px == 3
    with pytest.raises(ValidationError, match="Extra inputs"):
        SceneConfiguration.model_validate(
            {
                **scene.model_dump(mode="json"),
                "events": {
                    **scene.events.model_dump(mode="json"),
                    "unexpected": True,
                },
            }
        )


def test_invalid_and_duplicate_movement_definitions_are_rejected() -> None:
    data = _scene().model_dump(mode="json")
    data["movement_definitions"][0]["origin_entry_zone_id"] = "junction"
    with pytest.raises(ValidationError, match="origin must reference an entry"):
        SceneConfiguration.model_validate(data)
    data = _scene().model_dump(mode="json")
    data["movement_definitions"].append(
        {**data["movement_definitions"][0], "id": "duplicate"}
    )
    with pytest.raises(ValidationError, match="pairs must be unique"):
        SceneConfiguration.model_validate(data)


def test_crossing_requires_stable_opposite_side_and_interpolates() -> None:
    processor = EventProcessor(_scene(), width_px=100, height_px=100)
    outputs = []
    for args in (
        _frame(0, 40, side=GateSide.POSITIVE),
        _frame(1, 41, side=GateSide.POSITIVE),
        _frame(2, 59, side=GateSide.NEGATIVE),
        _frame(3, 60, side=GateSide.NEGATIVE),
    ):
        outputs.append(processor.process(*args))
    events = [event for output in outputs for event in output.crossing_events]
    assert len(events) == 1
    event = events[0]
    assert event.crossing_direction is CrossingDirection.POSITIVE_TO_NEGATIVE
    assert event.event_timestamp_s == pytest.approx(1.5)
    assert event.crossing_x == pytest.approx(50)
    assert event.confidence == pytest.approx(0.9)


def test_line_touch_return_is_diagnostic_not_crossing() -> None:
    processor = EventProcessor(_scene(stable_side=1), width_px=100, height_px=100)
    processor.process(*_frame(0, 40, side=GateSide.POSITIVE))
    processor.process(*_frame(1, 50, side=GateSide.ON_LINE))
    result = processor.process(*_frame(2, 40, side=GateSide.POSITIVE))
    assert not result.crossing_events
    assert [item.reason for item in result.diagnostics] == [
        DiagnosticReason.LINE_TOUCH_ONLY
    ]


def test_explicit_direction_policy_rejects_unknown() -> None:
    data = _scene(stable_side=1).model_dump(mode="json")
    data["gates"][0]["event_policy"]["allowed_travel_directions"] = [
        "toward_junction"
    ]
    processor = EventProcessor(
        SceneConfiguration.model_validate(data), width_px=100, height_px=100
    )
    processor.process(
        *_frame(
            0,
            40,
            side=GateSide.POSITIVE,
            direction=TravelDirection.UNKNOWN,
        )
    )
    result = processor.process(
        *_frame(
            1,
            60,
            side=GateSide.NEGATIVE,
            direction=TravelDirection.UNKNOWN,
        )
    )
    assert not result.crossing_events
    assert result.diagnostics[0].reason is DiagnosticReason.UNKNOWN_TRAVEL_DIRECTION


def test_disabled_gate_and_routine_same_side_emit_nothing() -> None:
    data = _scene(stable_side=1).model_dump(mode="json")
    data["gates"][0]["event_policy"]["enabled"] = False
    disabled = EventProcessor(
        SceneConfiguration.model_validate(data), width_px=100, height_px=100
    )
    assert disabled.process(
        *_frame(0, 40, side=GateSide.POSITIVE)
    ).diagnostics == []
    assert disabled.process(
        *_frame(1, 60, side=GateSide.NEGATIVE)
    ).crossing_events == []
    enabled = EventProcessor(
        _scene(stable_side=1), width_px=100, height_px=100
    )
    enabled.process(*_frame(0, 40, side=GateSide.POSITIVE))
    same_side = enabled.process(*_frame(1, 42, side=GateSide.POSITIVE))
    assert same_side.crossing_events == []
    assert same_side.diagnostics == []


def test_duplicate_registry_allows_opposite_direction_only_once_each() -> None:
    processor = EventProcessor(_scene(stable_side=1), width_px=100, height_px=100)
    forward = processor.process(*_frame(0, 40, side=GateSide.POSITIVE))
    assert not forward.crossing_events
    forward = processor.process(*_frame(1, 60, side=GateSide.NEGATIVE))
    reverse = processor.process(*_frame(2, 40, side=GateSide.POSITIVE))
    duplicate = processor.process(*_frame(3, 60, side=GateSide.NEGATIVE))
    assert len(forward.crossing_events) == 1
    assert len(reverse.crossing_events) == 1
    assert (
        forward.crossing_events[0].crossing_direction
        is CrossingDirection.POSITIVE_TO_NEGATIVE
    )
    assert (
        reverse.crossing_events[0].crossing_direction
        is CrossingDirection.NEGATIVE_TO_POSITIVE
    )
    assert duplicate.diagnostics[0].reason is DiagnosticReason.DUPLICATE_CROSSING


def test_normalized_scene_emits_normalized_crossing_coordinate() -> None:
    data = _scene(stable_side=1).model_dump(mode="json")
    data["coordinate_system"] = "normalized_image"
    for approach in data["approaches"]:
        approach["polygon"] = [
            [x / 100, y / 100] for x, y in approach["polygon"]
        ]
        approach["toward_junction_vector"] = [
            value / 100 for value in approach["toward_junction_vector"]
        ]
    for lane in data["lanes"]:
        lane["polygon"] = [[x / 100, y / 100] for x, y in lane["polygon"]]
    for zone in data["zones"]:
        zone["polygon"] = [[x / 100, y / 100] for x, y in zone["polygon"]]
    for gate in data["gates"]:
        gate["p1"] = [value / 100 for value in gate["p1"]]
        gate["p2"] = [value / 100 for value in gate["p2"]]
    processor = EventProcessor(
        SceneConfiguration.model_validate(data), width_px=100, height_px=100
    )
    processor.process(*_frame(0, 40, side=GateSide.POSITIVE))
    result = processor.process(*_frame(1, 60, side=GateSide.NEGATIVE))
    assert result.crossing_events[0].crossing_x == pytest.approx(0.5)
    assert result.crossing_events[0].crossing_y == pytest.approx(0.5)
    assert result.crossing_events[0].coordinate_system.value == "normalized_image"


def test_short_unassigned_gap_is_tolerated_and_long_gap_exits_at_first_gap() -> None:
    processor = EventProcessor(
        _scene(stable_side=1, stable_zone=1), width_px=100, height_px=100
    )
    processor.process(*_frame(0, 20, zone="entry"))
    assert processor.process(*_frame(1, 20)).zone_events == []
    assert processor.process(*_frame(2, 20, zone="entry")).zone_events == []
    assert processor.process(*_frame(3, 20)).zone_events == []
    result = processor.process(*_frame(4, 20))
    assert len(result.zone_events) == 1
    assert result.zone_events[0].event_type is EventType.ZONE_EXIT
    assert result.zone_events[0].event_frame_index == 3
    assert result.zone_events[0].confirmation_frame_index == 4


def test_zone_sequence_emits_complete_configured_movement() -> None:
    processor = EventProcessor(
        _scene(stable_side=1, stable_zone=1), width_px=100, height_px=100
    )
    results = [
        processor.process(*_frame(0, 20, zone="entry")),
        processor.process(*_frame(1, 50, zone="junction")),
        processor.process(*_frame(2, 80, zone="exit")),
    ]
    zone_events = [event for result in results for event in result.zone_events]
    movements = [event for result in results for event in result.movement_events]
    assert [event.event_type for event in zone_events] == [
        EventType.ZONE_ENTRY,
        EventType.ZONE_EXIT,
        EventType.ZONE_ENTRY,
        EventType.ZONE_EXIT,
        EventType.ZONE_ENTRY,
    ]
    assert len(movements) == 1
    assert movements[0].movement_type is MovementType.THROUGH
    assert movements[0].movement_status is MovementStatus.COMPLETE
    assert movements[0].travel_time_s == pytest.approx(2)


def test_termination_emits_incomplete_destination_and_releases_state() -> None:
    processor = EventProcessor(
        _scene(stable_side=1, stable_zone=1), width_px=100, height_px=100
    )
    processor.process(*_frame(0, 20, zone="entry"))
    result = processor.apply_lifecycle_events(
        [
            TrackLifecycleEvent(
                run_id="run",
                track_id="car:1",
                event_frame_index=1,
                event_timestamp_s=1,
                previous_state=TrackingState.ACTIVE,
                new_state=TrackingState.TERMINATED,
                reason=TrackLifecycleReason.END_OF_VIDEO,
            )
        ]
    )
    assert result.movement_events[0].movement_status is (
        MovementStatus.INCOMPLETE_DESTINATION
    )
    assert result.diagnostics[0].reason is (
        DiagnosticReason.TRACK_TERMINATED_INCOMPLETE
    )


def test_empty_event_artifacts_publish_exact_schemas(tmp_path: Path) -> None:
    writers = [
        (CrossingEventArtifactWriter(tmp_path), CROSSING_EVENT_SCHEMA),
        (ZoneEventArtifactWriter(tmp_path), ZONE_EVENT_SCHEMA),
        (MovementEventArtifactWriter(tmp_path), MOVEMENT_EVENT_SCHEMA),
        (EventDiagnosticArtifactWriter(tmp_path), EVENT_DIAGNOSTIC_SCHEMA),
    ]
    for writer, schema in writers:
        with writer:
            writer.write_batch([])
        table = pq.read_table(writer.target_path)
        assert table.num_rows == 0
        assert table.schema == schema
