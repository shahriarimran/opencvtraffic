"""Single-frame scene preview generation for manual geometry QA."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2

from traffic_junction.config.loader import load_scene_configuration
from traffic_junction.reporting.frame_export import publish_png, read_requested_frame
from traffic_junction.reporting.scene_overlay import (
    SceneOverlayOptions,
    SceneOverlayRenderer,
)
from traffic_junction.scene.geometry import SceneGeometry


@dataclass(frozen=True, slots=True)
class ScenePreviewResult:
    """Facts from one successfully published scene preview."""

    output_path: Path
    frame_index: int
    timestamp_s: float
    width_px: int
    height_px: int
    warnings: tuple[str, ...]


def create_scene_preview(
    video_path: str | Path,
    scene_config_path: str | Path,
    output_path: str | Path,
    *,
    frame_index: int = 0,
    options: SceneOverlayOptions | None = None,
    no_geometry: bool = False,
    force: bool = False,
) -> ScenePreviewResult:
    """Decode only the requested frame and atomically publish an overlaid PNG."""

    decoded = read_requested_frame(video_path, frame_index)
    scene = load_scene_configuration(scene_config_path)
    rendered = decoded.image.copy()  # type: ignore[attr-defined]
    warnings: tuple[str, ...] = ()
    if not no_geometry:
        geometry = SceneGeometry(
            scene,
            width_px=decoded.width_px,
            height_px=decoded.height_px,
        )
        SceneOverlayRenderer(geometry, options).draw_static(rendered)
        cv2.putText(
            rendered,
            f"scene preview | frame {frame_index}",
            (8, max(18, decoded.height_px - 8)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )
        warnings = tuple(geometry.warnings)
    output = publish_png(output_path, rendered, force=force)
    return ScenePreviewResult(
        output_path=output,
        frame_index=frame_index,
        timestamp_s=decoded.timestamp_s,
        width_px=decoded.width_px,
        height_px=decoded.height_px,
        warnings=warnings,
    )


__all__ = ["ScenePreviewResult", "create_scene_preview"]
