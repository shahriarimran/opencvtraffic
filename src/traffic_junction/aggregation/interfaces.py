"""Dependency-neutral Stage 6 aggregation boundary."""

from __future__ import annotations

from typing import Protocol

from traffic_junction.aggregation.models import AggregationResult, ObservationWindow
from traffic_junction.domain.models import CrossingEvent, MovementEvent


class TrafficAggregator(Protocol):
    """Consume canonical Stage 5 events and finalize Stage 6 datasets."""

    def process_crossing_event(self, event: CrossingEvent) -> None:
        """Consume one accepted or explicitly ignorable crossing event."""

    def process_movement_event(self, event: MovementEvent) -> None:
        """Consume one canonical movement event."""

    def finalize(self, observation_window: ObservationWindow) -> AggregationResult:
        """Finalize deterministic output for one observation window."""

    def reset(self) -> None:
        """Clear all run-local aggregation state."""


__all__ = ["TrafficAggregator"]
