"""Project-owned canonical models for preliminary Stage 7 assessment."""

from __future__ import annotations

import math
from enum import StrEnum
from typing import Annotated

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
FiniteFloat = Annotated[float, Field(allow_inf_nan=False)]
ENGINEERING_SCHEMA_VERSION = "2.0.0"


class EngineeringModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProvenanceCategory(StrEnum):
    OBSERVED = "observed"
    MANUALLY_ENTERED = "manually_entered"
    ASSUMED = "assumed"
    CONFIGURED = "configured"
    CALCULATED = "calculated"
    SELECTED = "selected"
    RECOMMENDED = "recommended"
    UNAVAILABLE = "unavailable"


class AssessmentStatus(StrEnum):
    FEASIBLE = "feasible"
    INFEASIBLE = "infeasible"
    PRELIMINARY = "preliminary"
    UNAVAILABLE = "unavailable"


class EngineeringWarning(EngineeringModel):
    warning_id: NonEmptyStr
    code: NonEmptyStr
    message: NonEmptyStr
    severity: NonEmptyStr = "warning"
    design_step: int = Field(ge=1, le=12)
    related_id: str | None = None
    provenance: ProvenanceCategory = ProvenanceCategory.CALCULATED
    engineering_schema_version: NonEmptyStr = ENGINEERING_SCHEMA_VERSION


class DesignDemand(EngineeringModel):
    source_run_id: NonEmptyStr
    interval_duration_s: int = Field(gt=0)
    interval_index: int = Field(ge=0)
    interval_start_s: FiniteFloat = Field(ge=0)
    interval_end_s: FiniteFloat = Field(gt=0)
    selection_method: NonEmptyStr
    movement_definition_id: NonEmptyStr
    movement_type: NonEmptyStr
    vehicle_count: FiniteFloat = Field(ge=0)
    demand_veh_h: FiniteFloat = Field(ge=0)
    pcu_demand: FiniteFloat = Field(ge=0)
    demand_rate_pcu_h: FiniteFloat = Field(ge=0)
    source_artifact: NonEmptyStr
    source_grouping_keys: list[str] = Field(default_factory=list)
    provenance: ProvenanceCategory = ProvenanceCategory.OBSERVED
    design_step: int = 1
    method_id: NonEmptyStr = "stage6_selected_movement_demand_v1"
    engineering_schema_version: NonEmptyStr = ENGINEERING_SCHEMA_VERSION


class JunctionDemand(EngineeringModel):
    source_run_id: NonEmptyStr
    interval_duration_s: int = Field(gt=0)
    interval_index: int = Field(ge=0)
    interval_start_s: FiniteFloat = Field(ge=0)
    interval_end_s: FiniteFloat = Field(gt=0)
    selection_method: NonEmptyStr
    selection_rationale: NonEmptyStr
    movements: list[DesignDemand]
    total_demand_veh_h: FiniteFloat = Field(ge=0)
    total_demand_pcu_h: FiniteFloat = Field(ge=0)
    unresolved_demand_pcu_h: FiniteFloat = Field(default=0.0, ge=0)


class EngineeringLaneGroup(EngineeringModel):
    lane_group_id: NonEmptyStr
    approach_id: NonEmptyStr
    scene_lane_ids: list[str]
    movement_definition_ids: list[str]
    movement_allocation_fractions: dict[str, FiniteFloat]
    width_m: FiniteFloat = Field(gt=0)
    gradient_percent: FiniteFloat
    lane_use: NonEmptyStr
    base_saturation_flow_source: NonEmptyStr
    width_table_policy: NonEmptyStr
    manual_base_saturation_flow_pcu_h: FiniteFloat | None = Field(
        default=None, gt=0
    )
    right_turn_factor: FiniteFloat | None = Field(default=None, gt=0)
    left_turn_factor: FiniteFloat | None = Field(default=None, gt=0)
    gradient_factor: FiniteFloat = Field(gt=0)
    turning_radius_factor: FiniteFloat | None = Field(default=None, gt=0)
    factor_source: NonEmptyStr
    provenance: ProvenanceCategory = ProvenanceCategory.MANUALLY_ENTERED
    design_step: int = 2


