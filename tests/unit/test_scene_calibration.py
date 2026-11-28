"""Deterministic tests for the Stage 4.5 calibration workflow."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest
import yaml
from pydantic import ValidationError

from traffic_junction.config.loader import load_scene_configuration
from traffic_junction.config.models import SceneConfiguration
from traffic_junction.domain.enums import CalibrationStatus, CoordinateSystem
from traffic_junction.domain.exceptions import (
    ArtifactStorageError,
    ConfigurationError,
    ReportingError,
)
from traffic_junction.domain.models import VideoMetadata
from traffic_junction.reporting.frame_export import export_scene_frame
from traffic_junction.reporting.scene_overlay import SceneOverlayOptions
from traffic_junction.reporting.scene_preview import create_scene_preview
from traffic_junction.scene.calibration import (
    initialize_scene_configuration,
    require_analysis_ready,
    validate_scene_for_video,
)
from traffic_junction.video_io.probe import probe_video


def _video(path: Path) -> Path:
    writer = cv2.VideoWriter(
        str(path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        10,
        (64, 48),
    )
    if not writer.isOpened():
        raise RuntimeError("OpenCV mp4v support is required for calibration tests.")
    try:
        writer.write(np.full((48, 64, 3), 20, dtype=np.uint8))
        writer.write(np.full((48, 64, 3), 80, dtype=np.uint8))
    finally:
        writer.release()
    return path


def _empty_scene_data(
    metadata: VideoMetadata,
    *,
    status: str = "draft",
) -> dict[str, Any]:
    width = metadata.width_px
    height = metadata.height_px
    checksum = metadata.checksum_sha256
    source_path = Path(metadata.source_path)
    return {
        "scene_id": "calibration_test",
        "coordinate_system": "normalized_image",
        "reference_frame": {"width_px": width, "height_px": height},
        "calibration": {
            "status": status,
            "source_video_name": source_path.name,
            "source_video_sha256": checksum,
            "source_frame_index": 0,
            "notes": ["manual review pending"],
        },
        "approaches": [],
        "lanes": [],
        "zones": [],
        "gates": [],
    }


def _ready_scene_data(
    metadata: VideoMetadata,
    *,
    status: str = "calibrated",
) -> dict[str, Any]:
    data = _empty_scene_data(metadata, status=status)
    data["approaches"] = [
        {
            "id": "north",
            "polygon": [[0.1, 0.0], [0.4, 0.0], [0.4, 0.8], [0.1, 0.8]],
            "toward_junction_vector": [0.0, 1.0],
        }
    ]
    data["lanes"] = [
        {
            "id": "north_lane",
            "approach_id": "north",
            "polygon": [[0.1, 0.0], [0.4, 0.0], [0.4, 0.8], [0.1, 0.8]],
        }
    ]
    data["zones"] = [
        {
            "id": "entry",
            "zone_type": "entry",
            "approach_id": "north",
            "polygon": [[0.1, 0.0], [0.4, 0.0], [0.4, 0.2], [0.1, 0.2]],
        },
        {
            "id": "junction",
            "zone_type": "junction",
            "polygon": [[0.1, 0.2], [0.4, 0.2], [0.4, 0.5], [0.1, 0.5]],
        },
        {
            "id": "exit",
            "zone_type": "exit",
            "approach_id": "north",
            "polygon": [[0.1, 0.5], [0.4, 0.5], [0.4, 0.8], [0.1, 0.8]],
        },
    ]
    data["gates"] = [
        {
            "id": "stopline",
            "approach_id": "north",
            "lane_ids": ["north_lane"],
            "p1": [0.1, 0.45],
            "p2": [0.4, 0.45],
        }
    ]
    return data


@pytest.mark.parametrize(
    "status",
    ["placeholder", "draft", "calibrated", "validated"],
)
def test_all_explicit_calibration_statuses_are_supported(status: str) -> None:
    notes = ["trajectory diagnostics reviewed"] if status == "validated" else []
    scene = SceneConfiguration.model_validate(
        {
            "scene_id": "status",
            "coordinate_system": "normalized_image",
            "calibration": {
                "status": status,
                "source_frame_index": (
                    0 if status in {"calibrated", "validated"} else None
                ),
                "notes": notes,
            },
        }
    )

    assert scene.calibration is not None
    assert scene.calibration.status.value == status


@pytest.mark.parametrize(
    "calibration",
    [
        {"status": "calibrated"},
        {"status": "validated", "source_frame_index": 0},
    ],
)
def test_calibrated_status_requirements_are_enforced(
    calibration: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        SceneConfiguration.model_validate(
            {
                "scene_id": "invalid_status",
                "coordinate_system": "normalized_image",
                "calibration": calibration,
            }
        )


def test_missing_calibration_metadata_remains_backward_compatible() -> None:
    scene = SceneConfiguration.model_validate(
        {"scene_id": "legacy", "coordinate_system": "pixel"}
    )
    assert scene.calibration is None


@pytest.mark.parametrize(
    "coordinate_system",
    [CoordinateSystem.NORMALIZED_IMAGE, CoordinateSystem.PIXEL],
)
def test_scene_init_records_video_provenance_and_empty_geometry(
    tmp_path: Path,
    coordinate_system: CoordinateSystem,
) -> None:
    video = _video(tmp_path / "source.mp4")
    output = tmp_path / f"{coordinate_system.value}.yaml"

    result = initialize_scene_configuration(
        video,
        output,
        coordinate_system=coordinate_system,
        frame_index=1,
    )
    loaded = load_scene_configuration(output)

    assert loaded.reference_frame is not None
    assert (loaded.reference_frame.width_px, loaded.reference_frame.height_px) == (
        64,
        48,
    )
    assert loaded.coordinate_system is coordinate_system
    assert loaded.approaches == loaded.lanes == loaded.gates == []
    assert loaded.zones == []
    assert loaded.calibration is not None
    assert loaded.calibration.status is CalibrationStatus.DRAFT
    assert loaded.calibration.source_video_sha256 == result.video_metadata.checksum_sha256
    assert loaded.calibration.source_frame_index == 1


def test_scene_init_refuses_collision_and_force_is_explicit(tmp_path: Path) -> None:
    video = _video(tmp_path / "source.mp4")
    output = tmp_path / "scene.yaml"
    output.write_text("keep", encoding="utf-8")

    with pytest.raises(ArtifactStorageError, match="will not be overwritten"):
        initialize_scene_configuration(video, output)
    assert output.read_text(encoding="utf-8") == "keep"

    initialize_scene_configuration(video, output, force=True)
    assert load_scene_configuration(output).scene_id == "source"


def test_clean_frame_export_range_collision_force_and_dimensions(
    tmp_path: Path,
) -> None:
    video = _video(tmp_path / "source.mp4")
    output = tmp_path / "frame.png"

    result = export_scene_frame(video, output, frame_index=1)
    image = cv2.imread(str(output))
    assert result.timestamp_s == pytest.approx(0.1)
    assert image is not None and image.shape == (48, 64, 3)
    with pytest.raises(ReportingError, match="will not be overwritten"):
        export_scene_frame(video, output)
    export_scene_frame(video, output, frame_index=0, force=True)
    with pytest.raises(ReportingError, match="outside video range"):
        export_scene_frame(video, tmp_path / "late.png", frame_index=2)


def test_clean_frame_writer_failure_is_project_owned(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _video(tmp_path / "source.mp4")
    monkeypatch.setattr(cv2, "imwrite", lambda *_: False)
    with pytest.raises(ReportingError, match="could not encode"):
        export_scene_frame(video, tmp_path / "frame.png")


def test_scene_validation_separates_compatibility_and_readiness(
    tmp_path: Path,
) -> None:
    video = _video(tmp_path / "source.mp4")
    metadata = probe_video(video)
    draft = SceneConfiguration.model_validate(_empty_scene_data(metadata))

    report = validate_scene_for_video(draft, metadata)

    assert report.schema_valid
    assert report.video_compatible
    assert not report.analysis_ready
    assert len(report.readiness_issues) == 6
    assert any("DRAFT" in warning for warning in report.warnings)


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda data: data["reference_frame"].update(width_px=65), "dimensions"),
        (
            lambda data: data["calibration"].update(source_video_sha256="f" * 64),
            "checksum",
        ),
    ],
)
def test_scene_validation_detects_video_mismatch(
    tmp_path: Path,
    change: Any,
    expected: str,
) -> None:
    video = _video(tmp_path / "source.mp4")
    metadata = probe_video(video)
    data = _ready_scene_data(metadata)
    change(data)

    report = validate_scene_for_video(
        SceneConfiguration.model_validate(data),
        metadata,
    )

    assert not report.video_compatible
    assert expected in " ".join(report.compatibility_errors).lower()


@pytest.mark.parametrize(
    ("remove", "expected"),
    [
        ("entry", "entry zone"),
        ("junction", "junction zone"),
        ("exit", "exit zone"),
        ("gate", "gate"),
    ],
)
def test_scene_readiness_reports_missing_required_geometry(
    tmp_path: Path,
    remove: str,
    expected: str,
) -> None:
    video = _video(tmp_path / "source.mp4")
    metadata = probe_video(video)
    data = _ready_scene_data(metadata)
    if remove == "gate":
        data["gates"] = []
    else:
        data["zones"] = [
            zone for zone in data["zones"] if zone["zone_type"] != remove
        ]

    report = validate_scene_for_video(
        SceneConfiguration.model_validate(data),
        metadata,
    )

    assert not report.analysis_ready
    assert expected in " ".join(report.readiness_issues).lower()


def test_calibrated_complete_scene_is_analysis_ready(tmp_path: Path) -> None:
    metadata = probe_video(_video(tmp_path / "source.mp4"))
    report = validate_scene_for_video(
        SceneConfiguration.model_validate(_ready_scene_data(metadata)),
        metadata,
    )
    assert report.video_compatible and report.analysis_ready


def test_full_analysis_gate_rejects_empty_draft_and_placeholder(
    tmp_path: Path,
) -> None:
    metadata = probe_video(_video(tmp_path / "source.mp4"))
    empty = SceneConfiguration.model_validate(_empty_scene_data(metadata))
    placeholder = SceneConfiguration.model_validate(
        _ready_scene_data(metadata, status="placeholder")
    )
    ready = SceneConfiguration.model_validate(_ready_scene_data(metadata))

    with pytest.raises(ConfigurationError, match="not analysis-ready"):
        require_analysis_ready(empty, metadata)
    with pytest.raises(ConfigurationError, match="not analysis-ready"):
        require_analysis_ready(placeholder, metadata)
    assert require_analysis_ready(ready, metadata).analysis_ready


def test_preview_clean_mode_and_selected_layers(tmp_path: Path) -> None:
    video = _video(tmp_path / "source.mp4")
    metadata = probe_video(video)
    scene_path = tmp_path / "scene.yaml"
    scene_path.write_text(
        yaml.safe_dump(_ready_scene_data(metadata), sort_keys=False),
        encoding="utf-8",
    )
    clean = tmp_path / "clean.png"
    approach = tmp_path / "approach.png"
    create_scene_preview(video, scene_path, clean, no_geometry=True)
    create_scene_preview(
        video,
        scene_path,
        approach,
        options=SceneOverlayOptions(
            show_approaches=True,
            show_lanes=False,
            show_zones=False,
            show_gates=False,
            show_vertices=True,
            show_coordinates=True,
        ),
    )
    clean_image = cv2.imread(str(clean))
    approach_image = cv2.imread(str(approach))
    assert clean_image is not None and approach_image is not None
    assert np.any(clean_image != approach_image)


def test_four_leg_template_is_placeholder_without_forbidden_models() -> None:
    path = Path("configs/scenes/four_leg_normalized_template.yaml")
    text = path.read_text(encoding="utf-8")
    scene = load_scene_configuration(path)
    assert scene.calibration is not None
    assert scene.calibration.status is CalibrationStatus.PLACEHOLDER
    assert len(scene.approaches) == len(scene.lanes) == len(scene.gates) == 4
    for forbidden in (
        "conflict_points:",
        "collision_points:",
        "turning_movements:",
        "counts:",
        "pcu_factors:",
    ):
        assert forbidden not in text
