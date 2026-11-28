"""Pure finite-segment crossing geometry for Stage 5."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SegmentIntersection:
    """Intersection parameters on a trajectory segment and gate segment."""

    intersects: bool
    collinear: bool
    trajectory_fraction: float | None
    gate_projection_fraction: float | None
    x: float | None
    y: float | None


def finite_segment_intersection(
    trajectory_start: tuple[float, float],
    trajectory_end: tuple[float, float],
    gate_start: tuple[float, float],
    gate_end: tuple[float, float],
    *,
    projection_tolerance: float = 0.0,
) -> SegmentIntersection:
    """Return a deterministic finite-segment intersection.

    Collinear motion along a gate and zero-length segments are deliberately
    rejected because they do not establish a unique crossing.
    """

    px, py = trajectory_start
    rx = trajectory_end[0] - px
    ry = trajectory_end[1] - py
    qx, qy = gate_start
    sx = gate_end[0] - qx
    sy = gate_end[1] - qy
    if math.isclose(rx * rx + ry * ry, 0.0, abs_tol=1e-12):
        return SegmentIntersection(False, False, None, None, None, None)
    if math.isclose(sx * sx + sy * sy, 0.0, abs_tol=1e-12):
        return SegmentIntersection(False, False, None, None, None, None)
    cross_rs = (rx * sy) - (ry * sx)
    qmpx = qx - px
    qmpy = qy - py
    cross_qmp_r = (qmpx * ry) - (qmpy * rx)
    if math.isclose(cross_rs, 0.0, abs_tol=1e-12):
        return SegmentIntersection(
            False,
            math.isclose(cross_qmp_r, 0.0, abs_tol=1e-12),
            None,
            None,
            None,
            None,
        )
    trajectory_fraction = ((qmpx * sy) - (qmpy * sx)) / cross_rs
    gate_projection = ((qmpx * ry) - (qmpy * rx)) / cross_rs
    tolerance = max(0.0, projection_tolerance)
    intersects = (
        -tolerance <= trajectory_fraction <= 1.0 + tolerance
        and -tolerance <= gate_projection <= 1.0 + tolerance
    )
    if not intersects:
        return SegmentIntersection(
            False,
            False,
            trajectory_fraction,
            gate_projection,
            None,
            None,
        )
    return SegmentIntersection(
        True,
        False,
        trajectory_fraction,
        gate_projection,
        px + (trajectory_fraction * rx),
        py + (trajectory_fraction * ry),
    )


def signed_distance_interpolation(
    previous_distance: float,
    current_distance: float,
) -> float | None:
    """Interpolate the zero crossing between two signed distances."""

    denominator = previous_distance - current_distance
    if not math.isfinite(denominator) or math.isclose(
        denominator, 0.0, abs_tol=1e-12
    ):
        return None
    fraction = previous_distance / denominator
    if not math.isfinite(fraction) or fraction < 0.0 or fraction > 1.0:
        return None
    return fraction


__all__ = [
    "SegmentIntersection",
    "finite_segment_intersection",
    "signed_distance_interpolation",
]
