"""Unit tests for deterministic Stage 4 scene and trajectory processing."""

from __future__ import annotations

from typing import Any

import pytest

from traffic_junction.config.models import SceneConfiguration
from traffic_junction.domain.enums import (
    AssignmentStatus,
    GateSide,
    MotionState,
    TrackingState,
    TrackLifecycleReason,
    TravelDirection,
    VehicleClass,
)
from traffic_junction.domain.exceptions import (
    SceneConfigurationError,
    SceneProcessingError,
)
from traffic_junction.domain.models import (
    BoundingBox,
    SceneAssignment,
    TrackLifecycleEvent,
    TrackObservation,
)
from traffic_junction.scene.assignment import SceneAssigner
from traffic_junction.scene.gate_state import GateStateExtractor
from traffic_junction.scene.geometry import SceneGeometry
from traffic_junction.scene.processor import SceneProcessor
from traffic_junction.scene.trajectory import TrajectoryStore


def _scene_data() -> dict[str, Any]:
    return {
        "scene_id": "unit_scene",
        "coordinate_system": "pixel",
        "reference_frame": {"width_px": 100, "height_px": 100},
        "geometry": {"boundary_tolerance_px": 0},
        "trajectory": {
            "history_length": 4,
            "direction_window": 3,
            "max_gap_frames": 2,
            "minimum_displacement_px": 2,
            "direction_cosine_threshold": 0.5,
        },
        "approaches": [
            {
                "id": "approach_a",
                "polygon": [[0, 0], [60, 0], [60, 100], [0, 100]],
                "direction_vector": [1, 0],
            },
            {
                "id": "approach_b",
                "polygon": [[60, 0], [100, 0], [100, 100], [60, 100]],
                "direction_vector": [-1, 0],
            },
        ],
        "lanes": [
            {
                "id": "lane_a",
                "approach_id": "approach_a",
                "polygon": [[10, 0], [50, 0], [50, 100], [10, 100]],
            }
        ],
        "gates": [
            {
                "id": "gate_a",
                "approach_id": "approach_a",
                "lane_ids": ["lane_a"],
                "p1": [10, 50],
                "p2": [50, 50],
                "proximity_buffer_px": 5,
            }
        ],
        "zones": [
            {
                "id": "entry_a",
                "zone_type": "entry",
                "approach_id": "approach_a",
                "polygon": [[10, 0], [50, 0], [50, 25], [10, 25]],
            }
        ],
    }


def _observation(
    *,
    frame_index: int = 0,
    timestamp_s: float = 0,
    x: float = 20,
    y: float = 20,
    track_id: str = "car:1",
) -> TrackObservation:
    return TrackObservation(
        run_id="run",
        frame_index=frame_index,
        timestamp_s=timestamp_s,
        track_id=track_id,
        vehicle_class=VehicleClass.CAR,
        confidence=0.9,
        bbox=BoundingBox(x1=x - 2, y1=y - 5, x2=x + 2, y2=y),
        representative_x=x,
        representative_y=y,
        tracking_state=TrackingState.ACTIVE,
        source_detection_id=f"run:{frame_index}:0",
    )


def _geometry(data: dict[str, Any] | None = None) -> SceneGeometry:
    return SceneGeometry(
        SceneConfiguration.model_validate(data or _scene_data()),
        width_px=100,
        height_px=100,
    )


def test_normalized_geometry_scales_to_video_pixels() -> None:
    data = _scene_data()
    data["coordinate_system"] = "normalized_image"
    data.pop("reference_frame")
    for approach in data["approaches"]:
        approach["polygon"] = [
            [x / 100, y / 100] for x, y in approach["polygon"]
        ]
        approach["direction_vector"] = [
            approach["direction_vector"][0],
            approach["direction_vector"][1],
        ]
    for lane in data["lanes"]:
        lane["polygon"] = [[x / 100, y / 100] for x, y in lane["polygon"]]
    for gate in data["gates"]:
        gate["p1"] = [value / 100 for value in gate["p1"]]
        gate["p2"] = [value / 100 for value in gate["p2"]]
    for zone in data["zones"]:
        zone["polygon"] = [[x / 100, y / 100] for x, y in zone["polygon"]]

    geometry = SceneGeometry(
        SceneConfiguration.model_validate(data),
        width_px=200,
        height_px=100,
    )

    assert geometry.lanes[0].points[0] == (20, 0)
    assert geometry.gates[0].p2 == (100, 50)
    assert geometry.approaches[0].direction_vector == (200, 0)


