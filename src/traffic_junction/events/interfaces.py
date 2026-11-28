"""Event-extraction boundary for future gate-crossing logic."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from traffic_junction.domain.models import (
    GateState,
    SceneAssignment,
    TrackLifecycleEvent,
    TrackObservation,
    TrajectoryPoint,
)
from traffic_junction.events.processor import EventFrameResult


class EventExtractor(Protocol):
    """Extract canonical Stage 5 rows from canonical Stage 4 inputs."""

    def process(
        self,
        observations: Sequence[TrackObservation],
        assignments: Sequence[SceneAssignment],
        trajectories: Sequence[TrajectoryPoint],
        gate_states: Sequence[GateState],
    ) -> EventFrameResult:
        """Process one frame."""

    def apply_lifecycle_events(
        self, lifecycle_events: Sequence[TrackLifecycleEvent]
    ) -> EventFrameResult:
        """Finalize terminated tracks."""

    def reset(self) -> None:
        """Reset state for reuse."""


__all__ = ["EventExtractor"]
