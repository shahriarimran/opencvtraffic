"""Strict standalone configuration for preliminary SEAA3842 assessment."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Annotated, Literal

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

from traffic_junction.domain.exceptions import ConfigurationError


def _finite(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Input must be numeric.")
    converted = float(value)
    if not math.isfinite(converted):
        raise ValueError("Input must be finite.")
    return converted


FiniteFloat = Annotated[float, BeforeValidator(_finite)]


class EngineeringConfigurationModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MethodologyConfiguration(EngineeringConfigurationModel):
    id: Literal["seaa3842_pretimed"] = "seaa3842_pretimed"
    version: str = Field(default="1.0", min_length=1)
    course: str = Field(
        default="SEAA3842/SAB3843 Traffic Signal Control System",
        min_length=1,
    )
    design_type: Literal["pre_timed_signal"] = "pre_timed_signal"
    design_status: Literal["preliminary"] = "preliminary"


class DesignPeriodConfiguration(EngineeringConfigurationModel):
    source_interval_duration_s: StrictInt = Field(default=900, gt=0)
    selection_method: Literal[
        "peak_complete_interval",
        "explicitly_selected_interval",
        "whole_observation_average",
    ] = "peak_complete_interval"
    selected_interval_start_s: FiniteFloat | None = Field(default=None, ge=0)
    allow_partial_interval: StrictBool = False
    demand_rate_basis: Literal["equivalent_pcu_h"] = "equivalent_pcu_h"

    @model_validator(mode="after")
    def validate_explicit_selection(self) -> DesignPeriodConfiguration:
        if (
            self.selection_method == "explicitly_selected_interval"
            and self.selected_interval_start_s is None
        ):
            raise ValueError(
                "selected_interval_start_s is required for explicit selection."
            )
        return self


class SceneReferenceConfiguration(EngineeringConfigurationModel):
    approach_ids: list[str] = Field(min_length=1)
    lane_ids: list[str] = Field(min_length=1)
    movement_definition_ids: list[str] = Field(min_length=1)

    @field_validator(
        "approach_ids", "lane_ids", "movement_definition_ids"
    )
    @classmethod
    def validate_unique_references(cls, values: list[str]) -> list[str]:
        if any(not value.strip() for value in values):
            raise ValueError("Scene reference IDs must be non-empty.")
        if len(values) != len(set(values)):
            raise ValueError("Scene reference IDs must be unique.")
        return values


class JunctionConfiguration(EngineeringConfigurationModel):
    junction_id: str = Field(min_length=1)
    junction_type: str = Field(min_length=1)
    driving_side: Literal["left", "right"]
    pedestrian_assessment_status: Literal[
        "assessed", "not_assessed", "unavailable", "manually_entered"
    ]
    scene_references: SceneReferenceConfiguration


class MovementAllocationConfiguration(EngineeringConfigurationModel):
    movement_definition_id: str = Field(min_length=1)
    fraction: FiniteFloat = Field(default=1.0, gt=0, le=1)


class LaneGroupConfiguration(EngineeringConfigurationModel):
    id: str = Field(min_length=1)
    approach_id: str = Field(min_length=1)
    scene_lane_ids: list[str] = Field(min_length=1)
    movement_allocations: list[MovementAllocationConfiguration] = Field(
        min_length=1
    )
    width_m: FiniteFloat = Field(gt=0)
    gradient_percent: FiniteFloat
    lane_use: Literal[
        "mixed",
        "through_only",
        "exclusive_left",
        "exclusive_right",
        "exclusive_u_turn",
    ]
    base_saturation_flow_source: Literal[
        "course_width_table",
        "course_width_equation",
        "manually_entered",
    ]
    width_table_policy: Literal["exact", "linear_interpolation"] = "exact"
    manual_base_saturation_flow_pcu_h: FiniteFloat | None = Field(
        default=None, gt=0
    )
    right_turn_factor: FiniteFloat | None = Field(default=1.0, gt=0)
    left_turn_factor: FiniteFloat | None = Field(default=1.0, gt=0)
    gradient_factor: FiniteFloat | None = Field(default=1.0, gt=0)
    turning_radius_factor: FiniteFloat | None = Field(default=None, gt=0)
    factor_source: str = Field(default="configured_assumption", min_length=1)
    allow_multiple_phases: StrictBool = False

    @field_validator("scene_lane_ids")
    @classmethod
    def validate_lane_ids(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("scene_lane_ids must be unique.")
        return values

    @model_validator(mode="after")
    def validate_saturation_inputs(self) -> LaneGroupConfiguration:
        if (
            self.base_saturation_flow_source == "manually_entered"
            and self.manual_base_saturation_flow_pcu_h is None
        ):
            raise ValueError(
                "manual_base_saturation_flow_pcu_h is required."
            )
        if self.gradient_factor is None:
            raise ValueError("gradient_factor is required.")
        if self.lane_use == "mixed":
            if self.right_turn_factor is None or self.left_turn_factor is None:
                raise ValueError(
                    "Mixed lane groups require right_turn_factor and "
                    "left_turn_factor."
                )
        elif self.lane_use.startswith("exclusive_"):
            if self.turning_radius_factor is None:
                raise ValueError(
                    "Exclusive turning lane groups require "
                    "turning_radius_factor."
                )
        return self


class PhaseConfiguration(EngineeringConfigurationModel):
    id: str = Field(min_length=1)
    order: StrictInt = Field(gt=0)
    lane_group_ids: list[str] = Field(min_length=1)
    amber_s: FiniteFloat = Field(ge=0)
    all_red_s: FiniteFloat = Field(ge=0)
    startup_lost_time_s: FiniteFloat = Field(ge=0)
    minimum_effective_green_s: FiniteFloat = Field(gt=0)
    # Defaults to zero so accepted 1.0.0 project configurations remain
    # loadable. New GUI/API configurations always persist this field.
    minimum_displayed_green_s: FiniteFloat = Field(default=0.0, ge=0)

    @field_validator("lane_group_ids")
    @classmethod
    def validate_lane_group_ids(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("A phase cannot repeat a lane group.")
        return values


class CycleSelectionConfiguration(EngineeringConfigurationModel):
    optimum_cycle_method: Literal[
        "webster_course_formula"
    ] = "webster_course_formula"
    minimum_cycle_s: FiniteFloat | None = Field(default=None, gt=0)
    practical_cycle_s: FiniteFloat | None = Field(default=None, gt=0)
    maximum_cycle_s: FiniteFloat = Field(default=120.0, gt=0)
    selected_cycle_s: FiniteFloat | None = Field(default=None, gt=0)
    selection_policy: Literal[
        "explicitly_selected",
        "rounded_optimum",
        "rounded_optimum_within_bounds",
        "practical_cycle",
        "minimum_feasible_cycle",
    ] = "rounded_optimum_within_bounds"
    rounding_increment_s: FiniteFloat = Field(default=5.0, gt=0)
    green_rounding_increment_s: FiniteFloat = Field(default=0.1, gt=0)

    @model_validator(mode="after")
    def validate_policy_inputs(self) -> CycleSelectionConfiguration:
        if (
            self.selection_policy == "explicitly_selected"
            and self.selected_cycle_s is None
        ):
            raise ValueError(
                "selected_cycle_s is required for explicitly_selected."
            )
        if (
            self.selection_policy == "practical_cycle"
            and self.practical_cycle_s is None
        ):
            raise ValueError(
                "practical_cycle_s is required for practical_cycle."
            )
        if (
            self.minimum_cycle_s is not None
            and self.minimum_cycle_s > self.maximum_cycle_s
        ):
            raise ValueError("minimum_cycle_s must not exceed maximum_cycle_s.")
        return self


class ReserveCapacityConfiguration(EngineeringConfigurationModel):
    practical_maximum_cycle_s: FiniteFloat = Field(default=120.0, gt=0)
    practical_capacity_factor: FiniteFloat = Field(default=0.90, gt=0, le=1)
    minimum_acceptable_reserve_capacity_percent: FiniteFloat = 0.0


class MovementCheckConfiguration(EngineeringConfigurationModel):
    require_all_demand_assigned_to_lane_group: StrictBool = True
    require_all_lane_groups_assigned_to_phase: StrictBool = True
    require_turning_demand_provision: StrictBool = True
    substantial_turning_demand_fraction: FiniteFloat | None = Field(
        default=None, gt=0, le=1
    )
    pedestrian_policy: Literal[
        "warn_if_not_assessed", "error_if_not_assessed"
    ] = "warn_if_not_assessed"


class ScenarioConfiguration(EngineeringConfigurationModel):
    scenario_id: str = Field(min_length=1)
    description: str = Field(min_length=1)
    demand_multiplier: FiniteFloat = Field(default=1.0, gt=0)


class EngineeringAssessmentConfiguration(EngineeringConfigurationModel):
    schema_version: StrictInt = Field(default=1, ge=1, le=1)
    methodology: MethodologyConfiguration = Field(
        default_factory=MethodologyConfiguration
    )
    design_period: DesignPeriodConfiguration = Field(
        default_factory=DesignPeriodConfiguration
    )
    junction: JunctionConfiguration
    lane_groups: list[LaneGroupConfiguration] = Field(min_length=1)
    phases: list[PhaseConfiguration] = Field(min_length=2, max_length=4)
    cycle_selection: CycleSelectionConfiguration = Field(
        default_factory=CycleSelectionConfiguration
    )
    reserve_capacity: ReserveCapacityConfiguration = Field(
        default_factory=ReserveCapacityConfiguration
    )
    movement_checks: MovementCheckConfiguration = Field(
        default_factory=MovementCheckConfiguration
    )
    scenario: ScenarioConfiguration

    @model_validator(mode="after")
    def validate_references(self) -> EngineeringAssessmentConfiguration:
        lane_group_ids = [item.id for item in self.lane_groups]
        phase_ids = [item.id for item in self.phases]
        if len(lane_group_ids) != len(set(lane_group_ids)):
            raise ValueError("Lane-group IDs must be unique.")
        if len(phase_ids) != len(set(phase_ids)):
            raise ValueError("Phase IDs must be unique.")
        orders = [item.order for item in self.phases]
        if sorted(orders) != list(range(1, len(self.phases) + 1)):
            raise ValueError("Phase order must be unique and contiguous from 1.")
        references = self.junction.scene_references
        lane_group_set = set(lane_group_ids)
        movement_fractions: dict[str, float] = {}
        phase_membership: dict[str, int] = {
            lane_group_id: 0 for lane_group_id in lane_group_ids
        }
        for lane_group in self.lane_groups:
            if lane_group.approach_id not in references.approach_ids:
                raise ValueError(
                    f"Unknown approach_id {lane_group.approach_id!r}."
                )
            unknown_lanes = set(lane_group.scene_lane_ids) - set(
                references.lane_ids
            )
            if unknown_lanes:
                raise ValueError(
                    f"Unknown scene lane IDs: {sorted(unknown_lanes)}."
                )
            for allocation in lane_group.movement_allocations:
                if (
                    allocation.movement_definition_id
                    not in references.movement_definition_ids
                ):
                    raise ValueError(
                        "Unknown movement_definition_id "
                        f"{allocation.movement_definition_id!r}."
                    )
                movement_fractions[allocation.movement_definition_id] = (
                    movement_fractions.get(
                        allocation.movement_definition_id, 0.0
                    )
                    + allocation.fraction
                )
        for movement_id, total in movement_fractions.items():
            if not math.isclose(total, 1.0, abs_tol=1e-9):
                raise ValueError(
                    f"Allocation fractions for {movement_id!r} must sum to 1."
                )
        for phase in self.phases:
            unknown = set(phase.lane_group_ids) - lane_group_set
            if unknown:
                raise ValueError(
                    f"Phase {phase.id!r} references unknown lane groups: "
                    f"{sorted(unknown)}."
                )
            for lane_group_id in phase.lane_group_ids:
                phase_membership[lane_group_id] += 1
        for lane_group in self.lane_groups:
            membership = phase_membership[lane_group.id]
            if membership == 0:
                raise ValueError(
                    f"Lane group {lane_group.id!r} is not assigned to a phase."
                )
            if membership > 1 and not lane_group.allow_multiple_phases:
                raise ValueError(
                    f"Lane group {lane_group.id!r} is assigned to multiple "
                    "phases without explicit permission."
                )
        return self


def load_engineering_assessment_configuration(
    path: str | Path,
) -> EngineeringAssessmentConfiguration:
    file_path = Path(path)
    if not file_path.is_file():
        raise ConfigurationError(
            f"Engineering assessment configuration does not exist: {file_path}"
        )
    try:
        with file_path.open(encoding="utf-8") as stream:
            loaded = yaml.safe_load(stream)
        if not isinstance(loaded, dict):
            raise ValueError("Configuration must contain a YAML mapping.")
        return EngineeringAssessmentConfiguration.model_validate(loaded)
    except (OSError, ValueError, yaml.YAMLError, ValidationError) as exc:
        raise ConfigurationError(
            f"Invalid engineering assessment configuration "
            f"'{file_path}': {exc}"
        ) from exc


def engineering_configuration_sha256(
    configuration: EngineeringAssessmentConfiguration,
) -> str:
    payload = json.dumps(
        configuration.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


__all__ = [
    "CycleSelectionConfiguration",
    "DesignPeriodConfiguration",
    "EngineeringAssessmentConfiguration",
    "JunctionConfiguration",
    "LaneGroupConfiguration",
    "MethodologyConfiguration",
    "MovementAllocationConfiguration",
    "MovementCheckConfiguration",
    "PhaseConfiguration",
    "ReserveCapacityConfiguration",
    "ScenarioConfiguration",
    "SceneReferenceConfiguration",
    "engineering_configuration_sha256",
    "load_engineering_assessment_configuration",
]