class LaneGroupDemand(EngineeringModel):
    scenario_id: NonEmptyStr
    lane_group_id: NonEmptyStr
    approach_id: NonEmptyStr
    movement_definition_ids: list[str]
    demand_pcu_h: FiniteFloat = Field(ge=0)
    demand_veh_h: FiniteFloat = Field(ge=0)
    left_turn_fraction: FiniteFloat = Field(ge=0, le=1)
    through_fraction: FiniteFloat = Field(ge=0, le=1)
    right_turn_fraction: FiniteFloat = Field(ge=0, le=1)
    u_turn_fraction: FiniteFloat = Field(ge=0, le=1)
    demand_source: NonEmptyStr
    unresolved_demand_pcu_h: FiniteFloat = Field(default=0, ge=0)
    provenance: ProvenanceCategory = ProvenanceCategory.CALCULATED
    design_step: int = 1
    method_id: NonEmptyStr = "explicit_movement_allocation_v1"
    engineering_schema_version: NonEmptyStr = ENGINEERING_SCHEMA_VERSION


class SignalPhase(EngineeringModel):
    phase_id: NonEmptyStr
    order: int = Field(gt=0)
    lane_group_ids: list[str] = Field(min_length=1)
    amber_s: FiniteFloat = Field(ge=0)
    all_red_s: FiniteFloat = Field(ge=0)
    startup_lost_time_s: FiniteFloat = Field(ge=0)
    minimum_effective_green_s: FiniteFloat = Field(gt=0)
    minimum_displayed_green_s: FiniteFloat = Field(default=0.0, ge=0)
    provenance: ProvenanceCategory = ProvenanceCategory.CONFIGURED
    design_step: int = 3


class SignalPlan(EngineeringModel):
    phases: list[SignalPhase] = Field(min_length=2)
    provenance: ProvenanceCategory = ProvenanceCategory.CONFIGURED


class EngineeringAssumptions(EngineeringModel):
    scenario_id: NonEmptyStr
    scenario_description: NonEmptyStr
    demand_multiplier: FiniteFloat = Field(gt=0)
    methodology_id: NonEmptyStr
    methodology_version: NonEmptyStr
    pedestrian_assessment_status: NonEmptyStr
    cycle_selection: dict[str, str | int | float | bool | None]
    reserve_capacity: dict[str, str | int | float | bool | None]
    movement_checks: dict[str, str | int | float | bool | None]
    provenance: ProvenanceCategory = ProvenanceCategory.CONFIGURED


class SaturationFlowResult(EngineeringModel):
    scenario_id: NonEmptyStr
    lane_group_id: NonEmptyStr
    width_m: FiniteFloat = Field(gt=0)
    base_method: NonEmptyStr
    base_method_detail: NonEmptyStr
    base_saturation_flow_pcu_h: FiniteFloat = Field(gt=0)
    right_turn_factor: FiniteFloat | None = Field(default=None, gt=0)
    left_turn_factor: FiniteFloat | None = Field(default=None, gt=0)
    turning_radius_factor: FiniteFloat | None = Field(default=None, gt=0)
    gradient_factor: FiniteFloat = Field(gt=0)
    corrected_saturation_flow_pcu_h: FiniteFloat = Field(gt=0)
    factor_source: NonEmptyStr
    lane_use: NonEmptyStr
    provenance: ProvenanceCategory = ProvenanceCategory.CALCULATED
    assumption_status: NonEmptyStr = "configured_factors"
    design_step: int = 5
    method_id: NonEmptyStr = "seaa3842_course_width_method_v1"
    engineering_schema_version: NonEmptyStr = ENGINEERING_SCHEMA_VERSION


