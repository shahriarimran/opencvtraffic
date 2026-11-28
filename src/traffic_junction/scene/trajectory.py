"""Bounded per-track history and least-squares pixel-motion estimation."""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass

from traffic_junction.config.models import TrajectoryConfiguration
from traffic_junction.domain.enums import (
    MotionState,
    TrackingState,
    TravelDirection,
)
from traffic_junction.domain.models import (
    SceneAssignment,
    TrackLifecycleEvent,
    TrackObservation,
    TrajectoryPoint,
)
from traffic_junction.scene.direction import classify_direction, heading_degrees
from traffic_junction.scene.geometry import SceneGeometry


@dataclass(frozen=True, slots=True)
class _HistoryPoint:
    frame_index: int
    timestamp_s: float
    x: float
    y: float


class TrajectoryStore:
    """Retain only a configured rolling history for each active track."""

    def __init__(
        self,
        configuration: TrajectoryConfiguration,
        geometry: SceneGeometry,
    ) -> None:
        self.configuration = configuration
        self.geometry = geometry
        self._history: dict[str, deque[_HistoryPoint]] = {}

    @property
    def active_track_count(self) -> int:
        return len(self._history)

    def process(
        self,
        observation: TrackObservation,
        assignment: SceneAssignment,
    ) -> TrajectoryPoint:
        history = self._history.setdefault(
            observation.track_id,
            deque(maxlen=self.configuration.history_length),
        )
        if history and (
            observation.frame_index - history[-1].frame_index
            > self.configuration.max_gap_frames
            or observation.timestamp_s <= history[-1].timestamp_s
        ):
            history.clear()
        history.append(
            _HistoryPoint(
                frame_index=observation.frame_index,
                timestamp_s=observation.timestamp_s,
                x=observation.representative_x,
                y=observation.representative_y,
            )
        )
        window = tuple(history)[-self.configuration.direction_window :]
        estimate = _estimate_motion(
            window,
            minimum_displacement_px=self.configuration.minimum_displacement_px,
        )
        if estimate.motion_state is MotionState.MOVING:
            direction, valid, reason = classify_direction(
                (estimate.velocity_x, estimate.velocity_y),
                self.geometry.approach_direction(assignment.approach_id),
                cosine_threshold=self.configuration.direction_cosine_threshold,
            )
        elif estimate.motion_state is MotionState.STATIONARY:
            direction = TravelDirection.STATIONARY
            valid = False
            reason = "below_minimum_displacement"
        else:
            direction = TravelDirection.UNKNOWN
            valid = False
            reason = estimate.reason
        return TrajectoryPoint(
            run_id=observation.run_id,
            frame_index=observation.frame_index,
            timestamp_s=observation.timestamp_s,
            track_id=observation.track_id,
            representative_x=observation.representative_x,
            representative_y=observation.representative_y,
            approach_id=assignment.approach_id,
            lane_id=assignment.lane_id,
            sample_count=len(window),
            elapsed_s=estimate.elapsed_s,
            displacement_px=estimate.displacement_px,
            velocity_x_px_per_s=(
                estimate.velocity_x
                if estimate.motion_state is not MotionState.UNKNOWN
                else None
            ),
            velocity_y_px_per_s=(
                estimate.velocity_y
                if estimate.motion_state is not MotionState.UNKNOWN
                else None
            ),
            heading_degrees=(
                heading_degrees(estimate.velocity_x, estimate.velocity_y)
                if estimate.motion_state is MotionState.MOVING
                else None
            ),
            motion_state=estimate.motion_state,
            travel_direction=direction,
            direction_valid=valid,
            direction_reason=reason,
        )

    def apply_lifecycle_events(
        self,
        events: Sequence[TrackLifecycleEvent],
    ) -> None:
        """Release history only when a track is canonically terminated."""

        for event in events:
            if event.new_state is TrackingState.TERMINATED:
                self._history.pop(event.track_id, None)

    def reset(self) -> None:
        self._history.clear()


@dataclass(frozen=True, slots=True)
class _MotionEstimate:
    velocity_x: float
    velocity_y: float
    elapsed_s: float
    displacement_px: float
    motion_state: MotionState
    reason: str


def _estimate_motion(
    points: Sequence[_HistoryPoint],
    *,
    minimum_displacement_px: float,
) -> _MotionEstimate:
    if len(points) < 2:
        return _MotionEstimate(0, 0, 0, 0, MotionState.UNKNOWN, "insufficient_history")
    elapsed_s = points[-1].timestamp_s - points[0].timestamp_s
    displacement = math.hypot(
        points[-1].x - points[0].x,
        points[-1].y - points[0].y,
    )
    if elapsed_s <= 0:
        return _MotionEstimate(
            0,
            0,
            0,
            displacement,
            MotionState.UNKNOWN,
            "non_increasing_timestamps",
        )
    mean_time = sum(point.timestamp_s for point in points) / len(points)
    variance = sum((point.timestamp_s - mean_time) ** 2 for point in points)
    if variance <= 0:
        return _MotionEstimate(
            0,
            0,
            elapsed_s,
            displacement,
            MotionState.UNKNOWN,
            "zero_time_variance",
        )
    mean_x = sum(point.x for point in points) / len(points)
    mean_y = sum(point.y for point in points) / len(points)
    velocity_x = sum(
        (point.timestamp_s - mean_time) * (point.x - mean_x) for point in points
    ) / variance
    velocity_y = sum(
        (point.timestamp_s - mean_time) * (point.y - mean_y) for point in points
    ) / variance
    motion_state = (
        MotionState.STATIONARY
        if displacement < minimum_displacement_px
        else MotionState.MOVING
    )
    return _MotionEstimate(
        velocity_x,
        velocity_y,
        elapsed_s,
        displacement,
        motion_state,
        "estimated",
    )


__all__ = ["TrajectoryStore"]
