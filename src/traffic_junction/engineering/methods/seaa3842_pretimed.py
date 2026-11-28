"""Preliminary, traceable SEAA3842/SAB3843 pre-timed assessment."""

from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from traffic_junction.domain.exceptions import EngineeringAssessmentError
from traffic_junction.engineering.models import (
    AssessmentStatus,
    CycleAlternative,
    CycleSelection,
    EngineeringAssumptions,
    EngineeringLaneGroup,
    EngineeringWarning,
    JunctionAssessment,
    JunctionDemand,
    LaneGroupCapacityResult,
    LaneGroupDemand,
    LaneGroupFlowRatio,
    LostTimeResult,
    PhaseCriticalRatio,
    PhaseGreenResult,
    PhaseLostTime,
    PhaseTimingResult,
    ProvenanceCategory,
    ReserveCapacityResult,
    SaturationFlowResult,
    SignalPlan,
    TimingInterval,
    TimingPlan,
)

_WIDTH_TABLE = {
    3.00: 1845.0,
    3.25: 1860.0,
    3.50: 1885.0,
    3.75: 1915.0,
    4.00: 1965.0,
    4.25: 2075.0,
    4.50: 2210.0,
    4.75: 2375.0,
    5.00: 2560.0,
    5.25: 2760.0,
}


def base_saturation_flow(
    width_m: float,
    source: str,
    table_policy: str = "exact",
    manual_value: float | None = None,
) -> tuple[float, str]:
    """Return course base saturation flow and traceable lookup detail."""

    if not math.isfinite(width_m) or width_m <= 0:
        raise EngineeringAssessmentError("Lane width must be finite and positive.")
    if source == "manually_entered":
        if manual_value is None or not math.isfinite(manual_value) or manual_value <= 0:
            raise EngineeringAssessmentError(
                "Manual base saturation flow must be finite and positive."
            )
        return manual_value, "manually_entered"
    if source == "course_width_equation":
        if width_m < 5.5:
            raise EngineeringAssessmentError(
                "Course width equation requires W >= 5.5 m."
            )
        return 525.0 * width_m, "S_base=525*W"
    if source != "course_width_table":
        raise EngineeringAssessmentError(
            f"Unsupported base saturation-flow source: {source}."
        )
    if width_m in _WIDTH_TABLE:
        return _WIDTH_TABLE[width_m], f"course_table_exact_W={width_m:.2f}"
    if table_policy != "linear_interpolation":
        raise EngineeringAssessmentError(
            f"Width {width_m:.3f} m is not an exact course-table value."
        )
    widths = sorted(_WIDTH_TABLE)
    if width_m < widths[0] or width_m > widths[-1]:
        raise EngineeringAssessmentError(
            f"Width {width_m:.3f} m is outside the interpolation range "
            "3.00–5.25 m."
        )
    lower = max(value for value in widths if value < width_m)
    upper = min(value for value in widths if value > width_m)
    fraction = (width_m - lower) / (upper - lower)
    value = _WIDTH_TABLE[lower] + fraction * (
        _WIDTH_TABLE[upper] - _WIDTH_TABLE[lower]
    )
    return value, f"linear_interpolation_W={lower:.2f}..{upper:.2f}"


def corrected_saturation_flow(
    base: float,
    lane: EngineeringLaneGroup,
) -> float:
    if base <= 0 or not math.isfinite(base):
        raise EngineeringAssessmentError("Base saturation flow must be positive.")
    if lane.lane_use == "mixed":
        if lane.right_turn_factor is None or lane.left_turn_factor is None:
            raise EngineeringAssessmentError(
                f"Mixed lane group {lane.lane_group_id!r} lacks turn factors."
            )
        corrected = (
            base
            * lane.right_turn_factor
            * lane.left_turn_factor
            * lane.gradient_factor
        )
    elif lane.lane_use.startswith("exclusive_"):
        if lane.turning_radius_factor is None:
            raise EngineeringAssessmentError(
                f"Exclusive lane group {lane.lane_group_id!r} lacks a "
                "turning-radius factor."
            )
        corrected = (
            base * lane.turning_radius_factor * lane.gradient_factor
        )
    else:
        if lane.right_turn_factor is None or lane.left_turn_factor is None:
            raise EngineeringAssessmentError(
                f"Lane group {lane.lane_group_id!r} lacks explicit factors."
            )
        corrected = (
            base
            * lane.right_turn_factor
            * lane.left_turn_factor
            * lane.gradient_factor
        )
    if corrected <= 0 or not math.isfinite(corrected):
        raise EngineeringAssessmentError(
            f"Corrected saturation flow for {lane.lane_group_id!r} is invalid."
        )
    return corrected


