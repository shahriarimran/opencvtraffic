"""Engineering boundary for future capacity-assessment methodologies."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Protocol

from traffic_junction.domain.models import CapacityResult, IntervalCount
from traffic_junction.engineering.models import (
    EngineeringAssumptions,
    EngineeringLaneGroup,
    JunctionAssessment,
    JunctionDemand,
    SignalPlan,
)


class CapacityMethod(Protocol):
    """Assess demand using a named, future engineering methodology."""

    def assess(
        self,
        demand: Sequence[IntervalCount],
        geometry: Mapping[str, object],
        signal_parameters: Mapping[str, object],
    ) -> CapacityResult:
        """Return one methodology-neutral capacity result."""


class JunctionEngineeringMethod(Protocol):
    """Replaceable preliminary junction-engineering method."""

    def assess(
        self,
        demand: JunctionDemand,
        geometry: list[EngineeringLaneGroup],
        signal_plan: SignalPlan,
        assumptions: EngineeringAssumptions,
    ) -> JunctionAssessment:
        """Assess one immutable demand/configuration scenario."""


__all__ = ["CapacityMethod", "JunctionEngineeringMethod"]
