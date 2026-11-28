"""Shapely-backed scene compilation and deterministic gate geometry."""

from __future__ import annotations

import math
from dataclasses import dataclass

from shapely.geometry import Point, Polygon

from traffic_junction.config.models import (
    Coordinate,
    SceneConfiguration,
)
from traffic_junction.domain.enums import (
    CalibrationStatus,
    CoordinateSystem,
    GateSide,
    ZoneType,
)
from traffic_junction.domain.exceptions import (
    SceneConfigurationError,
    SceneProcessingError,
)
from traffic_junction.domain.models import TrackObservation
from traffic_junction.tracking.geometry import bottom_center


@dataclass(frozen=True, slots=True)
class CompiledApproach:
    """Pixel-space approach polygon and direction metadata."""

    id: str
    polygon: Polygon | None
    points: tuple[tuple[float, float], ...]
    priority: int
    direction_vector: tuple[float, float] | None

    @property
    def area(self) -> float:
        return float(self.polygon.area) if self.polygon is not None else math.inf


@dataclass(frozen=True, slots=True)
class CompiledLane:
    """Pixel-space lane polygon."""

    id: str
    approach_id: str
    polygon: Polygon
    points: tuple[tuple[float, float], ...]
    priority: int

    @property
    def area(self) -> float:
        return float(self.polygon.area)


@dataclass(frozen=True, slots=True)
class CompiledZone:
    """Pixel-space semantic zone polygon."""

    id: str
    polygon: Polygon
    points: tuple[tuple[float, float], ...]
    zone_type: ZoneType
    approach_id: str | None
    priority: int

    @property
    def area(self) -> float:
        return float(self.polygon.area)


@dataclass(frozen=True, slots=True)
class CompiledGate:
    """Pixel-space directed gate segment."""

    id: str
    approach_id: str | None
    lane_ids: tuple[str, ...]
    p1: tuple[float, float]
    p2: tuple[float, float]
    proximity_buffer_px: float


@dataclass(frozen=True, slots=True)
class GateMeasurement:
    """Pure geometric diagnostics for one point and directed segment."""

    signed_distance_px: float
    projection_fraction: float
    within_segment_extent: bool
    within_proximity_buffer: bool
    side: GateSide


