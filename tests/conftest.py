"""Shared pytest fixtures for validated configuration inputs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml


def valid_scene_data() -> dict[str, Any]:
    """Return a complete minimal scene configuration."""
    return {
        "scene_id": "example_scene",
        "coordinate_system": "pixel",
        "approaches": [
            {
                "id": "northbound",
                "entry_zone": "north_entry",
                "exit_zones": ["south_exit"],
            }
        ],
        "lanes": [
            {
                "id": "northbound_lane_1",
                "approach_id": "northbound",
                "polygon": [[10, 10], [50, 10], [50, 100], [10, 100]],
            }
        ],
        "gates": [
            {
                "id": "northbound_stopline",
                "approach_id": "northbound",
                "start": [10, 80],
                "end": [50, 80],
                "allowed_direction": "entry_to_exit",
            }
        ],
        "zones": [
            {
                "id": "north_entry",
                "polygon": [[10, 10], [50, 10], [50, 40], [10, 40]],
            },
            {
                "id": "south_exit",
                "polygon": [[10, 70], [50, 70], [50, 100], [10, 100]],
            },
        ],
    }


def valid_cv_data() -> dict[str, Any]:
    """Return a complete minimal computer-vision configuration."""
    return {
        "cv_config_id": "example_cv",
        "detector": {
            "type": "yolo",
            "model": "yolo-placeholder.pt",
            "confidence_threshold": 0.35,
            "iou_threshold": 0.45,
            "device": "cpu",
        },
        "tracker": {
            "type": "bytetrack",
            "track_high_threshold": 0.5,
            "track_low_threshold": 0.1,
            "match_threshold": 0.8,
            "track_buffer_frames": 30,
        },
        "classes": {
            "source_mapping": {
                "car": "car",
                "truck": "truck",
            }
        },
    }


def valid_engineering_data() -> dict[str, Any]:
    """Return a complete minimal engineering configuration."""
    return {
        "engineering_config_id": "example_engineering",
        "methodology": {"name": "placeholder_methodology", "version": "not-applied"},
        "junction": {
            "signalized": True,
            "lost_time_per_cycle_s": 12.0,
            "existing_cycle_s": 90.0,
        },
        "approaches": {
            "northbound": {
                "lane_count": 1,
                "lane_width_m": 3.5,
                "grade_percent": 0.0,
            }
        },
        "assumptions": {
            "pedestrian_phase_included": True,
            "parking_interference": False,
            "local_calibration_available": False,
        },
    }


def write_yaml(path: Path, value: object) -> Path:
    """Write one YAML test input."""
    path.write_text(yaml.safe_dump(value, sort_keys=False), encoding="utf-8")
    return path


@pytest.fixture
def config_paths(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Create three valid YAML configuration files."""
    scene_path = write_yaml(tmp_path / "scene.yaml", valid_scene_data())
    cv_path = write_yaml(tmp_path / "cv.yaml", valid_cv_data())
    engineering_path = write_yaml(
        tmp_path / "engineering.yaml",
        valid_engineering_data(),
    )
    return scene_path, cv_path, engineering_path