class LaneGroupFlowRatio(EngineeringModel):
    scenario_id: NonEmptyStr
    lane_group_id: NonEmptyStr
    demand_pcu_h: FiniteFloat = Field(ge=0)
    corrected_saturation_flow_pcu_h: FiniteFloat = Field(gt=0)
    flow_ratio: FiniteFloat = Field(ge=0)
    zero_demand: bool
    provenance: ProvenanceCategory = ProvenanceCategory.CALCULATED
    design_step: int = 6
    method_id: NonEmptyStr = "yi_equals_qi_over_si_v1"
    engineering_schema_version: NonEmptyStr = ENGINEERING_SCHEMA_VERSION


class PhaseCriticalRatio(EngineeringModel):
    scenario_id: NonEmptyStr
    phase_id: NonEmptyStr
    phase_order: int = Field(gt=0)
    critical_lane_group_id: NonEmptyStr
    critical_flow_ratio: FiniteFloat = Field(ge=0)
    selection_method: NonEmptyStr = "maximum_competing_lane_group_yi"
    provenance: ProvenanceCategory = ProvenanceCategory.CALCULATED
    design_step: int = 6
    engineering_schema_version: NonEmptyStr = ENGINEERING_SCHEMA_VERSION


class PhaseLostTime(EngineeringModel):
    phase_id: NonEmptyStr
    amber_s: FiniteFloat = Field(ge=0)
    all_red_s: FiniteFloat = Field(ge=0)
    intergreen_s: FiniteFloat = Field(ge=0)
    startup_lost_time_s: FiniteFloat = Field(ge=0)
    phase_lost_time_s: FiniteFloat = Field(ge=0)


class LostTimeResult(EngineeringModel):
    scenario_id: NonEmptyStr
    phases: list[PhaseLostTime]
    total_lost_time_s: FiniteFloat = Field(ge=0)
    method_id: NonEmptyStr = "sum_intergreen_minus_amber_plus_startup_v1"
    equation: NonEmptyStr = "L=sum(I-a)+sum(l)=sum(R)+sum(l)"
    provenance: ProvenanceCategory = ProvenanceCategory.CALCULATED
    design_step: int = 6


class ReserveCapacityResult(EngineeringModel):
    scenario_id: NonEmptyStr
    sum_critical_flow_ratios: FiniteFloat = Field(ge=0)
    total_lost_time_s: FiniteFloat = Field(ge=0)
    practical_maximum_cycle_s: FiniteFloat = Field(gt=0)
    maximum_practical_flow_ratio: FiniteFloat
    practical_flow_ratio: FiniteFloat
    reserve_capacity_percent: FiniteFloat | None
    minimum_acceptable_reserve_capacity_percent: FiniteFloat
    meets_criterion: bool | None
    status: AssessmentStatus
    method_id: NonEmptyStr = "seaa3842_practical_reserve_capacity_v1"
    provenance: ProvenanceCategory = ProvenanceCategory.CALCULATED
    design_step: int = 7


class CycleAlternative(EngineeringModel):
    name: NonEmptyStr
    value_s: FiniteFloat | None = Field(default=None, gt=0)
    unrounded_value_s: FiniteFloat | None = Field(default=None, gt=0)
    provenance: ProvenanceCategory
    status: AssessmentStatus
    method_id: NonEmptyStr


class CycleSelection(EngineeringModel):
    scenario_id: NonEmptyStr
    optimum_cycle: CycleAlternative
    minimum_cycle: CycleAlternative
    practical_cycle: CycleAlternative
    maximum_cycle: CycleAlternative
    selected_cycle_s: FiniteFloat = Field(gt=0)
    selection_policy: NonEmptyStr
    selection_rationale: list[str]
    user_override: bool
    provenance: ProvenanceCategory = ProvenanceCategory.SELECTED
    design_step: int = 9