def optimum_cycle_s(sum_critical_ratios: float, total_lost_time_s: float) -> float | None:
    if sum_critical_ratios >= 1:
        return None
    denominator = 1.0 - sum_critical_ratios
    if denominator <= 1e-12:
        return None
    return (1.5 * total_lost_time_s + 5.0) / denominator


def _round_increment(value: float, increment: float) -> float:
    quotient = Decimal(str(value)) / Decimal(str(increment))
    units = quotient.to_integral_value(rounding=ROUND_HALF_UP)
    return float(units * Decimal(str(increment)))


def _required_float(
    values: dict[str, str | int | float | bool | None], key: str
) -> float:
    value = values.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise EngineeringAssessmentError(
            f"Engineering assumption {key!r} must be numeric."
        )
    return float(value)


def _warning(
    code: str,
    message: str,
    step: int,
    *,
    related_id: str | None = None,
    severity: str = "warning",
) -> EngineeringWarning:
    payload = f"{code}|{message}|{step}|{related_id}"
    identifier = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]
    return EngineeringWarning(
        warning_id=f"engineering_warning_{identifier}",
        code=code,
        message=message,
        severity=severity,
        design_step=step,
        related_id=related_id,
    )


class SEAA3842PreTimedSignalMethod:
    """Execute the documented twelve-step preliminary course workflow."""

    methodology_id = "seaa3842_pretimed"

    def assess(
        self,
        demand: JunctionDemand,
        geometry: list[EngineeringLaneGroup],
        signal_plan: SignalPlan,
        assumptions: EngineeringAssumptions,
    ) -> JunctionAssessment:
        warnings: list[EngineeringWarning] = []
        lane_demand, unresolved = self._lane_group_demand(
            demand, geometry, assumptions, warnings
        )
        if unresolved > 0 and bool(
            assumptions.movement_checks.get(
                "require_all_demand_assigned_to_lane_group", True
            )
        ):
            raise EngineeringAssessmentError(
                f"{unresolved:.6g} pcu/h of movement demand is unresolved."
            )
        lane_by_id = {lane.lane_group_id: lane for lane in geometry}
        threshold_value = assumptions.movement_checks.get(
            "substantial_turning_demand_fraction"
        )
        threshold = (
            float(threshold_value)
            if isinstance(threshold_value, (int, float))
            and not isinstance(threshold_value, bool)
            else None
        )
        for lane_row in lane_demand:
            lane = lane_by_id[lane_row.lane_group_id]
            turning_fraction = (
                lane_row.left_turn_fraction
                + lane_row.right_turn_fraction
                + lane_row.u_turn_fraction
            )
            if (
                lane.lane_use == "through_only"
                and threshold is not None
                and turning_fraction >= threshold
            ):
                warnings.append(
                    _warning(
                        "substantial_turning_demand_in_through_only_lane",
                        f"Turning share {turning_fraction:.6g} meets configured "
                        f"threshold {threshold:.6g}.",
                        4,
                        related_id=lane.lane_group_id,
                    )
                )
            permitted_fraction = {
                "exclusive_left": lane_row.left_turn_fraction,
                "exclusive_right": lane_row.right_turn_fraction,
                "exclusive_u_turn": lane_row.u_turn_fraction,
            }.get(lane.lane_use)
            if (
                permitted_fraction is not None
                and lane_row.demand_pcu_h > 0
                and permitted_fraction < 1.0 - 1e-9
            ):
                raise EngineeringAssessmentError(
                    f"Demand mapped to {lane.lane_group_id!r} is not permitted "
                    f"by lane use {lane.lane_use!r}."
                )
        pedestrian_status = assumptions.pedestrian_assessment_status
        if pedestrian_status not in {"assessed", "manually_entered"}:
            pedestrian_warning = _warning(
                "pedestrian_demand_not_assessed",
                "Pedestrian demand is not measured; compliance is not claimed.",
                4,
            )
            if (
                assumptions.movement_checks.get("pedestrian_policy")
                == "error_if_not_assessed"
            ):
                raise EngineeringAssessmentError(pedestrian_warning.message)
            warnings.append(pedestrian_warning)

        saturations = self._saturation_flows(
            geometry, assumptions.scenario_id
        )
        saturation_by_lane = {
            row.lane_group_id: row for row in saturations
        }
        demand_by_lane = {row.lane_group_id: row for row in lane_demand}
        ratios = [
            LaneGroupFlowRatio(
                scenario_id=assumptions.scenario_id,
                lane_group_id=lane.lane_group_id,
                demand_pcu_h=demand_by_lane[lane.lane_group_id].demand_pcu_h,
                corrected_saturation_flow_pcu_h=(
                    saturation_by_lane[
                        lane.lane_group_id
                    ].corrected_saturation_flow_pcu_h
                ),
                flow_ratio=(
                    demand_by_lane[lane.lane_group_id].demand_pcu_h
                    / saturation_by_lane[
                        lane.lane_group_id
                    ].corrected_saturation_flow_pcu_h
                ),
                zero_demand=math.isclose(
                    demand_by_lane[lane.lane_group_id].demand_pcu_h,
                    0.0,
                    abs_tol=1e-12,
                ),
            )
            for lane in geometry
        ]
        ratio_by_lane = {row.lane_group_id: row for row in ratios}
        critical: list[PhaseCriticalRatio] = []
        for phase in sorted(signal_plan.phases, key=lambda item: item.order):
            candidates = [ratio_by_lane[item] for item in phase.lane_group_ids]
            selected = sorted(
                candidates,
                key=lambda item: (-item.flow_ratio, item.lane_group_id),
            )[0]
            critical.append(
                PhaseCriticalRatio(
                    scenario_id=assumptions.scenario_id,
                    phase_id=phase.phase_id,
                    phase_order=phase.order,
                    critical_lane_group_id=selected.lane_group_id,
                    critical_flow_ratio=selected.flow_ratio,
                )
            )
        critical_sum = math.fsum(row.critical_flow_ratio for row in critical)
        if critical_sum >= 1:
            warnings.append(
                _warning(
                    "critical_flow_ratio_infeasible",
                    f"Y={critical_sum:.6g} is not below one.",
                    6,
                    severity="error",
                )
            )
        if math.isclose(critical_sum, 0.0, abs_tol=1e-12):
            raise EngineeringAssessmentError(
                "Y is zero; a demand-proportional signal assessment is unavailable."
            )
        lost_time = self._lost_time(signal_plan, assumptions.scenario_id)
        reserve = self._reserve_capacity(
            critical_sum, lost_time.total_lost_time_s, assumptions
        )
        if reserve.meets_criterion is False:
            warnings.append(
                _warning(
                    "reserve_capacity_unsatisfactory",
                    "Reserve capacity is below the configured criterion; "
                    "scenario revision is required.",
                    7,
                )
            )
        cycles = self._select_cycle(
            critical_sum, lost_time.total_lost_time_s, signal_plan, assumptions
        )
        available_green = cycles.selected_cycle_s - lost_time.total_lost_time_s
        phase_greens = self._allocate_greens(
            critical,
            signal_plan,
            available_green,
            assumptions,
        )
        phase_timings, timing_plan, timing_warnings = self._timing(
            phase_greens, signal_plan, cycles.selected_cycle_s, assumptions
        )
        warnings.extend(timing_warnings)
        capacities = self._capacities(
            geometry,
            lane_demand,
            saturations,
            phase_greens,
            signal_plan,
            cycles.selected_cycle_s,
            assumptions.scenario_id,
        )
        controlling = sorted(
            capacities,
            key=lambda item: (-item.degree_of_saturation, item.lane_group_id),
        )[0]
        capacities = [
            row.model_copy(
                update={
                    "controlling": row.lane_group_id
                    == controlling.lane_group_id
                }
            )
            for row in capacities
        ]
        status = (
            AssessmentStatus.INFEASIBLE
            if critical_sum >= 1
            or any(item.severity == "error" for item in warnings)
            else AssessmentStatus.PRELIMINARY
        )
        assumption_list = [
            "Lane widths are manually entered.",
            "Correction factors are configured assumptions.",
            "Cm and Cp are configured values, not calculated.",
            "The assessment is preliminary and not a certified design.",
        ]
        if pedestrian_status not in {"assessed", "manually_entered"}:
            assumption_list.append(
                "Pedestrian demand and clearance are unavailable."
            )
        return JunctionAssessment(
            methodology_id=self.methodology_id,
            methodology_version=assumptions.methodology_version,
            scenario_id=assumptions.scenario_id,
            source_run_id=demand.source_run_id,
            demand=demand.model_copy(
                update={"unresolved_demand_pcu_h": unresolved}
            ),
            lane_group_demand=lane_demand,
            saturation_flows=saturations,
            flow_ratios=ratios,
            phase_critical_ratios=critical,
            sum_critical_flow_ratios=critical_sum,
            lost_time=lost_time,
            reserve_capacity=reserve,
            cycle_selection=cycles,
            available_effective_green_s=available_green,
            phase_greens=phase_greens,
            phase_timings=phase_timings,
            capacities=capacities,
            controlling_lane_group_id=controlling.lane_group_id,
            maximum_degree_of_saturation=controlling.degree_of_saturation,
            timing_plan=timing_plan,
            warnings=warnings,
            assumptions=assumption_list,
            status=status,
        )

    def _lane_group_demand(
        self,
        demand: JunctionDemand,
        geometry: list[EngineeringLaneGroup],
        assumptions: EngineeringAssumptions,
        warnings: list[EngineeringWarning],
    ) -> tuple[list[LaneGroupDemand], float]:
        movement_to_lanes: defaultdict[
            str, list[tuple[EngineeringLaneGroup, float]]
        ] = defaultdict(list)
        for lane in geometry:
            for movement_id, fraction in lane.movement_allocation_fractions.items():
                movement_to_lanes[movement_id].append((lane, fraction))
        demand_by_movement = {
            movement.movement_definition_id: movement
            for movement in demand.movements
        }
        unresolved = math.fsum(
            movement.demand_rate_pcu_h
            for movement in demand.movements
            if movement.movement_definition_id not in movement_to_lanes
        )
        if unresolved > 0:
            warnings.append(
                _warning(
                    "unresolved_movement_demand",
                    f"{unresolved:.6g} pcu/h has no lane-group mapping.",
                    4,
                )
            )
        output: list[LaneGroupDemand] = []
        for lane in geometry:
            assigned = [
                (
                    demand_by_movement[movement_id],
                    fraction,
                )
                for movement_id, fraction
                in lane.movement_allocation_fractions.items()
                if movement_id in demand_by_movement
            ]
            pcu = math.fsum(
                movement.demand_rate_pcu_h * fraction
                for movement, fraction in assigned
            ) * assumptions.demand_multiplier
            vehicles = math.fsum(
                movement.demand_veh_h * fraction
                for movement, fraction in assigned
            ) * assumptions.demand_multiplier
            type_pcu: defaultdict[str, float] = defaultdict(float)
            for movement, fraction in assigned:
                type_pcu[movement.movement_type] += (
                    movement.demand_rate_pcu_h
                    * fraction
                    * assumptions.demand_multiplier
                )
            denominator = pcu
            output.append(
                LaneGroupDemand(
                    scenario_id=assumptions.scenario_id,
                    lane_group_id=lane.lane_group_id,
                    approach_id=lane.approach_id,
                    movement_definition_ids=lane.movement_definition_ids,
                    demand_pcu_h=pcu,
                    demand_veh_h=vehicles,
                    left_turn_fraction=(
                        type_pcu["left"] / denominator if denominator else 0
                    ),
                    through_fraction=(
                        type_pcu["through"] / denominator if denominator else 0
                    ),
                    right_turn_fraction=(
                        type_pcu["right"] / denominator if denominator else 0
                    ),
                    u_turn_fraction=(
                        type_pcu["u_turn"] / denominator if denominator else 0
                    ),
                    demand_source="stage6_selected_movement_demand",
                )
            )
        return output, unresolved

    def _saturation_flows(
        self,
        geometry: list[EngineeringLaneGroup],
        scenario_id: str,
    ) -> list[SaturationFlowResult]:
        output: list[SaturationFlowResult] = []
        for lane in geometry:
            base, detail = base_saturation_flow(
                lane.width_m,
                lane.base_saturation_flow_source,
                lane.width_table_policy,
                lane.manual_base_saturation_flow_pcu_h,
            )
            corrected = corrected_saturation_flow(base, lane)
            output.append(
                SaturationFlowResult(
                    scenario_id=scenario_id,
                    lane_group_id=lane.lane_group_id,
                    width_m=lane.width_m,
                    base_method=lane.base_saturation_flow_source,
                    base_method_detail=detail,
                    base_saturation_flow_pcu_h=base,
                    right_turn_factor=lane.right_turn_factor,
                    left_turn_factor=lane.left_turn_factor,
                    turning_radius_factor=lane.turning_radius_factor,
                    gradient_factor=lane.gradient_factor,
                    corrected_saturation_flow_pcu_h=corrected,
                    factor_source=lane.factor_source,
                    lane_use=lane.lane_use,
                )
            )
        return output

    def _lost_time(
        self, signal_plan: SignalPlan, scenario_id: str
    ) -> LostTimeResult:
        rows = [
            PhaseLostTime(
                phase_id=phase.phase_id,
                amber_s=phase.amber_s,
                all_red_s=phase.all_red_s,
                intergreen_s=phase.amber_s + phase.all_red_s,
                startup_lost_time_s=phase.startup_lost_time_s,
                phase_lost_time_s=(
                    phase.all_red_s + phase.startup_lost_time_s
                ),
            )
            for phase in sorted(signal_plan.phases, key=lambda item: item.order)
        ]
        return LostTimeResult(
            scenario_id=scenario_id,
            phases=rows,
            total_lost_time_s=math.fsum(
                row.phase_lost_time_s for row in rows
            ),
        )

    def _reserve_capacity(
        self,
        critical_sum: float,
        lost_time_s: float,
        assumptions: EngineeringAssumptions,
    ) -> ReserveCapacityResult:
        maximum_cycle = _required_float(
            assumptions.reserve_capacity, "practical_maximum_cycle_s"
        )
        factor = _required_float(
            assumptions.reserve_capacity, "practical_capacity_factor"
        )
        criterion = _required_float(
            assumptions.reserve_capacity,
            "minimum_acceptable_reserve_capacity_percent",
        )
        maximum_ratio = 1.0 - lost_time_s / maximum_cycle
        practical_ratio = factor * maximum_ratio
        reserve = (
            (practical_ratio - critical_sum) / critical_sum * 100.0
            if critical_sum > 0
            else None
        )
        meets = reserve >= criterion if reserve is not None else None
        return ReserveCapacityResult(
            scenario_id=assumptions.scenario_id,
            sum_critical_flow_ratios=critical_sum,
            total_lost_time_s=lost_time_s,
            practical_maximum_cycle_s=maximum_cycle,
            maximum_practical_flow_ratio=maximum_ratio,
            practical_flow_ratio=practical_ratio,
            reserve_capacity_percent=reserve,
            minimum_acceptable_reserve_capacity_percent=criterion,
            meets_criterion=meets,
            status=(
                AssessmentStatus.FEASIBLE
                if meets
                else AssessmentStatus.INFEASIBLE
            ),
        )

    def _select_cycle(
        self,
        critical_sum: float,
        lost_time_s: float,
        signal_plan: SignalPlan,
        assumptions: EngineeringAssumptions,
    ) -> CycleSelection:
        values = assumptions.cycle_selection
        optimum = optimum_cycle_s(critical_sum, lost_time_s)
        increment = _required_float(values, "rounding_increment_s")
        rounded_optimum = (
            _round_increment(optimum, increment)
            if optimum is not None
            else None
        )
        minimum = (
            _required_float(values, "minimum_cycle_s")
            if values.get("minimum_cycle_s") is not None
            else None
        )
        practical = (
            _required_float(values, "practical_cycle_s")
            if values.get("practical_cycle_s") is not None
            else None
        )
        maximum = _required_float(values, "maximum_cycle_s")
        explicit = (
            _required_float(values, "selected_cycle_s")
            if values.get("selected_cycle_s") is not None
            else None
        )
        policy = str(values["selection_policy"])
        rationale: list[str] = []
        if policy == "explicitly_selected":
            assert explicit is not None
            selected = explicit
            rationale.append("Used explicitly configured operating cycle.")
        elif policy == "practical_cycle":
            assert practical is not None
            selected = practical
            rationale.append("Used configured practical cycle Cp.")
        elif policy == "minimum_feasible_cycle":
            selected = lost_time_s + math.fsum(
                phase.minimum_effective_green_s
                for phase in signal_plan.phases
            )
            if minimum is not None:
                selected = max(selected, minimum)
            selected = _round_increment(selected, increment)
            rationale.append("Selected minimum cycle satisfying timing components.")
        else:
            if rounded_optimum is None:
                raise EngineeringAssessmentError(
                    "Optimum cycle is unavailable for Y >= 1; choose an "
                    "explicit or configured practical-cycle policy."
                )
            selected = rounded_optimum
            rationale.append(f"Rounded Co to {increment:g}-second increment.")
            if policy == "rounded_optimum_within_bounds":
                if minimum is not None and selected < minimum:
                    selected = minimum
                    rationale.append("Raised C to configured minimum Cm.")
                upper = min(maximum, practical) if practical is not None else maximum
                if selected > upper:
                    selected = upper
                    rationale.append("Lowered C to configured practical/maximum bound.")
        if selected > maximum:
            raise EngineeringAssessmentError(
                "Selected cycle exceeds configured maximum cycle."
            )
        required = lost_time_s + math.fsum(
            phase.minimum_effective_green_s for phase in signal_plan.phases
        )
        if selected + 1e-9 < required:
            raise EngineeringAssessmentError(
                "Selected cycle cannot satisfy lost time and minimum greens."
            )
        return CycleSelection(
            scenario_id=assumptions.scenario_id,
            optimum_cycle=CycleAlternative(
                name="Co",
                value_s=rounded_optimum,
                unrounded_value_s=optimum,
                provenance=(
                    ProvenanceCategory.CALCULATED
                    if optimum is not None
                    else ProvenanceCategory.UNAVAILABLE
                ),
                status=(
                    AssessmentStatus.FEASIBLE
                    if optimum is not None
                    else AssessmentStatus.UNAVAILABLE
                ),
                method_id="Co=(1.5L+5)/(1-Y)",
            ),
            minimum_cycle=CycleAlternative(
                name="Cm",
                value_s=minimum,
                provenance=(
                    ProvenanceCategory.CONFIGURED
                    if minimum is not None
                    else ProvenanceCategory.UNAVAILABLE
                ),
                status=(
                    AssessmentStatus.PRELIMINARY
                    if minimum is not None
                    else AssessmentStatus.UNAVAILABLE
                ),
                method_id="configured_not_calculated",
            ),
            practical_cycle=CycleAlternative(
                name="Cp",
                value_s=practical,
                provenance=(
                    ProvenanceCategory.CONFIGURED
                    if practical is not None
                    else ProvenanceCategory.UNAVAILABLE
                ),
                status=(
                    AssessmentStatus.PRELIMINARY
                    if practical is not None
                    else AssessmentStatus.UNAVAILABLE
                ),
                method_id="configured_not_calculated",
            ),
            maximum_cycle=CycleAlternative(
                name="maximum_cycle",
                value_s=maximum,
                provenance=ProvenanceCategory.CONFIGURED,
                status=AssessmentStatus.PRELIMINARY,
                method_id="configured_bound",
            ),
            selected_cycle_s=selected,
            selection_policy=policy,
            selection_rationale=rationale,
            user_override=policy == "explicitly_selected",
        )

    def _allocate_greens(
        self,
        critical: list[PhaseCriticalRatio],
        signal_plan: SignalPlan,
        available: float,
        assumptions: EngineeringAssumptions,
    ) -> list[PhaseGreenResult]:
        if available <= 0:
            raise EngineeringAssessmentError(
                "Available effective green must be positive."
            )
        phase_by_id = {phase.phase_id: phase for phase in signal_plan.phases}
        ratio_sum = math.fsum(item.critical_flow_ratio for item in critical)
        proportional = {
            item.phase_id: item.critical_flow_ratio * available / ratio_sum
            for item in critical
        }
        selected = dict(proportional)
        fixed: set[str] = set()
        while True:
            new_fixed = {
                item.phase_id
                for item in critical
                if item.phase_id not in fixed
                and selected[item.phase_id]
                < phase_by_id[item.phase_id].minimum_effective_green_s
            }
            if not new_fixed:
                break
            fixed.update(new_fixed)
            fixed_total = math.fsum(
                phase_by_id[phase_id].minimum_effective_green_s
                for phase_id in fixed
            )
            if fixed_total > available + 1e-9:
                raise EngineeringAssessmentError(
                    "Minimum effective greens exceed available green."
                )
            remaining = [item for item in critical if item.phase_id not in fixed]
            remaining_ratio = math.fsum(
                item.critical_flow_ratio for item in remaining
            )
            if remaining and remaining_ratio <= 0:
                raise EngineeringAssessmentError(
                    "Minimum-green redistribution has no positive critical ratio."
                )
            for phase_id in fixed:
                selected[phase_id] = phase_by_id[
                    phase_id
                ].minimum_effective_green_s
            for item in remaining:
                selected[item.phase_id] = (
                    (available - fixed_total)
                    * item.critical_flow_ratio
                    / remaining_ratio
                )
        if not math.isclose(
            math.fsum(selected.values()), available, abs_tol=1e-7
        ):
            raise EngineeringAssessmentError(
                "Effective-green allocation does not reconcile with C-L."
            )
        increment = _required_float(
            assumptions.cycle_selection, "green_rounding_increment_s"
        )
        rounded = {
            phase_id: _round_increment(value, increment)
            for phase_id, value in selected.items()
        }
        residual = available - math.fsum(rounded.values())
        first_phase = min(critical, key=lambda item: item.phase_order).phase_id
        rounded[first_phase] += residual
        output: list[PhaseGreenResult] = []
        for item in sorted(critical, key=lambda row: row.phase_order):
            output.append(
                PhaseGreenResult(
                    scenario_id=assumptions.scenario_id,
                    phase_id=item.phase_id,
                    phase_order=item.phase_order,
                    critical_lane_group_id=item.critical_lane_group_id,
                    critical_flow_ratio=item.critical_flow_ratio,
                    proportional_effective_green_s=proportional[item.phase_id],
                    minimum_effective_green_s=phase_by_id[
                        item.phase_id
                    ].minimum_effective_green_s,
                    selected_effective_green_s=selected[item.phase_id],
                    rounded_effective_green_s=rounded[item.phase_id],
                    rounding_adjustment_s=(
                        rounded[item.phase_id] - selected[item.phase_id]
                    ),
                )
            )
        return output

    def _timing(
        self,
        greens: list[PhaseGreenResult],
        signal_plan: SignalPlan,
        cycle_s: float,
        assumptions: EngineeringAssumptions,
    ) -> tuple[
        list[PhaseTimingResult],
        TimingPlan,
        list[EngineeringWarning],
    ]:
        phase_by_id = {phase.phase_id: phase for phase in signal_plan.phases}
        timings: list[PhaseTimingResult] = []
        intervals: list[TimingInterval] = []
        warnings: list[EngineeringWarning] = []
        cursor = 0.0
        sequence = 0
        for green in sorted(greens, key=lambda item: item.phase_order):
            phase = phase_by_id[green.phase_id]
            actual_allocation = (
                green.rounded_effective_green_s
                + phase.startup_lost_time_s
                + phase.all_red_s
            )
            displayed = (
                actual_allocation
                - phase.amber_s
                - phase.all_red_s
            )
            if displayed < -1e-9:
                raise EngineeringAssessmentError(
                    f"Derived displayed green for {phase.phase_id!r} is negative "
                    f"({displayed:.6g} s). Revise C, phase allocation, phase plan, "
                    "or geometry."
                )
            displayed = max(0.0, displayed)
            deficit = max(0.0, phase.minimum_displayed_green_s - displayed)
            meets_minimum = deficit <= 1e-7
            if not meets_minimum:
                warnings.append(
                    _warning(
                        "minimum_displayed_green_infeasible",
                        f"Phase {phase.phase_id!r} displayed green is "
                        f"{displayed:.6g} s, below Kmin="
                        f"{phase.minimum_displayed_green_s:.6g} s by "
                        f"{deficit:.6g} s. Revise C, phase allocation, phase "
                        "plan, or geometry.",
                        10,
                        severity="error",
                        related_id=phase.phase_id,
                    )
                )
            timings.append(
                PhaseTimingResult(
                    scenario_id=assumptions.scenario_id,
                    phase_id=phase.phase_id,
                    phase_order=phase.order,
                    effective_green_s=green.rounded_effective_green_s,
                    actual_phase_allocation_s=actual_allocation,
                    displayed_green_s=displayed,
                    amber_s=phase.amber_s,
                    all_red_s=phase.all_red_s,
                    intergreen_s=phase.amber_s + phase.all_red_s,
                    startup_lost_time_s=phase.startup_lost_time_s,
                    effective_red_s=cycle_s
                    - green.rounded_effective_green_s,
                    minimum_displayed_green_s=phase.minimum_displayed_green_s,
                    displayed_green_deficit_s=deficit,
                    meets_minimum_displayed_green=meets_minimum,
                    conversion_policy=(
                        "GN=gN+startup_lost+all_red;"
                        "KN=GN-amber-all_red=gN+startup_lost-amber"
                    ),
                )
            )
            for state, duration in (
                ("displayed_green", displayed),
                ("amber", phase.amber_s),
                ("all_red", phase.all_red_s),
            ):
                end = cursor + duration
                intervals.append(
                    TimingInterval(
                        scenario_id=assumptions.scenario_id,
                        phase_id=phase.phase_id,
                        sequence_index=sequence,
                        signal_state=state,
                        start_s=cursor,
                        end_s=end,
                        duration_s=duration,
                        cycle_s=cycle_s,
                    )
                )
                cursor = end
                sequence += 1
        residual = cycle_s - cursor
        if abs(residual) > 1e-7:
            raise EngineeringAssessmentError(
                f"Timing diagram differs from C by {residual:.9g} s."
            )
        effective_sum = math.fsum(
            item.effective_green_s for item in timings
        )
        total_lost = math.fsum(
            item.all_red_s + item.startup_lost_time_s
            for item in timings
        )
        expected_effective = cycle_s - total_lost
        controller_sum = math.fsum(
            item.displayed_green_s + item.amber_s + item.all_red_s
            for item in timings
        )
        effective_reconciled = math.isclose(
            effective_sum, expected_effective, abs_tol=1e-7
        )
        controller_reconciled = math.isclose(
            controller_sum, cycle_s, abs_tol=1e-7
        )
        minimums_met = all(
            item.meets_minimum_displayed_green for item in timings
        )
        plan = TimingPlan(
            scenario_id=assumptions.scenario_id,
            methodology_id=self.methodology_id,
            cycle_s=cycle_s,
            phase_timings=timings,
            intervals=intervals,
            validation_status=(
                "valid"
                if effective_reconciled
                and controller_reconciled
                and minimums_met
                else "infeasible"
            ),
            validation_tolerance_s=1e-7,
            effective_green_sum_s=effective_sum,
            expected_effective_green_sum_s=expected_effective,
            effective_green_reconciled=effective_reconciled,
            controller_cycle_sum_s=controller_sum,
            controller_cycle_reconciled=controller_reconciled,
            minimum_displayed_greens_met=minimums_met,
        )
        return timings, plan, warnings

    def _capacities(
        self,
        geometry: list[EngineeringLaneGroup],
        lane_demand: list[LaneGroupDemand],
        saturations: list[SaturationFlowResult],
        greens: list[PhaseGreenResult],
        signal_plan: SignalPlan,
        cycle_s: float,
        scenario_id: str,
    ) -> list[LaneGroupCapacityResult]:
        demand_by_lane = {row.lane_group_id: row for row in lane_demand}
        saturation_by_lane = {
            row.lane_group_id: row for row in saturations
        }
        green_by_phase = {
            row.phase_id: row.rounded_effective_green_s for row in greens
        }
        phases_by_lane: defaultdict[str, list[str]] = defaultdict(list)
        for phase in signal_plan.phases:
            for lane_group_id in phase.lane_group_ids:
                phases_by_lane[lane_group_id].append(phase.phase_id)
        output: list[LaneGroupCapacityResult] = []
        for lane in geometry:
            phase_ids = sorted(phases_by_lane[lane.lane_group_id])
            effective = math.fsum(
                green_by_phase[phase_id] for phase_id in phase_ids
            )
            saturation = saturation_by_lane[
                lane.lane_group_id
            ].corrected_saturation_flow_pcu_h
            capacity = saturation * effective / cycle_s
            if capacity <= 0 or not math.isfinite(capacity):
                raise EngineeringAssessmentError(
                    f"Capacity for {lane.lane_group_id!r} is nonpositive."
                )
            lane_flow = demand_by_lane[lane.lane_group_id].demand_pcu_h
            degree = lane_flow / capacity
            output.append(
                LaneGroupCapacityResult(
                    scenario_id=scenario_id,
                    lane_group_id=lane.lane_group_id,
                    phase_id="|".join(phase_ids),
                    demand_pcu_h=lane_flow,
                    corrected_saturation_flow_pcu_h=saturation,
                    effective_green_s=effective,
                    selected_cycle_s=cycle_s,
                    capacity_pcu_h=capacity,
                    degree_of_saturation=degree,
                    volume_capacity_ratio=degree,
                    status=(
                        "under_saturated"
                        if degree < 1
                        else (
                            "at_capacity"
                            if math.isclose(degree, 1.0, abs_tol=1e-9)
                            else "over_saturated"
                        )
                    ),
                )
            )
        return output


__all__ = [
    "SEAA3842PreTimedSignalMethod",
    "base_saturation_flow",
    "corrected_saturation_flow",
    "optimum_cycle_s",
]
