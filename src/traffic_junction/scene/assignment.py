"""Deterministic Stage 4 scene assignment."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, TypeVar

from traffic_junction.domain.enums import AssignmentStatus, ZoneType
from traffic_junction.domain.models import SceneAssignment, TrackObservation
from traffic_junction.scene.geometry import SceneGeometry


class SceneAssigner:
    """Assign canonical representative points to configured scene regions."""

    def __init__(self, geometry: SceneGeometry) -> None:
        self.geometry = geometry

    def assign(self, observation: TrackObservation) -> SceneAssignment:
        point = self.geometry.point_for_observation(observation)
        approaches = [
            item
            for item in self.geometry.approaches
            if item.polygon is not None and self.geometry.covers(item.polygon, point)
        ]
        lanes = [
            item
            for item in self.geometry.lanes
            if self.geometry.covers(item.polygon, point)
        ]
        zones = [
            item
            for item in self.geometry.zones
            if self.geometry.covers(item.polygon, point)
        ]
        ordered_zones = _rank(zones)
        zone_ids = [item.id for item in ordered_zones]
        if any(item.zone_type is ZoneType.EXCLUSION for item in zones):
            return self._result(
                observation,
                status=AssignmentStatus.EXCLUDED,
                zone_ids=zone_ids,
            )

        ordered_approaches = _rank(approaches)
        ordered_lanes = _rank(lanes)
        selected_approach = ordered_approaches[0] if ordered_approaches else None
        selected_lane = ordered_lanes[0] if ordered_lanes else None
        lane_approach_id = (
            selected_lane.approach_id if selected_lane is not None else None
        )
        direct_approach_id = (
            selected_approach.id if selected_approach is not None else None
        )
        approach_id = direct_approach_id or lane_approach_id

        reasons: list[str] = []
        if len(approaches) > 1:
            reasons.append(
                "multiple_approaches:" + ",".join(item.id for item in ordered_approaches)
            )
        if len(lanes) > 1:
            reasons.append("multiple_lanes:" + ",".join(item.id for item in ordered_lanes))
        if (
            direct_approach_id is not None
            and lane_approach_id is not None
            and direct_approach_id != lane_approach_id
        ):
            reasons.append(
                f"lane_approach_conflict:{direct_approach_id}!={lane_approach_id}"
            )
        if reasons:
            status = AssignmentStatus.AMBIGUOUS
        elif approach_id is not None and selected_lane is not None:
            status = AssignmentStatus.ASSIGNED
        elif approach_id is not None or selected_lane is not None or zone_ids:
            status = AssignmentStatus.PARTIAL
        else:
            status = AssignmentStatus.UNASSIGNED
        return self._result(
            observation,
            status=status,
            approach_id=approach_id,
            lane_id=selected_lane.id if selected_lane is not None else None,
            zone_ids=zone_ids,
            ambiguity_reason=";".join(reasons) if reasons else None,
        )

    def _result(
        self,
        observation: TrackObservation,
        *,
        status: AssignmentStatus,
        approach_id: str | None = None,
        lane_id: str | None = None,
        zone_ids: list[str] | None = None,
        ambiguity_reason: str | None = None,
    ) -> SceneAssignment:
        return SceneAssignment(
            run_id=observation.run_id,
            frame_index=observation.frame_index,
            timestamp_s=observation.timestamp_s,
            track_id=observation.track_id,
            representative_x=observation.representative_x,
            representative_y=observation.representative_y,
            coordinate_system=self.geometry.configuration.coordinate_system,
            assignment_status=status,
            approach_id=approach_id,
            lane_id=lane_id,
            zone_ids=zone_ids or [],
            ambiguity_reason=ambiguity_reason,
        )


class _Rankable(Protocol):
    @property
    def id(self) -> str: ...

    @property
    def priority(self) -> int: ...

    @property
    def area(self) -> float: ...


_RankableT = TypeVar("_RankableT", bound=_Rankable)


def _rank(candidates: Sequence[_RankableT]) -> list[_RankableT]:
    """Apply the public priority, smaller-area, lexical-ID tie-break policy."""

    return sorted(
        candidates,
        key=lambda item: (-item.priority, item.area, item.id),
    )


__all__ = ["SceneAssigner"]