class PhaseGreenResult(EngineeringModel):
    scenario_id: NonEmptyStr
    phase_id: NonEmptyStr
    phase_order: int = Field(gt=0)
    critical_lane_group_id: NonEmptyStr
    critical_flow_ratio: FiniteFloat = Field(ge=0)
    proportional_effective_green_s: FiniteFloat = Field(ge=0)
    minimum_effective_green_s: FiniteFloat = Field(gt=0)
    selected_effective_green_s: FiniteFloat = Field(ge=0)
    rounded_effective_green_s: FiniteFloat = Field(ge=0)
    rounding_adjustment_s: FiniteFloat
    provenance: ProvenanceCategory = ProvenanceCategory.CALCULATED
    design_step: int = 10
    engineering_schema_version: NonEmptyStr = ENGINEERING_SCHEMA_VERSION


class LaneGroupCapacityResult(EngineeringModel):
    scenario_id: NonEmptyStr
    lane_group_id: NonEmptyStr
    phase_id: NonEmptyStr
    demand_pcu_h: FiniteFloat = Field(ge=0)
    corrected_saturation_flow_pcu_h: FiniteFloat = Field(gt=0)
    effective_green_s: FiniteFloat = Field(ge=0)
    selected_cycle_s: FiniteFloat = Field(gt=0)
    capacity_pcu_h: FiniteFloat = Field(gt=0)
    degree_of_saturation: FiniteFloat = Field(ge=0)
    volume_capacity_ratio: FiniteFloat = Field(ge=0)
    controlling: bool = False
    status: NonEmptyStr
    provenance: ProvenanceCategory = ProvenanceCategory.CALCULATED
    design_step: int = 10
    method_id: NonEmptyStr = "capacity_si_times_g_over_c_v1"
    engineering_schema_version: NonEmptyStr = ENGINEERING_SCHEMA_VERSION


class PhaseTimingResult(EngineeringModel):
    scenario_id: NonEmptyStr
    phase_id: NonEmptyStr
    phase_order: int = Field(gt=0)
    effective_green_s: FiniteFloat = Field(ge=0)
    actual_phase_allocation_s: FiniteFloat = Field(
        ge=0,
        validation_alias=AliasChoices(
            "actual_phase_allocation_s",
            "actual_green_s",
        ),
    )
    displayed_green_s: FiniteFloat = Field(ge=0)
    amber_s: FiniteFloat = Field(ge=0)
    all_red_s: FiniteFloat = Field(ge=0)
    intergreen_s: FiniteFloat = Field(ge=0)
    startup_lost_time_s: FiniteFloat = Field(ge=0)
    effective_red_s: FiniteFloat = Field(ge=0)
    minimum_displayed_green_s: FiniteFloat = Field(default=0.0, ge=0)
    displayed_green_deficit_s: FiniteFloat = Field(default=0.0, ge=0)
    meets_minimum_displayed_green: bool = True
    conversion_policy: NonEmptyStr
    provenance: ProvenanceCategory = ProvenanceCategory.CALCULATED
    design_step: int = 11
    engineering_schema_version: NonEmptyStr = ENGINEERING_SCHEMA_VERSION


class TimingInterval(EngineeringModel):
    scenario_id: NonEmptyStr
    phase_id: NonEmptyStr
    sequence_index: int = Field(ge=0)
    signal_state: NonEmptyStr
    start_s: FiniteFloat = Field(ge=0)
    end_s: FiniteFloat = Field(ge=0)
    duration_s: FiniteFloat = Field(ge=0)
    cycle_s: FiniteFloat = Field(gt=0)


