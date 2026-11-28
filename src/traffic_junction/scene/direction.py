"""Approach-relative direction classification for pixel trajectories."""

from __future__ import annotations

import math

from traffic_junction.domain.enums import TravelDirection


def heading_degrees(velocity_x: float, velocity_y: float) -> float:
    """Return image-axis heading where zero points right and 90 points down."""

    return math.degrees(math.atan2(velocity_y, velocity_x)) % 360.0


def classify_direction(
    velocity: tuple[float, float],
    approach_vector: tuple[float, float] | None,
    *,
    cosine_threshold: float,
) -> tuple[TravelDirection, bool, str]:
    """Classify velocity relative to an approach's toward-junction vector."""

    if approach_vector is None:
        return (
            TravelDirection.UNKNOWN,
            False,
            "missing_approach_direction_vector",
        )
    velocity_norm = math.hypot(*velocity)
    approach_norm = math.hypot(*approach_vector)
    if velocity_norm == 0 or approach_norm == 0:
        return (TravelDirection.UNKNOWN, False, "zero_direction_vector")
    cosine = (
        (velocity[0] * approach_vector[0]) + (velocity[1] * approach_vector[1])
    ) / (velocity_norm * approach_norm)
    if cosine >= cosine_threshold:
        return (TravelDirection.TOWARD_JUNCTION, True, "approach_vector_alignment")
    if cosine <= -cosine_threshold:
        return (TravelDirection.AWAY_FROM_JUNCTION, True, "approach_vector_opposition")
    return (TravelDirection.CROSSWISE, True, "approach_vector_crosswise")


__all__ = ["classify_direction", "heading_degrees"]
