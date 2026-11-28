"""Pure geometry helpers for canonical tracking."""

from __future__ import annotations

from traffic_junction.domain.models import BoundingBox


def bottom_center(bbox: BoundingBox) -> tuple[float, float]:
    """Return the bottom-centre representative point in pixel coordinates."""

    return ((bbox.x1 + bbox.x2) / 2.0, bbox.y2)


__all__ = ["bottom_center"]