def test_pixel_reference_mismatch_and_world_coordinates_fail_clearly() -> None:
    scene = SceneConfiguration.model_validate(_scene_data())
    with pytest.raises(SceneConfigurationError, match="do not match"):
        SceneGeometry(scene, width_px=101, height_px=100)

    data = _scene_data()
    data["coordinate_system"] = "world"
    world = SceneConfiguration.model_validate(data)
    with pytest.raises(SceneConfigurationError, match="not implemented"):
        SceneGeometry(world, width_px=100, height_px=100)


def test_representative_point_invariant_is_enforced() -> None:
    observation = _observation().model_copy(update={"representative_y": 19})

    with pytest.raises(SceneProcessingError, match="bottom-center"):
        SceneAssigner(_geometry()).assign(observation)


def test_boundary_membership_is_inclusive_and_assignment_is_stable() -> None:
    assignment = SceneAssigner(_geometry()).assign(_observation(x=10, y=20))

    assert assignment.assignment_status is AssignmentStatus.ASSIGNED
    assert assignment.approach_id == "approach_a"
    assert assignment.lane_id == "lane_a"
    assert assignment.zone_ids == ["entry_a"]


def test_exclusion_zone_has_assignment_precedence() -> None:
    data = _scene_data()
    data["zones"].append(
        {
            "id": "mask",
            "zone_type": "exclusion",
            "polygon": [[15, 15], [25, 15], [25, 25], [15, 25]],
        }
    )

    assignment = SceneAssigner(_geometry(data)).assign(_observation())

    assert assignment.assignment_status is AssignmentStatus.EXCLUDED
    assert assignment.approach_id is None
    assert assignment.lane_id is None
    assert assignment.zone_ids == ["mask", "entry_a"]


def test_overlapping_lanes_use_priority_but_report_ambiguity() -> None:
    data = _scene_data()
    data["lanes"].append(
        {
            "id": "lane_priority",
            "approach_id": "approach_a",
            "polygon": [[15, 0], [45, 0], [45, 100], [15, 100]],
            "priority": 5,
        }
    )

    assignment = SceneAssigner(_geometry(data)).assign(_observation())

    assert assignment.assignment_status is AssignmentStatus.AMBIGUOUS
    assert assignment.lane_id == "lane_priority"
    assert assignment.ambiguity_reason == "multiple_lanes:lane_priority,lane_a"


def test_lane_and_direct_approach_conflict_is_explicit() -> None:
    data = _scene_data()
    data["lanes"][0]["approach_id"] = "approach_b"

    assignment = SceneAssigner(_geometry(data)).assign(_observation())

    assert assignment.assignment_status is AssignmentStatus.AMBIGUOUS
    assert assignment.approach_id == "approach_a"
    assert assignment.ambiguity_reason == (
        "lane_approach_conflict:approach_a!=approach_b"
    )


def test_least_squares_motion_and_approach_relative_direction() -> None:
    geometry = _geometry()
    store = TrajectoryStore(geometry.configuration.trajectory, geometry)
    assigner = SceneAssigner(geometry)
    values = []
    for frame_index, x in enumerate((20, 25, 30)):
        observation = _observation(
            frame_index=frame_index,
            timestamp_s=frame_index * 0.5,
            x=x,
        )
        values.append(store.process(observation, assigner.assign(observation)))

    assert values[0].motion_state is MotionState.UNKNOWN
    assert values[-1].motion_state is MotionState.MOVING
    assert values[-1].velocity_x_px_per_s == pytest.approx(10)
    assert values[-1].velocity_y_px_per_s == pytest.approx(0)
    assert values[-1].heading_degrees == pytest.approx(0)
    assert values[-1].travel_direction is TravelDirection.TOWARD_JUNCTION
    assert values[-1].direction_valid


