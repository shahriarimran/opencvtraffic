"""Project-owned track lifecycle management."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from traffic_junction.domain.enums import TrackingState, TrackLifecycleReason
from traffic_junction.domain.exceptions import TrackingError
from traffic_junction.domain.models import (
    FrameContext,
    TrackLifecycleEvent,
    TrackObservation,
)


@dataclass(slots=True)
class TrackLifecycle:
    """Mutable per-track facts retained for the duration of one run."""

    track_id: str
    first_seen_frame: int
    last_seen_frame: int
    frames_observed: int
    frames_missing: int
    state: TrackingState
    termination_frame: int | None = None


class TrackLifecycleManager:
    """Record state transitions without fabricating trajectory observations."""

    def __init__(self, run_id: str, recovery_buffer_frames: int) -> None:
        if not run_id.strip():
            raise TrackingError("Track lifecycle run_id must be non-empty.")
        if (
            isinstance(recovery_buffer_frames, bool)
            or not isinstance(recovery_buffer_frames, int)
            or recovery_buffer_frames < 0
        ):
            raise TrackingError("Track recovery buffer must be a non-negative integer.")
        self.run_id = run_id
        self.recovery_buffer_frames = recovery_buffer_frames
        self._tracks: dict[str, TrackLifecycle] = {}

    def update(
        self,
        observations: Sequence[TrackObservation],
        frame_context: FrameContext,
    ) -> list[TrackLifecycleEvent]:
        """Apply active associations and missing-frame transitions."""

        self._validate_frame(observations, frame_context)
        events: list[TrackLifecycleEvent] = []
        active_ids = {observation.track_id for observation in observations}

        for observation in observations:
            record = self._tracks.get(observation.track_id)
            if record is None:
                self._tracks[observation.track_id] = TrackLifecycle(
                    track_id=observation.track_id,
                    first_seen_frame=frame_context.frame_index,
                    last_seen_frame=frame_context.frame_index,
                    frames_observed=1,
                    frames_missing=0,
                    state=TrackingState.ACTIVE,
                )
                events.append(
                    self._event(
                        observation.track_id,
                        frame_context,
                        previous_state=None,
                        new_state=TrackingState.ACTIVE,
                        reason=TrackLifecycleReason.CREATED,
                    )
                )
                continue
            if record.state is TrackingState.TERMINATED:
                raise TrackingError(
                    f"Tracker reused terminated track ID {record.track_id!r} "
                    f"at frame {frame_context.frame_index}."
                )
            previous_state = record.state
            record.state = TrackingState.ACTIVE
            record.last_seen_frame = frame_context.frame_index
            record.frames_observed += 1
            record.frames_missing = 0
            if previous_state is TrackingState.LOST:
                events.append(
                    self._event(
                        record.track_id,
                        frame_context,
                        previous_state=previous_state,
                        new_state=TrackingState.ACTIVE,
                        reason=TrackLifecycleReason.RECOVERED,
                    )
                )

        for track_id, record in self._tracks.items():
            if track_id in active_ids or record.state is TrackingState.TERMINATED:
                continue
            previous_state = record.state
            record.frames_missing += 1
            if record.frames_missing > self.recovery_buffer_frames:
                record.state = TrackingState.TERMINATED
                record.termination_frame = frame_context.frame_index
                events.append(
                    self._event(
                        track_id,
                        frame_context,
                        previous_state=previous_state,
                        new_state=TrackingState.TERMINATED,
                        reason=TrackLifecycleReason.BUFFER_EXPIRED,
                    )
                )
            elif previous_state is TrackingState.ACTIVE:
                record.state = TrackingState.LOST
                events.append(
                    self._event(
                        track_id,
                        frame_context,
                        previous_state=previous_state,
                        new_state=TrackingState.LOST,
                        reason=TrackLifecycleReason.MISSING_DETECTION,
                    )
                )
        return events

    def finalize(self, frame_context: FrameContext | None) -> list[TrackLifecycleEvent]:
        """Close every remaining track explicitly at end of video."""

        if frame_context is None:
            if self._tracks:
                raise TrackingError("Cannot finalize existing tracks without frame context.")
            return []
        if frame_context.run_id != self.run_id:
            raise TrackingError("End-of-video frame context belongs to another run.")

        events: list[TrackLifecycleEvent] = []
        for record in self._tracks.values():
            if record.state is TrackingState.TERMINATED:
                continue
            previous_state = record.state
            record.state = TrackingState.TERMINATED
            record.termination_frame = frame_context.frame_index
            events.append(
                self._event(
                    record.track_id,
                    frame_context,
                    previous_state=previous_state,
                    new_state=TrackingState.TERMINATED,
                    reason=TrackLifecycleReason.END_OF_VIDEO,
                )
            )
        return events

    def reset(self) -> None:
        """Remove every lifecycle record before another run."""

        self._tracks.clear()

    @property
    def unique_track_count(self) -> int:
        """Return the number of distinct IDs observed in this run."""

        return len(self._tracks)

    @property
    def terminated_track_count(self) -> int:
        """Return how many tracks have reached the terminal state."""

        return sum(
            record.state is TrackingState.TERMINATED
            for record in self._tracks.values()
        )

    @property
    def snapshots(self) -> tuple[TrackLifecycle, ...]:
        """Return detached records for diagnostics and deterministic tests."""

        return tuple(replace(record) for record in self._tracks.values())

    def _validate_frame(
        self,
        observations: Sequence[TrackObservation],
        frame_context: FrameContext,
    ) -> None:
        if frame_context.run_id != self.run_id:
            raise TrackingError("Frame context belongs to another lifecycle run.")
        track_ids: set[str] = set()
        for observation in observations:
            if (
                observation.run_id != self.run_id
                or observation.frame_index != frame_context.frame_index
                or observation.timestamp_s != frame_context.timestamp_s
            ):
                raise TrackingError(
                    "Track observation identity does not match its frame context."
                )
            if observation.track_id in track_ids:
                raise TrackingError(
                    f"Duplicate active track ID {observation.track_id!r} "
                    f"at frame {frame_context.frame_index}."
                )
            track_ids.add(observation.track_id)

    def _event(
        self,
        track_id: str,
        frame_context: FrameContext,
        *,
        previous_state: TrackingState | None,
        new_state: TrackingState,
        reason: TrackLifecycleReason,
    ) -> TrackLifecycleEvent:
        return TrackLifecycleEvent(
            run_id=self.run_id,
            track_id=track_id,
            event_frame_index=frame_context.frame_index,
            event_timestamp_s=frame_context.timestamp_s,
            previous_state=previous_state,
            new_state=new_state,
            reason=reason,
        )


__all__ = ["TrackLifecycle", "TrackLifecycleManager"]
