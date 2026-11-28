"""OpenCV rendering for configured scene geometry and Stage 4 context."""

from __future__ import annotations

import importlib
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import cv2

from traffic_junction.domain.enums import ZoneType
from traffic_junction.domain.models import SceneAssignment, TrajectoryPoint
from traffic_junction.scene.geometry import SceneGeometry

_APPROACH_COLOR = (210, 150, 40)
_LANE_COLOR = (40, 210, 210)
_GATE_COLOR = (220, 60, 220)
_ZONE_COLORS = {
    ZoneType.ENTRY: (40, 180, 40),
    ZoneType.JUNCTION: (160, 80, 180),
    ZoneType.EXIT: (180, 100, 20),
    ZoneType.EXCLUSION: (40, 40, 220),
    ZoneType.OTHER: (140, 140, 140),
    ZoneType.GENERAL: (140, 140, 140),
}
_numpy: Any = importlib.import_module("numpy")


@dataclass(frozen=True, slots=True)
class SceneOverlayOptions:
    """Layer and annotation choices for a static scene overlay."""

    show_approaches: bool = True
    show_lanes: bool = True
    show_zones: bool = True
    show_gates: bool = True
    show_directions: bool = True
    show_ids: bool = True
    show_vertices: bool = False
    show_coordinates: bool = False
    show_calibration_status: bool = True


class SceneOverlayRenderer:
    """Draw static geometry before dynamic track labels."""

    def __init__(
        self,
        geometry: SceneGeometry,
        options: SceneOverlayOptions | None = None,
    ) -> None:
        self.geometry = geometry
        self.options = options or SceneOverlayOptions()

    def draw_static(self, frame: object) -> None:
        """Draw selected layers in the documented calibration order."""

        image = frame
        options = self.options

        # 1. source frame is supplied by the caller.
        # 2. approaches.
        if options.show_approaches:
            for approach in self.geometry.approaches:
                if approach.points:
                    _draw_polygon_outline(image, approach.points, _APPROACH_COLOR)
        # 3. lanes.
        if options.show_lanes:
            for lane in self.geometry.lanes:
                _draw_polygon_outline(image, lane.points, _LANE_COLOR)
        # 4. translucent zones.
        if options.show_zones:
            tint = image.copy()  # type: ignore[attr-defined]
            for zone in self.geometry.zones:
                cv2.fillPoly(tint, [_points(zone.points)], _ZONE_COLORS[zone.zone_type])
            cv2.addWeighted(tint, 0.12, image, 0.88, 0, image)
            for zone in self.geometry.zones:
                _draw_polygon_outline(
                    image,
                    zone.points,
                    _ZONE_COLORS[zone.zone_type],
                )
        # 5. gates.
        if options.show_gates:
            for gate in self.geometry.gates:
                cv2.line(
                    image,
                    _rounded(gate.p1),
                    _rounded(gate.p2),
                    _GATE_COLOR,
                    2,
                )
        # 6. toward-junction vectors and gate direction.
        if options.show_directions and options.show_approaches:
            for approach in self.geometry.approaches:
                if approach.direction_vector is None or not approach.points:
                    continue
                centroid = _centroid(approach.points)
                vector = _normalized_arrow(approach.direction_vector, length=28)
                endpoint = (
                    round(centroid[0] + vector[0]),
                    round(centroid[1] + vector[1]),
                )
                cv2.arrowedLine(
                    image,
                    _rounded(centroid),
                    endpoint,
                    _APPROACH_COLOR,
                    2,
                    cv2.LINE_AA,
                    tipLength=0.25,
                )
        if options.show_directions and options.show_gates:
            for gate in self.geometry.gates:
                p1 = _rounded(gate.p1)
                p2 = _rounded(gate.p2)
                cv2.arrowedLine(
                    image,
                    p1,
                    p2,
                    _GATE_COLOR,
                    2,
                    cv2.LINE_AA,
                    tipLength=0.18,
                )
        # 7. IDs.
        if options.show_ids:
            if options.show_approaches:
                for approach in self.geometry.approaches:
                    if approach.points:
                        _draw_label(
                            image,
                            approach.points[0],
                            approach.id,
                            _APPROACH_COLOR,
                        )
            if options.show_lanes:
                for lane in self.geometry.lanes:
                    _draw_label(image, lane.points[0], lane.id, _LANE_COLOR)
            if options.show_zones:
                for zone in self.geometry.zones:
                    _draw_label(
                        image,
                        zone.points[0],
                        zone.id,
                        _ZONE_COLORS[zone.zone_type],
                    )
            if options.show_gates:
                for gate in self.geometry.gates:
                    _draw_label(image, gate.p1, gate.id, _GATE_COLOR)
        # 8. optional vertex indices and coordinates.
        if options.show_vertices or options.show_coordinates:
            if options.show_approaches:
                for approach in self.geometry.approaches:
                    _draw_vertices(
                        image,
                        approach.points,
                        _APPROACH_COLOR,
                        self.geometry,
                        options,
                    )
            if options.show_lanes:
                for lane in self.geometry.lanes:
                    _draw_vertices(image, lane.points, _LANE_COLOR, self.geometry, options)
            if options.show_zones:
                for zone in self.geometry.zones:
                    _draw_vertices(
                        image,
                        zone.points,
                        _ZONE_COLORS[zone.zone_type],
                        self.geometry,
                        options,
                    )
            if options.show_gates:
                for gate in self.geometry.gates:
                    _draw_vertices(
                        image,
                        (gate.p1, gate.p2),
                        _GATE_COLOR,
                        self.geometry,
                        options,
                    )
        if options.show_calibration_status:
            calibration = self.geometry.configuration.calibration
            status = (
                calibration.status.value.upper()
                if calibration is not None
                else "UNSPECIFIED"
            )
            cv2.putText(
                image,
                f"CALIBRATION: {status}",
                (8, 22),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.62,
                (255, 255, 255),
                2,
                cv2.LINE_AA,
            )

    def label_suffixes(
        self,
        assignments: Sequence[SceneAssignment],
        trajectories: Sequence[TrajectoryPoint],
    ) -> Mapping[str, str]:
        """Build concise, deterministic assignment/direction label suffixes."""

        assignment_by_track = {item.track_id: item for item in assignments}
        trajectory_by_track = {item.track_id: item for item in trajectories}
        labels: dict[str, str] = {}
        for track_id, assignment in assignment_by_track.items():
            parts = [assignment.assignment_status.value]
            if assignment.approach_id is not None:
                parts.append(assignment.approach_id)
            if assignment.lane_id is not None:
                parts.append(assignment.lane_id)
            trajectory = trajectory_by_track.get(track_id)
            if trajectory is not None:
                parts.append(trajectory.travel_direction.value)
            labels[track_id] = " | ".join(parts)
        return labels


