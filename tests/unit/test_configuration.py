"""Unit tests for YAML configuration validation."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.conftest import valid_cv_data, valid_scene_data, write_yaml
from traffic_junction.config.loader import load_resolved_configuration
from traffic_junction.domain.enums import CoordinateSystem
from traffic_junction.domain.exceptions import ConfigurationError


def test_loads_valid_resolved_configuration(
    config_paths: tuple[Path, Path, Path],
) -> None:
    resolved = load_resolved_configuration(*config_paths)

    assert resolved.scene.scene_id == "example_scene"
    assert resolved.scene.coordinate_system is CoordinateSystem.PIXEL
    assert resolved.computer_vision.cv_config_id == "example_cv"
    assert resolved.engineering.engineering_config_id == "example_engineering"


def test_repository_example_configurations_are_valid() -> None:
    resolved = load_resolved_configuration(
        Path("configs/scenes/example_scene.yaml"),
        Path("configs/cv/example_cv.yaml"),
        Path("configs/engineering/example_engineering.yaml"),
    )

    assert resolved.scene.scene_id == "example_four_way_junction"


def test_rejects_invalid_confidence_threshold(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    data = valid_cv_data()
    data["detector"]["confidence_threshold"] = 1.01
    invalid_path = write_yaml(tmp_path / "invalid_cv.yaml", data)

    with pytest.raises(ConfigurationError, match="confidence_threshold"):
        load_resolved_configuration(config_paths[0], invalid_path, config_paths[2])


@pytest.mark.parametrize("invalid_value", ["0.5", False])
def test_rejects_non_numeric_cv_threshold_scalars(
    invalid_value: object,
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    data = valid_cv_data()
    data["detector"]["iou_threshold"] = invalid_value
    invalid_path = write_yaml(tmp_path / "invalid_cv.yaml", data)

    with pytest.raises(ConfigurationError, match="numeric value"):
        load_resolved_configuration(config_paths[0], invalid_path, config_paths[2])


def test_rejects_incompatible_tracker_threshold_order(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    data = valid_cv_data()
    data["tracker"]["track_low_threshold"] = 0.5
    data["tracker"]["track_high_threshold"] = 0.5
    invalid_path = write_yaml(tmp_path / "invalid_tracker.yaml", data)

    with pytest.raises(ConfigurationError, match="lower than"):
        load_resolved_configuration(config_paths[0], invalid_path, config_paths[2])


@pytest.mark.parametrize(
    ("section", "unsupported_type", "expected"),
    [
        ("detector", "custom_detector", "supports only detector type"),
        ("tracker", "custom_tracker", "supports only tracker type"),
    ],
)
def test_rejects_unimplemented_cv_adapter_types_at_configuration_boundary(
    section: str,
    unsupported_type: str,
    expected: str,
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    data = valid_cv_data()
    data[section]["type"] = unsupported_type
    invalid_path = write_yaml(tmp_path / "unsupported_cv.yaml", data)

    with pytest.raises(ConfigurationError, match=expected):
        load_resolved_configuration(config_paths[0], invalid_path, config_paths[2])


def test_rejects_invalid_canonical_class_at_configuration_boundary(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    data = valid_cv_data()
    data["classes"]["source_mapping"]["car"] = "passenger_vehicle"
    invalid_path = write_yaml(tmp_path / "invalid_class.yaml", data)

    with pytest.raises(ConfigurationError, match="Invalid canonical vehicle class"):
        load_resolved_configuration(config_paths[0], invalid_path, config_paths[2])


@pytest.mark.parametrize(
    ("field_path", "invalid_value"),
    [
        (("junction", "signalized"), "false"),
        (("approaches", "northbound", "lane_count"), True),
    ],
)
def test_rejects_coercive_engineering_scalar_types(
    field_path: tuple[str, ...],
    invalid_value: object,
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    from tests.conftest import valid_engineering_data

    data = valid_engineering_data()
    target = data
    for part in field_path[:-1]:
        target = target[part]
    target[field_path[-1]] = invalid_value
    invalid_path = write_yaml(tmp_path / "invalid_engineering.yaml", data)

    with pytest.raises(ConfigurationError):
        load_resolved_configuration(config_paths[0], config_paths[1], invalid_path)


def test_rejects_polygon_with_fewer_than_three_points(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    data = valid_scene_data()
    data["lanes"][0]["polygon"] = [[0, 0], [1, 1]]
    invalid_path = write_yaml(tmp_path / "invalid_scene.yaml", data)

    with pytest.raises(ConfigurationError, match="polygon"):
        load_resolved_configuration(invalid_path, config_paths[1], config_paths[2])


def test_rejects_quoted_coordinate_values(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    data = valid_scene_data()
    data["gates"][0]["start"] = ["10", "80"]
    invalid_path = write_yaml(tmp_path / "invalid_scene.yaml", data)

    with pytest.raises(ConfigurationError, match="numeric value"):
        load_resolved_configuration(invalid_path, config_paths[1], config_paths[2])


def test_rejects_gate_with_identical_endpoints(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    data = valid_scene_data()
    data["gates"][0]["end"] = data["gates"][0]["start"]
    invalid_path = write_yaml(tmp_path / "invalid_scene.yaml", data)

    with pytest.raises(ConfigurationError, match="identical start and end"):
        load_resolved_configuration(invalid_path, config_paths[1], config_paths[2])


def test_accepts_stage_four_scene_configuration(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    data = valid_scene_data()
    data["reference_frame"] = {"width_px": 100, "height_px": 120}
    data["geometry"] = {"boundary_tolerance_px": 1.5}
    data["trajectory"] = {
        "history_length": 12,
        "direction_window": 5,
        "max_gap_frames": 4,
        "minimum_displacement_px": 2,
        "direction_cosine_threshold": 0.7,
    }
    data["approaches"][0]["polygon"] = [
        [0, 0],
        [60, 0],
        [60, 110],
        [0, 110],
    ]
    data["approaches"][0]["direction_vector"] = [0, 1]
    data["gates"][0]["lane_ids"] = ["northbound_lane_1"]
    data["zones"][0]["zone_type"] = "entry"
    path = write_yaml(tmp_path / "stage4.yaml", data)

    resolved = load_resolved_configuration(path, config_paths[1], config_paths[2])

    assert resolved.scene.reference_frame is not None
    assert resolved.scene.reference_frame.width_px == 100
    assert resolved.scene.trajectory.direction_window == 5
    assert resolved.scene.gates[0].p1 == (10, 80)
    assert resolved.scene.gates[0].start == (10, 80)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (
            lambda data: data["lanes"][0].update(
                polygon=[[0, 0], [10, 10], [0, 10], [10, 0]]
            ),
            "self-intersect",
        ),
        (
            lambda data: data["lanes"][0].update(
                polygon=[[0, 0], [10, 0], [20, 0]]
            ),
            "non-zero area",
        ),
        (
            lambda data: data["gates"][0].update(
                lane_ids=["missing_lane"]
            ),
            "unknown lane",
        ),
    ],
)
def test_rejects_invalid_stage_four_geometry(
    change: object,
    message: str,
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    data = valid_scene_data()
    change(data)  # type: ignore[operator]
    invalid_path = write_yaml(tmp_path / "invalid_stage4.yaml", data)

    with pytest.raises(ConfigurationError, match=message):
        load_resolved_configuration(
            invalid_path,
            config_paths[1],
            config_paths[2],
        )


def test_rejects_normalized_geometry_outside_unit_interval(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    data = valid_scene_data()
    data["coordinate_system"] = "normalized_image"
    data["lanes"][0]["polygon"] = [[0, 0], [1.1, 0], [1, 1], [0, 1]]
    data["gates"][0]["start"] = [0, 0.5]
    data["gates"][0]["end"] = [1, 0.5]
    data["zones"] = None
    invalid_path = write_yaml(tmp_path / "invalid_normalized.yaml", data)

    with pytest.raises(ConfigurationError, match=r"within \[0, 1\]"):
        load_resolved_configuration(
            invalid_path,
            config_paths[1],
            config_paths[2],
        )


def test_rejects_trajectory_window_larger_than_history(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    data = valid_scene_data()
    data["trajectory"] = {"history_length": 4, "direction_window": 5}
    invalid_path = write_yaml(tmp_path / "invalid_trajectory.yaml", data)

    with pytest.raises(ConfigurationError, match="must not exceed"):
        load_resolved_configuration(
            invalid_path,
            config_paths[1],
            config_paths[2],
        )


@pytest.mark.parametrize("item_name", ["lanes", "gates"])
def test_rejects_unknown_approach_reference(
    item_name: str,
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    data = valid_scene_data()
    data[item_name][0]["approach_id"] = "not_defined"
    invalid_path = write_yaml(tmp_path / f"invalid_{item_name}.yaml", data)

    with pytest.raises(ConfigurationError, match="unknown approach"):
        load_resolved_configuration(invalid_path, config_paths[1], config_paths[2])