class TimingPlan(EngineeringModel):
    scenario_id: NonEmptyStr
    methodology_id: NonEmptyStr
    cycle_s: FiniteFloat = Field(gt=0)
    phase_timings: list[PhaseTimingResult]
    intervals: list[TimingInterval]
    validation_status: NonEmptyStr
    validation_tolerance_s: FiniteFloat = Field(gt=0)
    effective_green_sum_s: FiniteFloat = Field(ge=0)
    expected_effective_green_sum_s: FiniteFloat = Field(ge=0)
    effective_green_reconciled: bool
    controller_cycle_sum_s: FiniteFloat = Field(ge=0)
    controller_cycle_reconciled: bool
    minimum_displayed_greens_met: bool
    provenance: ProvenanceCategory = ProvenanceCategory.CALCULATED
    design_step: int = 12

    @model_validator(mode="after")
    def validate_timeline(self) -> TimingPlan:
        if not self.intervals:
            raise ValueError("Timing plan requires intervals.")
        ordered = sorted(self.intervals, key=lambda item: item.sequence_index)
        if not math.isclose(ordered[0].start_s, 0.0, abs_tol=self.validation_tolerance_s):
            raise ValueError("Timing plan must start at zero.")
        for previous, current in zip(ordered, ordered[1:], strict=False):
            if not math.isclose(
                previous.end_s,
                current.start_s,
                abs_tol=self.validation_tolerance_s,
            ):
                raise ValueError("Timing intervals must be contiguous.")
        if not math.isclose(
            ordered[-1].end_s,
            self.cycle_s,
            abs_tol=self.validation_tolerance_s,
        ):
            raise ValueError("Timing plan must end at selected cycle.")
        if self.effective_green_reconciled != math.isclose(
            self.effective_green_sum_s,
            self.expected_effective_green_sum_s,
            abs_tol=self.validation_tolerance_s,
        ):
            raise ValueError("Effective-green reconciliation flag is inconsistent.")
        if self.controller_cycle_reconciled != math.isclose(
            self.controller_cycle_sum_s,
            self.cycle_s,
            abs_tol=self.validation_tolerance_s,
        ):
            raise ValueError("Controller-cycle reconciliation flag is inconsistent.")
        return self


class JunctionAssessment(EngineeringModel):
    methodology_id: NonEmptyStr
    methodology_version: NonEmptyStr
    design_status: NonEmptyStr = "preliminary_not_certified"
    scenario_id: NonEmptyStr
    source_run_id: NonEmptyStr
    demand: JunctionDemand
    lane_group_demand: list[LaneGroupDemand]
    saturation_flows: list[SaturationFlowResult]
    flow_ratios: list[LaneGroupFlowRatio]
    phase_critical_ratios: list[PhaseCriticalRatio]
    sum_critical_flow_ratios: FiniteFloat = Field(ge=0)
    lost_time: LostTimeResult
    reserve_capacity: ReserveCapacityResult
    cycle_selection: CycleSelection
    available_effective_green_s: FiniteFloat = Field(ge=0)
    phase_greens: list[PhaseGreenResult]
    phase_timings: list[PhaseTimingResult]
    capacities: list[LaneGroupCapacityResult]
    controlling_lane_group_id: NonEmptyStr
    maximum_degree_of_saturation: FiniteFloat = Field(ge=0)
    timing_plan: TimingPlan
    warnings: list[EngineeringWarning]
    assumptions: list[str]
    status: AssessmentStatus


class ScenarioAssessment(EngineeringModel):
    scenario_id: NonEmptyStr
    description: NonEmptyStr
    parent_aggregation_run_id: NonEmptyStr
    demand_multiplier: FiniteFloat = Field(gt=0)
    configuration_checksum: NonEmptyStr
    methodology_id: NonEmptyStr
    status: AssessmentStatus
    assessment: JunctionAssessment


class EngineeringSourceReference(EngineeringModel):
    source_run_id: NonEmptyStr
    source_run_directory: NonEmptyStr
    source_manifest_name: NonEmptyStr
    source_manifest_sha256: NonEmptyStr
    movement_demand_sha256: NonEmptyStr
    pcu_demand_sha256: NonEmptyStr
    interval_counts_sha256: NonEmptyStr