def _draw_polygon_outline(
    frame: object,
    points: Sequence[tuple[float, float]],
    color: tuple[int, int, int],
) -> None:
    converted = _points(points)
    cv2.polylines(frame, [converted], True, color, 1, cv2.LINE_AA)


def _draw_label(
    frame: object,
    point: tuple[float, float],
    label: str,
    color: tuple[int, int, int],
) -> None:
    cv2.putText(
        frame,
        label,
        _rounded(point),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.34,
        color,
        1,
        cv2.LINE_AA,
    )


def _draw_vertices(
    frame: object,
    points: Sequence[tuple[float, float]],
    color: tuple[int, int, int],
    geometry: SceneGeometry,
    options: SceneOverlayOptions,
) -> None:
    for index, point in enumerate(points):
        location = _rounded(point)
        cv2.rectangle(
            frame,
            (location[0] - 2, location[1] - 2),
            (location[0] + 2, location[1] + 2),
            color,
            -1,
        )
        parts: list[str] = []
        if options.show_vertices:
            parts.append(str(index))
        if options.show_coordinates:
            x, y = _display_coordinate(point, geometry)
            parts.append(f"({x:.3f},{y:.3f})")
        if parts:
            cv2.putText(
                frame,
                " ".join(parts),
                (location[0] + 4, location[1] - 4),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.3,
                color,
                1,
                cv2.LINE_AA,
            )


def _display_coordinate(
    point: tuple[float, float],
    geometry: SceneGeometry,
) -> tuple[float, float]:
    if geometry.configuration.coordinate_system.value == "normalized_image":
        return (point[0] / geometry.width_px, point[1] / geometry.height_px)
    return point


def _rounded(point: tuple[float, float]) -> tuple[int, int]:
    return (round(point[0]), round(point[1]))


def _points(points: Sequence[tuple[float, float]]) -> Any:
    return _numpy.asarray(
        [(round(x), round(y)) for x, y in points],
        dtype=_numpy.int32,
    )


def _centroid(points: Sequence[tuple[float, float]]) -> tuple[float, float]:
    return (
        sum(point[0] for point in points) / len(points),
        sum(point[1] for point in points) / len(points),
    )


def _normalized_arrow(
    vector: tuple[float, float],
    *,
    length: float,
) -> tuple[float, float]:
    magnitude = math.hypot(*vector)
    return (vector[0] * length / magnitude, vector[1] * length / magnitude)


__all__ = ["SceneOverlayOptions", "SceneOverlayRenderer"]
