"""Hand calculations and boundary tests for Stage 7 engineering."""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from pydantic import ValidationError

from traffic_junction.aggregation.models import (
    CrossingIntervalCount,
    FlowRateBasis,
    MovementDemand,
    PcuDemand,
)
from traffic_junction.domain.enums import (
    MovementStatus,
    MovementType,
    VehicleClass,
)
from traffic_junction.domain.exceptions import EngineeringAssessmentError
from traffic_junction.engineering.configuration import (
    DesignPeriodConfiguration,
    EngineeringAssessmentConfiguration,
    load_engineering_assessment_configuration,
)
from traffic_junction.engineering.demand_selection import select_design_demand
from traffic_junction.engineering.inputs import build_method_inputs
from traffic_junction.engineering.methods.seaa3842_pretimed import (
    SEAA3842PreTimedSignalMethod,
    base_saturation_flow,
    corrected_saturation_flow,
    optimum_cycle_s,
)
from traffic_junction.engineering.models import (
    AssessmentStatus,
    DesignDemand,
    JunctionDemand,
)
from traffic_junction.reporting.timing_diagram import write_timing_diagram

ROOT = Path(__file__).parents[2]
EXAMPLE = ROOT / "configs" / "engineering" / "seaa3842_pretimed.yaml"


@pytest.mark.parametrize(
    ("width", "expected"),
    [
        (3.00, 1845.0),
        (3.25, 1860.0),
        (3.50, 1885.0),
        (3.75, 1915.0),
        (4.00, 1965.0),
        (4.25, 2075.0),
        (4.50, 2210.0),
        (4.75, 2375.0),
        (5.00, 2560.0),
        (5.25, 2760.0),
    ],
)
def test_course_width_table_exact(width: float, expected: float) -> None:
    actual, detail = base_saturation_flow(
        width, "course_width_table", "exact"
    )
    assert actual == expected
    assert "course_table_exact" in detail


def test_width_equation_interpolation_manual_and_rejections() -> None:
    assert base_saturation_flow(5.5, "course_width_equation")[0] == 2887.5
    assert base_saturation_flow(6.0, "course_width_equation")[0] == 3150.0
    assert base_saturation_flow(
        3.125, "course_width_table", "linear_interpolation"
    )[0] == 1852.5
    assert base_saturation_flow(
        2.5, "manually_entered", manual_value=1700
    )[0] == 1700
    with pytest.raises(EngineeringAssessmentError, match="not an exact"):
        base_saturation_flow(3.125, "course_width_table")
    with pytest.raises(EngineeringAssessmentError, match="outside"):
        base_saturation_flow(
            5.4, "course_width_table", "linear_interpolation"
        )
    with pytest.raises(EngineeringAssessmentError, match="W >= 5.5"):
        base_saturation_flow(5.25, "course_width_equation")


def test_corrected_saturation_mixed_and_exclusive() -> None:
    configuration = load_engineering_assessment_configuration(EXAMPLE)
    geometry, _, _ = build_method_inputs(configuration)
    mixed = geometry[0].model_copy(
        update={
            "right_turn_factor": 0.9,
            "left_turn_factor": 0.8,
            "gradient_factor": 0.95,
        }
    )
    assert corrected_saturation_flow(2000, mixed) == pytest.approx(1368)
    exclusive = mixed.model_copy(
        update={
            "lane_use": "exclusive_right",
            "turning_radius_factor": 0.75,
        }
    )
    assert corrected_saturation_flow(2000, exclusive) == pytest.approx(1425)
    missing = exclusive.model_copy(update={"turning_radius_factor": None})
    with pytest.raises(EngineeringAssessmentError, match="turning-radius"):
        corrected_saturation_flow(2000, missing)