class EngineeringRunSummary(EngineeringModel):
    methodology_id: NonEmptyStr
    methodology_version: NonEmptyStr
    scenario_id: NonEmptyStr
    source_run_id: NonEmptyStr
    selected_interval_start_s: FiniteFloat = Field(ge=0)
    selected_interval_end_s: FiniteFloat = Field(gt=0)
    selected_demand_veh_h: FiniteFloat = Field(ge=0)
    selected_demand_pcu_h: FiniteFloat = Field(ge=0)
    unresolved_demand_pcu_h: FiniteFloat = Field(ge=0)
    lane_group_count: int = Field(ge=0)
    phase_count: int = Field(ge=0)
    saturation_flow_rows: int = Field(ge=0)
    flow_ratio_rows: int = Field(ge=0)
    sum_critical_flow_ratios: FiniteFloat = Field(ge=0)
    total_lost_time_s: FiniteFloat = Field(ge=0)
    maximum_practical_flow_ratio: FiniteFloat
    practical_flow_ratio: FiniteFloat
    reserve_capacity_percent: FiniteFloat | None
    optimum_cycle_s: FiniteFloat | None
    minimum_cycle_configured_s: FiniteFloat | None
    practical_cycle_configured_s: FiniteFloat | None
    selected_cycle_s: FiniteFloat = Field(gt=0)
    available_effective_green_s: FiniteFloat = Field(ge=0)
    phase_green_rows: int = Field(ge=0)
    capacity_rows: int = Field(ge=0)
    controlling_lane_group_id: NonEmptyStr
    maximum_degree_of_saturation: FiniteFloat = Field(ge=0)
    timing_plan_validation_status: NonEmptyStr
    warning_count: int = Field(ge=0)
    pedestrian_assessment_status: NonEmptyStr
    assumptions_count: int = Field(ge=0)
    artifact_row_counts: dict[str, int]
    configuration_sha256: NonEmptyStr
    status: AssessmentStatus
    warnings: list[str]


class EngineeringManifest(EngineeringModel):
    derived_run_id: NonEmptyStr
    parent_run_id: NonEmptyStr
    created_at_utc: NonEmptyStr
    methodology_id: NonEmptyStr
    methodology_version: NonEmptyStr
    software_version: NonEmptyStr
    scenario_id: NonEmptyStr
    design_status: NonEmptyStr
    perception_artifacts_reused: bool
    scene_artifacts_reused: bool
    event_artifacts_reused: bool
    aggregation_artifacts_reused: bool
    source_reference: NonEmptyStr
    resolved_engineering: NonEmptyStr
    engineering_configuration_sha256: NonEmptyStr
    engineering_summary: NonEmptyStr
    generated_artifacts: list[str]
    artifact_checksums: dict[str, str]
    schema_versions: dict[str, str]
    warnings: list[str]


__all__ = [
    "ENGINEERING_SCHEMA_VERSION",
    "AssessmentStatus",
    "CycleAlternative",
    "CycleSelection",
    "DesignDemand",
    "EngineeringAssumptions",
    "EngineeringLaneGroup",
    "EngineeringManifest",
    "EngineeringRunSummary",
    "EngineeringSourceReference",
    "EngineeringWarning",
    "JunctionAssessment",
    "JunctionDemand",
    "LaneGroupCapacityResult",
    "LaneGroupDemand",
    "LaneGroupFlowRatio",
    "LostTimeResult",
    "PhaseCriticalRatio",
    "PhaseGreenResult",
    "PhaseLostTime",
    "PhaseTimingResult",
    "ProvenanceCategory",
    "ReserveCapacityResult",
    "SaturationFlowResult",
    "ScenarioAssessment",
    "SignalPhase",
    "SignalPlan",
    "TimingInterval",
    "TimingPlan",
]