def test_stationary_gap_and_duplicate_timestamp_policies_are_explicit() -> None:
    geometry = _geometry()
    store = TrajectoryStore(geometry.configuration.trajectory, geometry)
    assigner = SceneAssigner(geometry)
    first = _observation()
    stationary = _observation(frame_index=1, timestamp_s=1, x=21)
    store.process(first, assigner.assign(first))
    stationary_result = store.process(stationary, assigner.assign(stationary))
    assert stationary_result.motion_state is MotionState.STATIONARY
    assert stationary_result.travel_direction is TravelDirection.STATIONARY
    assert not stationary_result.direction_valid

    gap = _observation(frame_index=5, timestamp_s=5, x=30)
    gap_result = store.process(gap, assigner.assign(gap))
    assert gap_result.sample_count == 1
    assert gap_result.direction_reason == "insufficient_history"

    duplicate = _observation(frame_index=6, timestamp_s=5, x=31)
    duplicate_result = store.process(duplicate, assigner.assign(duplicate))
    assert duplicate_result.sample_count == 1
    assert duplicate_result.direction_reason == "insufficient_history"


def test_lost_tracks_retain_history_and_terminated_tracks_release_it() -> None:
    geometry = _geometry()
    store = TrajectoryStore(geometry.configuration.trajectory, geometry)
    assignment = SceneAssigner(geometry).assign(_observation())
    store.process(_observation(), assignment)
    lost = TrackLifecycleEvent(
        run_id="run",
        track_id="car:1",
        event_frame_index=1,
        event_timestamp_s=1,
        previous_state=TrackingState.ACTIVE,
        new_state=TrackingState.LOST,
        reason=TrackLifecycleReason.MISSING_DETECTION,
    )
    store.apply_lifecycle_events([lost])
    assert store.active_track_count == 1
    terminated = lost.model_copy(
        update={
            "event_frame_index": 2,
            "event_timestamp_s": 2,
            "previous_state": TrackingState.LOST,
            "new_state": TrackingState.TERMINATED,
            "reason": TrackLifecycleReason.BUFFER_EXPIRED,
        }
    )
    store.apply_lifecycle_events([terminated])
    assert store.active_track_count == 0


@pytest.mark.parametrize(
    ("y", "expected_side", "expected_distance", "near"),
    [
        (45, GateSide.NEGATIVE, -5, True),
        (50, GateSide.ON_LINE, 0, True),
        (60, GateSide.POSITIVE, 10, False),
    ],
)
def test_gate_state_uses_directed_line_geometry(
    y: float,
    expected_side: GateSide,
    expected_distance: float,
    near: bool,
) -> None:
    geometry = _geometry()
    measurement = geometry.measure_gate((20, y), geometry.gates[0])

    assert measurement.side is expected_side
    assert measurement.signed_distance_px == pytest.approx(expected_distance)
    assert measurement.projection_fraction == pytest.approx(0.25)
    assert measurement.within_segment_extent
    assert measurement.within_proximity_buffer is near


def test_gate_relevance_prefers_lane_scope_then_approach() -> None:
    geometry = _geometry()
    assignment = SceneAssignment(
        run_id="run",
        frame_index=0,
        timestamp_s=0,
        track_id="car:1",
        representative_x=20,
        representative_y=20,
        coordinate_system="pixel",
        assignment_status="assigned",
        approach_id="approach_a",
        lane_id="lane_a",
    )

    states = GateStateExtractor(geometry).extract(assignment)

    assert [state.gate_id for state in states] == ["gate_a"]
    assert states[0].relevance_scope == "lane"


def test_scene_processor_emits_no_stage_five_semantics() -> None:
    processor = SceneProcessor(
        SceneConfiguration.model_validate(_scene_data()),
        width_px=100,
        height_px=100,
    )

    result = processor.process([_observation()])

    assert len(result.assignments) == 1
    assert len(result.trajectories) == 1
    assert len(result.gate_states) == 1
    serialized_names = {
        *type(result.assignments[0]).model_fields,
        *type(result.trajectories[0]).model_fields,
        *type(result.gate_states[0]).model_fields,
    }
    forbidden = {
        "crossed",
        "counted",
        "countable",
        "movement",
        "left_turn",
        "through",
        "right_turn",
    }
    assert serialized_names.isdisjoint(forbidden)
