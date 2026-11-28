"""Canonical orchestration boundary for Stage 4 scene processing."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from traffic_junction.config.models import SceneConfiguration
from traffic_junction.domain.models import (
    GateState,
    SceneAssignment,
    TrackLifecycleEvent,
    TrackObservation,
    TrajectoryPoint,
)
from traffic_junction.scene.assignment import SceneAssigner
from traffic_junction.scene.gate_state import GateStateExtractor
from traffic_junction.scene.geometry import SceneGeometry
from traffic_junction.scene.trajectory import TrajectoryStore


@dataclass(frozen=True, slots=True)
class SceneFrameResult:
    """Bounded Stage 4 outputs for one video frame."""

    assignments: list[SceneAssignment]
    trajectories: list[TrajectoryPoint]
    gate_states: list[GateState]


class SceneProcessor:
    """Combine assignment, motion estimation, and geometric gate state."""

    def __init__(
        self,
        configuration: SceneConfiguration,
        *,
        width_px: int,
        height_px: int,
    ) -> None:
        self.geometry = SceneGeometry(
            configuration,
            width_px=width_px,
            height_px=height_px,
        )
        self.assigner = SceneAssigner(self.geometry)
        self.trajectories = TrajectoryStore(configuration.trajectory, self.geometry)
        self.gates = GateStateExtractor(self.geometry)

    def process(
        self,
        observations: Sequence[TrackObservation],
    ) -> SceneFrameResult:
        assignments: list[SceneAssignment] = []
        trajectories: list[TrajectoryPoint] = []
        gate_states: list[GateState] = []
        for observation in observations:
            assignment = self.assigner.assign(observation)
            trajectory = self.trajectories.process(observation, assignment)
            assignments.append(assignment)
            trajectories.append(trajectory)
            gate_states.extend(self.gates.extract(assignment))
        return SceneFrameResult(assignments, trajectories, gate_states)

    def apply_lifecycle_events(
        self,
        events: Sequence[TrackLifecycleEvent],
    ) -> None:
        self.trajectories.apply_lifecycle_events(events)

    def reset(self) -> None:
        self.trajectories.reset()


__all__ = ["SceneFrameResult", "SceneProcessor"]
