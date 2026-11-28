"""Convert strict configuration into method-neutral engineering inputs."""

from __future__ import annotations

from traffic_junction.engineering.configuration import (
    EngineeringAssessmentConfiguration,
)
from traffic_junction.engineering.models import (
    EngineeringAssumptions,
    EngineeringLaneGroup,
    SignalPhase,
    SignalPlan,
)


def build_method_inputs(
    configuration: EngineeringAssessmentConfiguration,
) -> tuple[list[EngineeringLaneGroup], SignalPlan, EngineeringAssumptions]:
    geometry = [
        EngineeringLaneGroup(
            lane_group_id=item.id,
            approach_id=item.approach_id,
            scene_lane_ids=item.scene_lane_ids,
            movement_definition_ids=[
                allocation.movement_definition_id
                for allocation in item.movement_allocations
            ],
            movement_allocation_fractions={
                allocation.movement_definition_id: allocation.fraction
                for allocation in item.movement_allocations
            },
            width_m=item.width_m,
            gradient_percent=item.gradient_percent,
            lane_use=item.lane_use,
            base_saturation_flow_source=item.base_saturation_flow_source,
            width_table_policy=item.width_table_policy,
            manual_base_saturation_flow_pcu_h=(
                item.manual_base_saturation_flow_pcu_h
            ),
            right_turn_factor=item.right_turn_factor,
            left_turn_factor=item.left_turn_factor,
            gradient_factor=item.gradient_factor or 1.0,
            turning_radius_factor=item.turning_radius_factor,
            factor_source=item.factor_source,
        )
        for item in configuration.lane_groups
    ]
    signal_plan = SignalPlan(
        phases=[
            SignalPhase(
                phase_id=item.id,
                order=item.order,
                lane_group_ids=item.lane_group_ids,
                amber_s=item.amber_s,
                all_red_s=item.all_red_s,
                startup_lost_time_s=item.startup_lost_time_s,
                minimum_effective_green_s=item.minimum_effective_green_s,
                minimum_displayed_green_s=item.minimum_displayed_green_s,
            )
            for item in configuration.phases
        ],
    )
    assumptions = EngineeringAssumptions(
        methodology_id=configuration.methodology.id,
        methodology_version=configuration.methodology.version,
        scenario_id=configuration.scenario.scenario_id,
        scenario_description=configuration.scenario.description,
        demand_multiplier=configuration.scenario.demand_multiplier,
        pedestrian_assessment_status=(
            configuration.junction.pedestrian_assessment_status
        ),
        cycle_selection=configuration.cycle_selection.model_dump(mode="json"),
        reserve_capacity=configuration.reserve_capacity.model_dump(mode="json"),
        movement_checks=configuration.movement_checks.model_dump(mode="json"),
    )
    return geometry, signal_plan, assumptions


__all__ = ["build_method_inputs"]