def _movement(
    index: int,
    start: float,
    rate: float,
    *,
    partial: bool = False,
    movement_id: str = "movement-1",
) -> MovementDemand:
    return MovementDemand(
        run_id="stage6",
        interval_duration_s=900,
        interval_index=index,
        interval_start_s=start,
        interval_end_s=start + 900,
        coverage_s=450 if partial else 900,
        coverage_fraction=0.5 if partial else 1,
        is_partial=partial,
        movement_definition_id=movement_id,
        origin_zone_id="origin",
        destination_zone_id="destination",
        origin_approach_id="approach",
        destination_approach_id="exit",
        movement_type=MovementType.THROUGH,
        vehicle_class=VehicleClass.CAR,
        movement_status_scope=MovementStatus.COMPLETE,
        observed_count=round(rate / 4),
        equivalent_flow_rate_veh_h=rate,
        flow_rate_basis=FlowRateBasis.COMPLETE_INTERVAL,
    )


def _pcu(
    index: int, rate: float, *, movement_id: str = "movement-1"
) -> PcuDemand:
    return PcuDemand(
        run_id="stage6",
        grouping_type="movement",
        dimension_scope=movement_id,
        interval_duration_s=900,
        interval_index=index,
        movement_definition_id=movement_id,
        vehicle_class=VehicleClass.CAR,
        vehicle_count=round(rate / 4),
        pcu_factor=1,
        pcu_contribution=rate / 4,
        truck_sensitivity_factor=1,
        truck_sensitivity_contribution=rate / 4,
        equivalent_flow_rate_pcu_h=rate,
        excluded_from_pcu=False,
        roadway_context="urban",
        pcu_methodology_id="test_pcu",
    )


def _total_interval(index: int, start: float) -> CrossingIntervalCount:
    return CrossingIntervalCount(
        run_id="stage6",
        interval_duration_s=900,
        interval_index=index,
        interval_start_s=start,
        interval_end_s=start + 900,
        observed_start_s=start,
        observed_end_s=start + 900,
        coverage_s=900,
        coverage_fraction=1,
        is_partial=False,
        aggregation_level="total",
        dimension_scope="total",
        observed_count=1,
        equivalent_flow_rate_veh_h=4,
        flow_rate_basis=FlowRateBasis.COMPLETE_INTERVAL,
    )


def test_peak_complete_interval_and_tie_policy() -> None:
    movements = [_movement(0, 0, 100), _movement(1, 900, 100)]
    result = select_design_demand(
        movements,
        [_pcu(0, 120), _pcu(1, 120)],
        DesignPeriodConfiguration(),
    )
    assert result.interval_index == 0
    assert result.total_demand_veh_h == 100
    assert result.total_demand_pcu_h == 120
    assert result.movements[0].pcu_demand == 30
    assert result.movements[0].provenance.value == "observed"


def test_explicit_interval_and_partial_rejection() -> None:
    configuration = DesignPeriodConfiguration(
        selection_method="explicitly_selected_interval",
        selected_interval_start_s=900,
    )
    selected = select_design_demand(
        [_movement(0, 0, 100), _movement(1, 900, 200)],
        [_pcu(0, 100), _pcu(1, 200)],
        configuration,
    )
    assert selected.interval_index == 1
    with pytest.raises(EngineeringAssessmentError, match="No eligible complete"):
        select_design_demand(
            [_movement(1, 900, 200, partial=True)],
            [_pcu(1, 200)],
            configuration,
        )


def test_unconfigured_complete_movement_is_preserved_for_resolution() -> None:
    movement = _movement(0, 0, 80).model_copy(
        update={
            "movement_definition_id": None,
            "movement_status_scope": MovementStatus.UNCONFIGURED,
            "origin_zone_id": "entry-x",
            "destination_zone_id": "exit-y",
        }
    )
    pcu = _pcu(0, 90).model_copy(
        update={
            "movement_definition_id": None,
            "dimension_scope": "entry-x->exit-y",
        }
    )
    selected = select_design_demand(
        [movement], [pcu], DesignPeriodConfiguration()
    )
    assert selected.movements[0].movement_definition_id == "entry-x->exit-y"
    assert selected.movements[0].demand_rate_pcu_h == 90


