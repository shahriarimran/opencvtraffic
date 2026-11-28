"""Safe YAML loading and validation at the configuration boundary."""

from __future__ import annotations

from pathlib import Path
from typing import Any, TypeVar

import yaml
from pydantic import ValidationError

from traffic_junction.config.models import (
    ComputerVisionConfiguration,
    ConfigurationModel,
    EngineeringConfiguration,
    ResolvedConfiguration,
    SceneConfiguration,
)
from traffic_junction.domain.exceptions import ConfigurationError

ConfigurationType = TypeVar("ConfigurationType", bound=ConfigurationModel)


def load_scene_configuration(path: str | Path) -> SceneConfiguration:
    """Load and validate one scene configuration file."""
    return _load_model(path, "scene", SceneConfiguration)


def load_cv_configuration(path: str | Path) -> ComputerVisionConfiguration:
    """Load and validate one computer-vision configuration file."""
    return _load_model(path, "computer-vision", ComputerVisionConfiguration)


def load_engineering_configuration(path: str | Path) -> EngineeringConfiguration:
    """Load and validate one engineering configuration file."""
    return _load_model(path, "engineering", EngineeringConfiguration)


def load_resolved_configuration(
    scene_path: str | Path,
    cv_path: str | Path,
    engineering_path: str | Path,
) -> ResolvedConfiguration:
    """Load all input YAML files into one validated configuration."""
    return ResolvedConfiguration(
        scene=load_scene_configuration(scene_path),
        computer_vision=load_cv_configuration(cv_path),
        engineering=load_engineering_configuration(engineering_path),
    )


def _load_model(
    path: str | Path,
    label: str,
    model_type: type[ConfigurationType],
) -> ConfigurationType:
    file_path = Path(path)
    data = _load_yaml_mapping(file_path, label)
    try:
        return model_type.model_validate(data)
    except ValidationError as exc:
        details = "; ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors(include_url=False)
        )
        raise ConfigurationError(
            f"Invalid {label} configuration '{file_path}': {details}"
        ) from exc


def _load_yaml_mapping(path: Path, label: str) -> dict[str, Any]:
    if not path.exists():
        raise ConfigurationError(f"{label.capitalize()} configuration file does not exist: {path}")
    if not path.is_file():
        raise ConfigurationError(f"{label.capitalize()} configuration path is not a file: {path}")
    if path.suffix.lower() not in {".yaml", ".yml"}:
        raise ConfigurationError(
            f"{label.capitalize()} configuration must be a YAML file (.yaml or .yml): {path}"
        )

    try:
        with path.open("r", encoding="utf-8") as stream:
            loaded = yaml.safe_load(stream)
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Could not parse {label} configuration '{path}': {exc}") from exc
    except OSError as exc:
        raise ConfigurationError(f"Could not read {label} configuration '{path}': {exc}") from exc

    if not isinstance(loaded, dict):
        raise ConfigurationError(f"{label.capitalize()} configuration must contain a YAML mapping.")
    return loaded

