"""Tests for the standalone single-frame scene preview workflow."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest
import yaml

from traffic_junction.cli.main import main
from traffic_junction.domain.exceptions import ReportingError
from traffic_junction.reporting.scene_preview import create_scene_preview


def _video(path: Path) -> Path:
    writer = cv2.VideoWriter(
        str(path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        10,
        (64, 48),
    )
    if not writer.isOpened():
        raise RuntimeError("OpenCV mp4v support is required for preview tests.")
    try:
        for value in (20, 40):
            writer.write(np.full((48, 64, 3), value, dtype=np.uint8))
    finally:
        writer.release()
    return path


def _scene(path: Path) -> Path:
    path.write_text(
        yaml.safe_dump(
            {
                "scene_id": "preview",
                "coordinate_system": "normalized_image",
                "approaches": [
                    {
                        "id": "a",
                        "polygon": [
                            [0.1, 0.1],
                            [0.9, 0.1],
                            [0.9, 0.9],
                            [0.1, 0.9],
                        ],
                        "direction_vector": [1, 0],
                    }
                ],
                "lanes": [
                    {
                        "id": "lane",
                        "approach_id": "a",
                        "polygon": [
                            [0.2, 0.2],
                            [0.4, 0.2],
                            [0.4, 0.8],
                            [0.2, 0.8],
                        ],
                    }
                ],
                "gates": [
                    {
                        "id": "gate",
                        "lane_ids": ["lane"],
                        "p1": [0.2, 0.5],
                        "p2": [0.4, 0.5],
                    }
                ],
                "zones": [
                    {
                        "id": "entry",
                        "zone_type": "entry",
                        "polygon": [
                            [0.2, 0.2],
                            [0.4, 0.2],
                            [0.4, 0.4],
                            [0.2, 0.4],
                        ],
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return path


def test_preview_reads_requested_frame_and_publishes_png(tmp_path: Path) -> None:
    video = _video(tmp_path / "source.mp4")
    scene = _scene(tmp_path / "scene.yaml")
    output = tmp_path / "preview.png"

    result = create_scene_preview(video, scene, output, frame_index=1)

    assert result.output_path == output
    assert result.frame_index == 1
    assert (result.width_px, result.height_px) == (64, 48)
    rendered = cv2.imread(str(output))
    assert rendered is not None
    assert rendered.shape == (48, 64, 3)
    assert np.any(rendered != 40)


def test_preview_rejects_invalid_frame_and_collision(tmp_path: Path) -> None:
    video = _video(tmp_path / "source.mp4")
    scene = _scene(tmp_path / "scene.yaml")

    with pytest.raises(ReportingError, match="outside video range"):
        create_scene_preview(video, scene, tmp_path / "late.png", frame_index=2)

    output = tmp_path / "existing.png"
    output.write_bytes(b"keep")
    with pytest.raises(ReportingError, match="will not be overwritten"):
        create_scene_preview(video, scene, output)
    assert output.read_bytes() == b"keep"


def test_scene_preview_cli_reports_output(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    video = _video(tmp_path / "source.mp4")
    scene = _scene(tmp_path / "scene.yaml")
    output = tmp_path / "preview.png"

    exit_code = main(
        [
            "scene-preview",
            "--video",
            str(video),
            "--scene",
            str(scene),
            "--frame-index",
            "1",
            "--output",
            str(output),
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 0
    assert captured.err == ""
    assert "Scene preview completed successfully" in captured.out
    assert f"Scene preview: {output}" in captured.out
