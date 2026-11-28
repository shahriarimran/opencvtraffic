"""Tests for pure representative-point geometry."""

from __future__ import annotations

import pytest

from traffic_junction.domain.models import BoundingBox
from traffic_junction.tracking.geometry import bottom_center


@pytest.mark.parametrize(
    ("bbox", "expected"),
    [
        (BoundingBox(x1=10, y1=20, x2=30, y2=50), (20.0, 50.0)),
        (BoundingBox(x1=0.5, y1=1.25, x2=4.0, y2=9.75), (2.25, 9.75)),
        (BoundingBox(x1=0, y1=0, x2=1920, y2=1080), (960.0, 1080.0)),
    ],
)
def test_bottom_center(
    bbox: BoundingBox,
    expected: tuple[float, float],
) -> None:
    assert bottom_center(bbox) == expected