def test_whole_observation_average_requires_and_uses_complete_coverage() -> None:
    configuration = DesignPeriodConfiguration(
        selection_method="whole_observation_average"
    )
    movements = [_movement(0, 0, 100), _movement(1, 900, 200)]
    pcu = [_pcu(0, 120), _pcu(1, 240)]
    with pytest.raises(
        EngineeringAssessmentError, match="requires canonical interval coverage"
    ):
        select_design_demand(movements, pcu, configuration)
    selected = select_design_demand(
        movements,
        pcu,
        configuration,
        [_total_interval(0, 0), _total_interval(1, 900)],
    )
    assert selected.total_demand_veh_h == 150
    assert selected.total_demand_pcu_h == 180
    assert selected.interval_start_s == 0
    assert selected.interval_end_s == 1800


def test_strict_configuration_references_and_phase_counts() -> None:
    data = load_engineering_assessment_configuration(EXAMPLE).model_dump()
    data["phases"][1]["order"] = 1
    with pytest.raises(ValidationError, match="unique and contiguous"):
        EngineeringAssessmentConfiguration.model_validate(data)
    data = load_engineering_assessment_configuration(EXAMPLE).model_dump()
    data["phases"] = data["phases"][:1]
    with pytest.raises(ValidationError):
        EngineeringAssessmentConfiguration.model_validate(data)
    data = load_engineering_assessment_configuration(EXAMPLE).model_dump()
    data["lane_groups"][0]["approach_id"] = "missing"
    with pytest.raises(ValidationError, match="Unknown approach"):
        EngineeringAssessmentConfiguration.model_validate(data)


def _worked_demand() -> JunctionDemand:
    ids = [
        "north_to_south",
        "south_to_north",
        "east_to_west",
        "west_to_east",
    ]
    rates = [400.0, 350.0, 300.0, 250.0]
    rows = [
        DesignDemand(
            source_run_id="synthetic-worked-example",
            interval_duration_s=900,
            interval_index=0,
            interval_start_s=0,
            interval_end_s=900,
            selection_method="peak_complete_interval",
            movement_definition_id=movement_id,
            movement_type="through",
            vehicle_count=rate / 4,
            demand_veh_h=rate,
            pcu_demand=rate / 4,
            demand_rate_pcu_h=rate,
            source_artifact="independent_hand_fixture",
        )
        for movement_id, rate in zip(ids, rates, strict=True)
    ]
    return JunctionDemand(
        source_run_id="synthetic-worked-example",
        interval_duration_s=900,
        interval_index=0,
        interval_start_s=0,
        interval_end_s=900,
        selection_method="peak_complete_interval",
        selection_rationale="Independent deterministic fixture.",
        movements=rows,
        total_demand_veh_h=1300,
        total_demand_pcu_h=1300,
    )


