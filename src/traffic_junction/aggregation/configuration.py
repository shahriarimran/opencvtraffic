"""Strict, standalone Stage 6 aggregation configuration."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    ValidationError,
    field_validator,
    model_validator,
)

from traffic_junction.domain.enums import VehicleClass
from traffic_junction.domain.exceptions import ConfigurationError


def _finite(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Input must be numeric.")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Input must be finite.")
    return result


FiniteFloat = Annotated[float, BeforeValidator(_finite)]


class AggregationConfigurationModel(BaseModel):
    """Reject unknown aggregation keys."""

    model_config = ConfigDict(extra="forbid")


class IntervalConfiguration(AggregationConfigurationModel):
    durations_s: list[StrictInt] = Field(default_factory=lambda: [300, 900, 3600])
    alignment: str = "run_start"
    include_partial_final_interval: StrictBool = True
    include_empty_intervals: StrictBool = False
    calculate_equivalent_hourly_flow: StrictBool = True
    extrapolate_partial_intervals: StrictBool = False

    @field_validator("durations_s")
    @classmethod
    def validate_durations(cls, values: list[int]) -> list[int]:
        if not values:
            raise ValueError("At least one interval duration is required.")
        if any(isinstance(value, bool) or value <= 0 for value in values):
            raise ValueError("Interval durations must be positive integers.")
        if len(set(values)) != len(values):
            raise ValueError("Interval durations must be unique.")
        return sorted(values)

    @field_validator("alignment")
    @classmethod
    def validate_alignment(cls, value: str) -> str:
        if value != "run_start":
            raise ValueError("Only run_start interval alignment is supported.")
        return value


class CrossingCountConfiguration(AggregationConfigurationModel):
    dimensions: list[str] = Field(
        default_factory=lambda: [
            "gate",
            "approach",
            "lane",
            "vehicle_class",
            "crossing_direction",
        ]
    )

    @field_validator("dimensions")
    @classmethod
    def validate_dimensions(cls, values: list[str]) -> list[str]:
        allowed = {
            "gate",
            "approach",
            "lane",
            "vehicle_class",
            "crossing_direction",
        }
        unknown = sorted(set(values) - allowed)
        if unknown:
            raise ValueError(f"Unsupported crossing dimensions: {', '.join(unknown)}.")
        if len(set(values)) != len(values):
            raise ValueError("Crossing dimensions must be unique.")
        return values


class MovementCountConfiguration(AggregationConfigurationModel):
    include_unknown: StrictBool = True
    include_unconfigured: StrictBool = True
    include_prohibited_in_diagnostics_only: StrictBool = True


class HeadwayConfiguration(AggregationConfigurationModel):
    enabled: StrictBool = True
    group_by: list[str] = Field(
        default_factory=lambda: ["gate_id", "crossing_direction", "lane_id"]
    )
    minimum_headway_s: FiniteFloat = Field(default=0.1, gt=0)
    maximum_headway_s: FiniteFloat = Field(default=300.0, gt=0)
    reset_on_large_gap: StrictBool = True

    @field_validator("group_by")
    @classmethod
    def validate_grouping(cls, values: list[str]) -> list[str]:
        allowed = {
            "gate_id",
            "crossing_direction",
            "lane_id",
            "origin_approach_id",
        }
        if not values:
            raise ValueError("Headway group_by must not be empty.")
        unknown = sorted(set(values) - allowed)
        if unknown:
            raise ValueError(f"Unsupported headway grouping: {', '.join(unknown)}.")
        if len(set(values)) != len(values):
            raise ValueError("Headway group_by fields must be unique.")
        return values

    @model_validator(mode="after")
    def validate_bounds(self) -> HeadwayConfiguration:
        if self.minimum_headway_s >= self.maximum_headway_s:
            raise ValueError("minimum_headway_s must be less than maximum_headway_s.")
        return self


class TravelTimeConfiguration(AggregationConfigurationModel):
    enabled: StrictBool = True
    include_only_complete_movements: StrictBool = True
    minimum_travel_time_s: FiniteFloat = Field(default=0.1, gt=0)
    maximum_travel_time_s: FiniteFloat = Field(default=1800.0, gt=0)

    @model_validator(mode="after")
    def validate_bounds(self) -> TravelTimeConfiguration:
        if self.minimum_travel_time_s >= self.maximum_travel_time_s:
            raise ValueError(
                "minimum_travel_time_s must be less than maximum_travel_time_s."
            )
        return self


class PcuConfiguration(AggregationConfigurationModel):
    enabled: StrictBool = True
    methodology_id: str = Field(default="project_urban_pcu_v1", min_length=1)
    roadway_context: str = Field(default="urban", min_length=1)
    factors: dict[VehicleClass, FiniteFloat | None] = Field(
        default_factory=lambda: {
            VehicleClass.CAR: 1.0,
            VehicleClass.MOTORCYCLE: 0.75,
            VehicleClass.BUS: 3.0,
            VehicleClass.TRUCK: 2.5,
            VehicleClass.OTHER_VEHICLE: None,
        }
    )
    unknown_class_policy: str = "exclude"
    truck_sensitivity_factor: FiniteFloat | None = Field(default=3.0, ge=0)
    calculate_pcu_phf: StrictBool = False

    @field_validator("factors")
    @classmethod
    def validate_factors(
        cls, values: dict[VehicleClass, float | None]
    ) -> dict[VehicleClass, float | None]:
        missing = set(VehicleClass) - set(values)
        if missing:
            raise ValueError(
                "PCU factors must explicitly cover every canonical class: "
                + ", ".join(sorted(item.value for item in missing))
            )
        if any(value is not None and value < 0 for value in values.values()):
            raise ValueError("PCU factors must be nonnegative or null.")
        return values

    @field_validator("unknown_class_policy")
    @classmethod
    def validate_unknown_policy(cls, value: str) -> str:
        if value not in {"exclude", "error"}:
            raise ValueError("unknown_class_policy must be exclude or error.")
        return value


class StatisticsConfiguration(AggregationConfigurationModel):
    enabled: StrictBool = True
    minimum_sample_size: StrictInt = Field(default=1, ge=1)
    calculate_variance: StrictBool = True
    calculate_standard_deviation: StrictBool = True
    calculate_quartiles: StrictBool = True
    calculate_coefficient_of_variation: StrictBool = True


class AggregationConfiguration(AggregationConfigurationModel):
    """Complete versioned Stage 6 policy."""

    schema_version: StrictInt = Field(default=1, ge=1, le=1)
    intervals: IntervalConfiguration = Field(default_factory=IntervalConfiguration)
    crossing_counts: CrossingCountConfiguration = Field(
        default_factory=CrossingCountConfiguration
    )
    movement_counts: MovementCountConfiguration = Field(
        default_factory=MovementCountConfiguration
    )
    headway: HeadwayConfiguration = Field(default_factory=HeadwayConfiguration)
    travel_time: TravelTimeConfiguration = Field(
        default_factory=TravelTimeConfiguration
    )
    pcu: PcuConfiguration = Field(default_factory=PcuConfiguration)
    statistics: StatisticsConfiguration = Field(
        default_factory=StatisticsConfiguration
    )


def load_aggregation_configuration(
    path: str | Path,
) -> AggregationConfiguration:
    file_path = Path(path)
    if not file_path.is_file():
        raise ConfigurationError(
            f"Aggregation configuration file does not exist: {file_path}"
        )
    try:
        with file_path.open("r", encoding="utf-8") as stream:
            data = yaml.safe_load(stream)
        if not isinstance(data, dict):
            raise ValueError("Configuration must contain a YAML mapping.")
        return AggregationConfiguration.model_validate(data)
    except (OSError, ValueError, yaml.YAMLError, ValidationError) as exc:
        raise ConfigurationError(
            f"Invalid aggregation configuration '{file_path}': {exc}"
        ) from exc


def aggregation_configuration_sha256(
    configuration: AggregationConfiguration,
) -> str:
    payload = json.dumps(
        configuration.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


__all__ = [
    "AggregationConfiguration",
    "CrossingCountConfiguration",
    "HeadwayConfiguration",
    "IntervalConfiguration",
    "MovementCountConfiguration",
    "PcuConfiguration",
    "StatisticsConfiguration",
    "TravelTimeConfiguration",
    "aggregation_configuration_sha256",
    "load_aggregation_configuration",
]