class SceneGeometry:
    """Compile validated scene coordinates into Shapely pixel geometry."""

    def __init__(
        self,
        configuration: SceneConfiguration,
        *,
        width_px: int,
        height_px: int,
    ) -> None:
        if width_px <= 0 or height_px <= 0:
            raise SceneConfigurationError("Video dimensions must be positive.")
        if configuration.coordinate_system is CoordinateSystem.WORLD:
            raise SceneConfigurationError(
                "World-coordinate scene processing is not implemented in Stage 4."
            )
        reference = configuration.reference_frame
        if (
            reference is not None
            and (reference.width_px != width_px or reference.height_px != height_px)
        ):
            raise SceneConfigurationError(
                "Scene reference dimensions "
                f"{reference.width_px} x {reference.height_px} do not match video "
                f"dimensions {width_px} x {height_px}."
            )

        self.configuration = configuration
        self.width_px = width_px
        self.height_px = height_px
        self.boundary_tolerance_px = configuration.geometry.boundary_tolerance_px
        self.warnings: list[str] = []
        if reference is None:
            self.warnings.append(
                (
                    "Pixel scene has no reference_frame; geometry was interpreted "
                    "against the current video dimensions."
                )
                if configuration.coordinate_system is CoordinateSystem.PIXEL
                else (
                    "Normalized scene has no reference_frame; video dimension "
                    "compatibility cannot be confirmed."
                )
            )
        if configuration.calibration is None:
            self.warnings.append(
                "Scene has no calibration metadata; calibration maturity is unspecified."
            )
        elif configuration.calibration.status is CalibrationStatus.PLACEHOLDER:
            self.warnings.append(
                "Calibration status is PLACEHOLDER; geometry is theoretical."
            )
        elif configuration.calibration.status is CalibrationStatus.DRAFT:
            self.warnings.append(
                "Calibration status is DRAFT; geometry requires manual review."
            )
        self.approaches = tuple(
            CompiledApproach(
                id=item.id,
                polygon=(
                    self._polygon(item.polygon, f"approach {item.id}")
                    if item.polygon is not None
                    else None
                ),
                points=(
                    tuple(self.to_pixel(point) for point in item.polygon)
                    if item.polygon is not None
                    else ()
                ),
                priority=item.priority,
                direction_vector=(
                    self.vector_to_pixel(item.direction_vector)
                    if item.direction_vector is not None
                    else None
                ),
            )
            for item in configuration.approaches
        )
        self.lanes = tuple(
            CompiledLane(
                id=item.id,
                approach_id=item.approach_id,
                polygon=self._polygon(item.polygon, f"lane {item.id}"),
                points=tuple(self.to_pixel(point) for point in item.polygon),
                priority=item.priority,
            )
            for item in configuration.lanes
        )
        self.zones = tuple(
            CompiledZone(
                id=item.id,
                polygon=self._polygon(item.polygon, f"zone {item.id}"),
                points=tuple(self.to_pixel(point) for point in item.polygon),
                zone_type=item.zone_type,
                approach_id=item.approach_id,
                priority=item.priority,
            )
            for item in configuration.zones or []
        )
        self.gates = tuple(
            CompiledGate(
                id=item.id,
                approach_id=item.approach_id,
                lane_ids=tuple(item.lane_ids),
                p1=self.to_pixel(item.p1),
                p2=self.to_pixel(item.p2),
                proximity_buffer_px=item.proximity_buffer_px,
            )
            for item in configuration.gates
        )
        self._approach_by_id = {item.id: item for item in self.approaches}

    def to_pixel(self, coordinate: Coordinate) -> tuple[float, float]:
        """Convert one configured point to the source video's pixel frame."""

        x, y = coordinate
        if self.configuration.coordinate_system is CoordinateSystem.NORMALIZED_IMAGE:
            return (x * self.width_px, y * self.height_px)
        return (x, y)

    def vector_to_pixel(self, vector: Coordinate) -> tuple[float, float]:
        """Scale a configured direction vector into pixel-axis proportions."""

        x, y = vector
        if self.configuration.coordinate_system is CoordinateSystem.NORMALIZED_IMAGE:
            return (x * self.width_px, y * self.height_px)
        return (x, y)

    def covers(self, polygon: Polygon, point: Point) -> bool:
        """Use boundary-inclusive membership with an explicit pixel tolerance."""

        return bool(
            polygon.covers(point)
            or (
                self.boundary_tolerance_px > 0
                and polygon.distance(point) <= self.boundary_tolerance_px
            )
        )

    def point_for_observation(self, observation: TrackObservation) -> Point:
        """Validate the canonical representative-point contract."""

        expected_x, expected_y = bottom_center(observation.bbox)
        if not (
            math.isclose(
                observation.representative_x,
                expected_x,
                rel_tol=0,
                abs_tol=1e-6,
            )
            and math.isclose(
                observation.representative_y,
                expected_y,
                rel_tol=0,
                abs_tol=1e-6,
            )
        ):
            raise SceneProcessingError(
                f"Track {observation.track_id} representative point is not the "
                "canonical bottom-center of its bounding box."
            )
        return Point(observation.representative_x, observation.representative_y)

    def approach_direction(
        self,
        approach_id: str | None,
    ) -> tuple[float, float] | None:
        """Return the configured toward-junction vector for an approach."""

        if approach_id is None:
            return None
        approach = self._approach_by_id.get(approach_id)
        return approach.direction_vector if approach is not None else None

    def measure_gate(
        self,
        point: tuple[float, float],
        gate: CompiledGate,
    ) -> GateMeasurement:
        """Compute signed line distance and finite-segment projection."""

        x, y = point
        x1, y1 = gate.p1
        x2, y2 = gate.p2
        dx = x2 - x1
        dy = y2 - y1
        length_squared = (dx * dx) + (dy * dy)
        length = math.sqrt(length_squared)
        projection = (((x - x1) * dx) + ((y - y1) * dy)) / length_squared
        signed_distance = ((dx * (y - y1)) - (dy * (x - x1))) / length
        tolerance = self.boundary_tolerance_px
        if signed_distance > tolerance:
            side = GateSide.POSITIVE
        elif signed_distance < -tolerance:
            side = GateSide.NEGATIVE
        else:
            side = GateSide.ON_LINE
        within_extent = -1e-12 <= projection <= 1.0 + 1e-12
        return GateMeasurement(
            signed_distance_px=signed_distance,
            projection_fraction=projection,
            within_segment_extent=within_extent,
            within_proximity_buffer=(
                within_extent and abs(signed_distance) <= gate.proximity_buffer_px
            ),
            side=side,
        )

    def _polygon(self, points: list[Coordinate], label: str) -> Polygon:
        converted = [self.to_pixel(point) for point in points]
        polygon = Polygon(converted)
        if not polygon.is_valid or polygon.is_empty or polygon.area <= 0:
            raise SceneConfigurationError(
                f"Configured {label} does not form a valid non-empty polygon."
            )
        return polygon


__all__ = [
    "CompiledApproach",
    "CompiledGate",
    "CompiledLane",
    "CompiledZone",
    "GateMeasurement",
    "SceneGeometry",
]