def test_independent_hand_calculation_and_timing(tmp_path: Path) -> None:
    configuration = load_engineering_assessment_configuration(EXAMPLE)
    geometry, signal_plan, assumptions = build_method_inputs(configuration)
    assessment = SEAA3842PreTimedSignalMethod().assess(
        _worked_demand(), geometry, signal_plan, assumptions
    )
    expected_y = 400 / 1885 + 300 / 1885
    expected_lost_time = 2 * (2 + 2)
    expected_y_max = 1 - expected_lost_time / 120
    expected_y_practical = 0.9 * expected_y_max
    expected_reserve = (expected_y_practical - expected_y) / expected_y * 100
    expected_optimum = (1.5 * expected_lost_time + 5) / (1 - expected_y)
    assert assessment.sum_critical_flow_ratios == pytest.approx(expected_y)
    assert assessment.lost_time.total_lost_time_s == expected_lost_time
    assert (
        assessment.reserve_capacity.maximum_practical_flow_ratio
        == pytest.approx(expected_y_max)
    )
    assert assessment.reserve_capacity.practical_flow_ratio == pytest.approx(
        expected_y_practical
    )
    assert assessment.reserve_capacity.reserve_capacity_percent == pytest.approx(
        expected_reserve
    )
    assert (
        assessment.cycle_selection.optimum_cycle.unrounded_value_s
        == pytest.approx(expected_optimum)
    )
    assert assessment.cycle_selection.selected_cycle_s == 25
    assert math.fsum(
        row.rounded_effective_green_s for row in assessment.phase_greens
    ) == pytest.approx(25 - expected_lost_time)
    assert assessment.timing_plan.intervals[0].start_s == 0
    assert assessment.timing_plan.intervals[-1].end_s == 25
    assert assessment.timing_plan.validation_status == "valid"
    assert assessment.timing_plan.effective_green_reconciled is True
    assert assessment.timing_plan.controller_cycle_reconciled is True
    assert assessment.timing_plan.minimum_displayed_greens_met is True
    for timing in assessment.phase_timings:
        phase = next(
            item for item in signal_plan.phases if item.phase_id == timing.phase_id
        )
        assert timing.actual_phase_allocation_s == pytest.approx(
            timing.effective_green_s
            + phase.startup_lost_time_s
            + phase.all_red_s
        )
        assert timing.displayed_green_s == pytest.approx(
            timing.effective_green_s
            + phase.startup_lost_time_s
            - phase.amber_s
        )
    assert math.fsum(
        timing.displayed_green_s + timing.amber_s + timing.all_red_s
        for timing in assessment.phase_timings
    ) == pytest.approx(assessment.cycle_selection.selected_cycle_s)
    assert assessment.controlling_lane_group_id == "north_through"
    assert optimum_cycle_s(expected_y, expected_lost_time) == pytest.approx(
        expected_optimum
    )
    assert optimum_cycle_s(1, expected_lost_time) is None
    csv_path, png_path = write_timing_diagram(tmp_path, assessment.timing_plan)
    assert csv_path.read_text(encoding="utf-8").splitlines()[0].startswith(
        "scenario_id"
    )
    assert png_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_zero_y_and_infeasible_minimum_green_errors() -> None:
    configuration = load_engineering_assessment_configuration(EXAMPLE)
    geometry, signal_plan, assumptions = build_method_inputs(configuration)
    zero = _worked_demand().model_copy(
        update={
            "movements": [
                row.model_copy(
                    update={
                        "vehicle_count": 0,
                        "demand_veh_h": 0,
                        "pcu_demand": 0,
                        "demand_rate_pcu_h": 0,
                    }
                )
                for row in _worked_demand().movements
            ],
            "total_demand_veh_h": 0,
            "total_demand_pcu_h": 0,
        }
    )
    method = SEAA3842PreTimedSignalMethod()
    with pytest.raises(EngineeringAssessmentError, match="Y is zero"):
        method.assess(zero, geometry, signal_plan, assumptions)
    short_cycle = assumptions.model_copy(
        update={
            "cycle_selection": {
                **assumptions.cycle_selection,
                "selection_policy": "explicitly_selected",
                "selected_cycle_s": 15.0,
            }
        }
    )
    with pytest.raises(EngineeringAssessmentError, match="minimum greens"):
        method.assess(
            _worked_demand(), geometry, signal_plan, short_cycle
        )


def test_minimum_displayed_green_deficit_is_explicit_without_cycle_change() -> None:
    configuration = load_engineering_assessment_configuration(EXAMPLE)
    geometry, signal_plan, assumptions = build_method_inputs(configuration)
    constrained_plan = signal_plan.model_copy(
        update={
            "phases": [
                phase.model_copy(
                    update={"minimum_displayed_green_s": 20.0}
                )
                if phase.phase_id == "phase_1"
                else phase
                for phase in signal_plan.phases
            ]
        }
    )
    assessment = SEAA3842PreTimedSignalMethod().assess(
        _worked_demand(), geometry, constrained_plan, assumptions
    )
    assert assessment.cycle_selection.selected_cycle_s == 25
    assert assessment.status == AssessmentStatus.INFEASIBLE
    assert assessment.timing_plan.minimum_displayed_greens_met is False
    warning = next(
        item
        for item in assessment.warnings
        if item.code == "minimum_displayed_green_infeasible"
    )
    assert warning.related_id == "phase_1"
    assert "Revise C, phase allocation, phase plan, or geometry" in warning.message
    timing = next(
        item for item in assessment.phase_timings if item.phase_id == "phase_1"
    )
    assert timing.displayed_green_deficit_s > 0
