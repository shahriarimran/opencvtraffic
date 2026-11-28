"""Tracker boundary for canonical multi-object tracking."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from traffic_junction.domain.models import (
    Detection,
    FrameContext,
    TrackObservation,
)


class Tracker(Protocol):
    """Associate detector observations across video frames."""

    def update(
        self,
        detections: Sequence[Detection],
        frame_context: FrameContext,
    ) -> list[TrackObservation]:
        """Update tracking state for one frame."""

    def reset(self) -> None:
        """Clear all backend state before a new analysis run."""


__all__ = ["Tracker"]
