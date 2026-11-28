"""Scene calibration initialization, compatibility, and readiness checks."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from traffic_junction.config.models import (
    CalibrationConfiguration,
    ReferenceFrameConfiguration,
    SceneConfiguration,
    SceneGeometryConfiguration,
    TrajectoryConfiguration,
)
from traffic_junction.domain.enums import CalibrationStatus, CoordinateSystem, ZoneType
from traffic_junction.domain.exceptions import ConfigurationError
from traffic_junction.domain.models import VideoMetadata
from traffic_junction.scene.geometry import SceneGeometry
from traffic_junction.storage.file_output import publish_text
from traffic_junction.video_io.probe import probe_video


@dataclass(frozen=True, slots=True)
class SceneValidationReport:
    """Independent results for schema, video compatibility, and readiness."""

    schema_valid: bool
    video_compatible: bool
    analysis_ready: bool
    calibration_status: CalibrationStatus | None
    compatibility_errors: tuple[str, ...]
    readiness_issues: tuple[str, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SceneInitializationResult:
    """Provenance returned after publishing an editable scene draft."""

    output_path: Path
    scene: SceneConfiguration
    video_metadata: VideoMetadata


def validate_scene_for_video(
    scene: SceneConfiguration,
    video_metadata: VideoMetadata,
) -> SceneValidationReport:
    """Validate geometry compilation, video identity, and analysis readiness."""

    compatibility_errors: list[str] = []
    readiness_issues: list[str] = []
    warnings: list[str] = []
    calibration = scene.calibration
    status = calibration.status if calibration is not None else None

    if scene.coordinate_system is CoordinateSystem.WORLD:
        compatibility_errors.append(
            "World-coordinate scene processing is not implemented."
        )
    reference = scene.reference_frame
    if reference is None:
        warnings.append(
            "Scene has no reference_frame; video dimension compatibility cannot "
            "be confirmed."
        )
    elif (
        reference.width_px != video_metadata.width_px
        or reference.height_px != video_metadata.height_px
    ):
        compatibility_errors.append(
            "Scene reference dimensions "
            f"{reference.width_px} x {reference.height_px} do not match video "
            f"dimensions {video_metadata.width_px} x {video_metadata.height_px}."
        )

    if calibration is None:
        warnings.append(
            "Scene has no calibration metadata; legacy compatibility is active "
            "and calibration maturity is unspecified."
        )
    else:
        if (
            calibration.source_video_name is not None
            and calibration.source_video_name != Path(video_metadata.source_path).name
        ):
            warnings.append(
                "Calibration source video name "
                f"{calibration.source_video_name!r} differs from "
                f"{Path(video_metadata.source_path).name!r}."
            )
        if (
            calibration.source_video_sha256 is not None
            and calibration.source_video_sha256 != video_metadata.checksum_sha256
        ):
            compatibility_errors.append(
                "Calibration source checksum does not match the selected video."
            )
        if (
            calibration.source_frame_index is not None
            and calibration.source_frame_index >= video_metadata.frame_count
        ):
            compatibility_errors.append(
                f"Calibration source frame {calibration.source_frame_index} is "
                f"outside video range 0..{video_metadata.frame_count - 1}."
            )
        if status is CalibrationStatus.PLACEHOLDER:
            warnings.append(
                "Calibration status is PLACEHOLDER; geometry is theoretical and "
                "must not be used for full analysis."
            )
        elif status is CalibrationStatus.DRAFT:
            warnings.append(
                "Calibration status is DRAFT; preview and reprocessing are allowed, "
                "but full analysis results require manual review."
            )

    if not scene.approaches:
        readiness_issues.append("At least one approach is required.")
    if not scene.lanes:
        if not (
            scene.approach_only_mode
            and scene.approaches
            and all(item.polygon is not None for item in scene.approaches)
        ):
            readiness_issues.append(
                "At least one lane is required unless approach_only_mode is enabled "
                "with polygonal approaches."
            )
    zones = scene.zones or []
    if not any(item.zone_type is ZoneType.ENTRY for item in zones):
        readiness_issues.append("At least one entry zone is required.")
    if not any(item.zone_type is ZoneType.JUNCTION for item in zones):
        readiness_issues.append("At least one junction zone is required.")
    if not any(item.zone_type is ZoneType.EXIT for item in zones):
        readiness_issues.append("At least one exit zone is required.")
    if not scene.gates:
        readiness_issues.append("At least one gate is required.")
    if status is CalibrationStatus.PLACEHOLDER:
        readiness_issues.append("Placeholder calibration is not analysis-ready.")

    if not compatibility_errors:
        try:
            SceneGeometry(
                scene,
                width_px=video_metadata.width_px,
                height_px=video_metadata.height_px,
            )
        except ConfigurationError as exc:
            compatibility_errors.append(str(exc))

    return SceneValidationReport(
        schema_valid=True,
        video_compatible=not compatibility_errors,
        analysis_ready=not readiness_issues,
        calibration_status=status,
        compatibility_errors=tuple(compatibility_errors),
        readiness_issues=tuple(readiness_issues),
        warnings=tuple(_deduplicate(warnings)),
    )


def require_analysis_ready(
    scene: SceneConfiguration,
    video_metadata: VideoMetadata,
) -> SceneValidationReport:
    """Reject incompatible or calibration-aware scenes that are not ready."""

    report = validate_scene_for_video(scene, video_metadata)
    if not report.video_compatible:
        raise ConfigurationError(
            "Scene is not compatible with the selected video: "
            + "; ".join(report.compatibility_errors)
        )
    # Older scene files remain valid Stage 0–4 inputs. New calibration-aware
    # files must explicitly satisfy the stricter Stage 4.5 readiness contract.
    if scene.calibration is not None and not report.analysis_ready:
        raise ConfigurationError(
            "Scene is schema-valid but not analysis-ready: "
            + "; ".join(report.readiness_issues)
        )
    return report


def initialize_scene_configuration(
    video_path: str | Path,
    output_path: str | Path,
    *,
    coordinate_system: CoordinateSystem = CoordinateSystem.NORMALIZED_IMAGE,
    frame_index: int = 0,
    status: CalibrationStatus = CalibrationStatus.DRAFT,
    force: bool = False,
    scene_id: str | None = None,
) -> SceneInitializationResult:
    """Probe a video and atomically publish an empty, schema-valid scene YAML."""

    if coordinate_system not in {
        CoordinateSystem.NORMALIZED_IMAGE,
        CoordinateSystem.PIXEL,
    }:
        raise ConfigurationError(
            "scene-init supports only normalized_image and pixel coordinates."
        )
    if isinstance(frame_index, bool) or not isinstance(frame_index, int):
        raise ConfigurationError("Scene source frame index must be a non-negative integer.")
    metadata = probe_video(video_path)
    if frame_index < 0 or frame_index >= metadata.frame_count:
        raise ConfigurationError(
            f"Scene source frame {frame_index} is outside video range "
            f"0..{metadata.frame_count - 1}."
        )
    output = Path(output_path)
    if output.suffix.lower() not in {".yaml", ".yml"}:
        raise ConfigurationError("Scene output must use the .yaml or .yml extension.")

    video_name = Path(metadata.source_path).name
    reference_image = f"{Path(video_name).stem}_frame_{frame_index}.png"
    scene = SceneConfiguration(
        scene_id=scene_id or Path(video_name).stem,
        coordinate_system=coordinate_system,
        reference_frame=ReferenceFrameConfiguration(
            width_px=metadata.width_px,
            height_px=metadata.height_px,
        ),
        calibration=CalibrationConfiguration(
            status=status,
            source_video_name=video_name,
            source_video_sha256=metadata.checksum_sha256,
            source_frame_index=frame_index,
            reference_image=reference_image,
            notes=[
                "Populate geometry using the exported reference frame.",
                "Do not promote calibration status without explicit manual review.",
            ],
        ),
        geometry=SceneGeometryConfiguration(boundary_tolerance_px=2.0),
        trajectory=TrajectoryConfiguration(
            history_length=20,
            direction_window=7,
            maximum_gap_frames=10,
            minimum_displacement_px=4.0,
            direction_cosine_threshold=0.5,
        ),
        approaches=[],
        lanes=[],
        zones=[],
        gates=[],
    )
    serialized = (
        "# Editable calibration draft generated from video metadata.\n"
        "# No road geometry was inferred. Populate arrays against the exported frame.\n"
        "# Image origin is top-left; x increases rightward and y increases downward.\n"
        + yaml.safe_dump(
            scene.model_dump(mode="json", exclude_none=False),
            allow_unicode=True,
            sort_keys=False,
        )
    )
    publish_text(output, serialized, force=force)
    return SceneInitializationResult(output, scene, metadata)


def _deduplicate(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


__all__ = [
    "SceneInitializationResult",
    "SceneValidationReport",
    "initialize_scene_configuration",
    "require_analysis_ready",
    "validate_scene_for_video",
]
