"""Detector boundary for the future computer-vision pipeline."""

from __future__ import annotations

from typing import Protocol

from traffic_junction.domain.models import Detection, FrameContext


class Detector(Protocol):
    """Convert a frame into detector-neutral vehicle observations."""

    def detect(
        self,
        frame: object,
        frame_context: FrameContext,
    ) -> list[Detection]:
        """Detect vehicles in one frame."""


__all__ = ["Detector"]
