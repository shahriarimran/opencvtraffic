"""Deterministic Stage 6 aggregation tests."""

from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from traffic_junction.aggregation.configuration import AggregationConfiguration
from traffic_junction.aggregation.models import (
    AggregationDiagnosticReason,
    FlowRateBasis,
    ObservationValidity,
    ObservationWindow,
)
from traffic_junction.aggregation.processor import (
    AggregationError,
    AggregationProcessor,
    interval_index,
)
from traffic_junction.domain.enums import (
    CoordinateSystem,
    CrossingDirection,
    EventAcceptance,
    MovementStatus,
    MovementType,
    TravelDirection,
    VehicleClass,
)
from traffic_junction.domain.models import CrossingEvent, MovementEvent


def _config(
    *,
    durations: list[int] | None = None,
    extrapolate: bool = False,
    include_empty: bool = False,
) -> AggregationConfiguration:
    data = AggregationConfiguration().model_dump(mode="json")
    data["intervals"]["durations_s"] = durations or [300, 900, 3600]
    data["intervals"]["extrapolate_partial_intervals"] = extrapolate
    data["intervals"]["include_empty_intervals"] = include_empty
    return AggregationConfiguration.model_validate(data)


def _crossing(
    event_id: str,
    time_s: float,
    *,
    gate: str = "g1",
    lane: str | None = "l1",
    direction: CrossingDirection = CrossingDirection.NEGATIVE_TO_POSITIVE,
    vehicle_class: VehicleClass = VehicleClass.CAR,
) -> CrossingEvent:
    return CrossingEvent(
        run_id="run",
        event_id=event_id,
        event_key=event_id,
        track_id=f"track-{event_id}",
        vehicle_class=vehicle_class,
        gate_id=gate,
        crossing_direction=direction,
        travel_direction=TravelDirection.TOWARD_JUNCTION,
        event_frame_index=round(time_s * 10),
        event_timestamp_s=time_s,
        crossing_x=10,
        crossing_y=20,
        coordinate_system=CoordinateSystem.PIXEL,
        previous_frame_index=max(0, round(time_s * 10) - 1),
        current_frame_index=round(time_s * 10),
        previous_signed_distance_px=-5,
        current_signed_distance_px=5,
        gate_projection_fraction=0.5,
        confidence=0.9,
        origin_approach_id="a1",
        lane_id=lane,
    )


def _movement(
    event_id: str,
    time_s: float,
    *,
    movement_type: MovementType = MovementType.THROUGH,
    status: MovementStatus = MovementStatus.COMPLETE,
    vehicle_class: VehicleClass = VehicleClass.CAR,
    travel_time_s: float | None = 10.0,
) -> MovementEvent:
    return MovementEvent(
        run_id="run",
        event_id=event_id,
        event_key=event_id,
        track_id=f"track-{event_id}",
        vehicle_class=vehicle_class,
        movement_definition_id="m1" if status is MovementStatus.COMPLETE else None,
        movement_type=movement_type,
        movement_status=status,
        origin_zone_id="z1",
        destination_zone_id="z2",
        origin_approach_id="a1",
        destination_approach_id="a2",
        event_frame_index=round(time_s * 10),
        event_timestamp_s=time_s,
        started_frame_index=0,
        started_timestamp_s=max(0, time_s - (travel_time_s or 0)),
        travel_time_s=travel_time_s,
        confidence=0.9,
    )


@pytest.mark.parametrize(
    ("time_s", "expected"),
    [(0.0, 0), (299.999999, 0), (300.0, 1), (300.000001, 1)],
)
def test_half_open_interval_boundaries(time_s: float, expected: int) -> None:
    assert interval_index(time_s, 300) == expected


@pytest.mark.parametrize("time_s", [-1.0, math.inf, math.nan])
def test_invalid_interval_time_is_rejected(time_s: float) -> None:
    with pytest.raises(AggregationError, match="finite and nonnegative"):
        interval_index(time_s, 300)


def test_configuration_rejects_duplicate_durations_and_invalid_bounds() -> None:
    data = AggregationConfiguration().model_dump(mode="json")
    data["intervals"]["durations_s"] = [300, 300]
    with pytest.raises(ValidationError, match="unique"):
        AggregationConfiguration.model_validate(data)
    data = AggregationConfiguration().model_dump(mode="json")
    data["headway"]["minimum_headway_s"] = 10
    data["headway"]["maximum_headway_s"] = 5
    with pytest.raises(ValidationError, match="less than"):
        AggregationConfiguration.model_validate(data)


def test_multiple_durations_counts_and_partial_flow_policy() -> None:
    processor = AggregationProcessor(_config(durations=[300, 900]))
    processor.process_crossing_event(_crossing("e0", 0))
    processor.process_crossing_event(_crossing("e1", 300))
    result = processor.finalize(ObservationWindow(run_id="run", start_s=0, end_s=600))
    totals = [
        row for row in result.interval_counts if row.aggregation_level == "total"
    ]
    actual = [
        (row.interval_duration_s, row.interval_index, row.observed_count)
        for row in totals
    ]
    assert actual == [
        (300, 0, 1),
        (300, 1, 1),
        (900, 0, 2),
    ]
    assert totals[-1].is_partial
    assert totals[-1].equivalent_flow_rate_veh_h is None
    assert totals[-1].flow_rate_basis is FlowRateBasis.UNAVAILABLE


def test_intervals_align_to_nonzero_observation_start() -> None:
    processor = AggregationProcessor(_config(durations=[300]))
    processor.process_crossing_event(_crossing("before-boundary", 399.999999))
    processor.process_crossing_event(_crossing("on-boundary", 400.0))
    result = processor.finalize(
        ObservationWindow(run_id="run", start_s=100, end_s=700)
    )
    totals = [
        row for row in result.interval_counts if row.aggregation_level == "total"
    ]
    assert [
        (row.interval_index, row.interval_start_s, row.observed_count)
        for row in totals
    ] == [(0, 100.0, 1), (1, 400.0, 1)]


def test_partial_movement_interval_can_be_omitted() -> None:
    configuration = _config(durations=[300])
    data = configuration.model_dump(mode="json")
    data["intervals"]["include_partial_final_interval"] = False
    processor = AggregationProcessor(
        AggregationConfiguration.model_validate(data)
    )
    processor.process_movement_event(_movement("movement", 30))
    result = processor.finalize(
        ObservationWindow(run_id="run", start_s=0, end_s=100)
    )
    assert result.movement_demand == []


def test_partial_extrapolation_uses_actual_coverage() -> None:
    processor = AggregationProcessor(_config(durations=[900], extrapolate=True))
    processor.process_crossing_event(_crossing("e1", 100))
    result = processor.finalize(ObservationWindow(run_id="run", start_s=0, end_s=300))
    total = next(
        row for row in result.interval_counts if row.aggregation_level == "total"
    )
    assert total.coverage_fraction == pytest.approx(1 / 3)
    assert total.equivalent_flow_rate_veh_h == pytest.approx(12)
    assert total.flow_rate_basis is FlowRateBasis.PARTIAL_INTERVAL_EXTRAPOLATED


def test_empty_interval_rows_are_explicit_when_enabled() -> None:
    processor = AggregationProcessor(
        _config(durations=[300], include_empty=True)
    )
    result = processor.finalize(ObservationWindow(run_id="run", start_s=0, end_s=600))
    totals = [
        row for row in result.interval_counts if row.aggregation_level == "total"
    ]
    assert [row.observed_count for row in totals] == [0, 0]


def test_crossing_grouping_and_composition_are_event_based() -> None:
    processor = AggregationProcessor(_config(durations=[300]))
    processor.process_crossing_event(_crossing("c1", 10))
    processor.process_crossing_event(
        _crossing("t1", 20, vehicle_class=VehicleClass.TRUCK)
    )
    result = processor.finalize(ObservationWindow(run_id="run", start_s=0, end_s=300))
    total = next(
        row for row in result.interval_counts if row.aggregation_level == "total"
    )
    car = next(
        row
        for row in result.interval_counts
        if row.aggregation_level == "vehicle_class"
        and row.vehicle_class is VehicleClass.CAR
    )
    assert total.observed_count == 2
    assert car.observed_count == 1
    assert car.composition_percent == pytest.approx(50)
    assert any(row.aggregation_level == "gate_vehicle_class" for row in result.interval_counts)
    assert any(row.aggregation_level == "approach" for row in result.interval_counts)
    assert any(row.aggregation_level == "lane" for row in result.interval_counts)


def test_nonaccepted_crossing_is_not_counted() -> None:
    processor = AggregationProcessor(_config(durations=[300]))
    processor.process_crossing_event(
        _crossing("rejected", 1).model_copy(
            update={"acceptance": EventAcceptance.REJECTED}
        )
    )
    result = processor.finalize(
        ObservationWindow(run_id="run", start_s=0, end_s=300)
    )
    assert result.interval_counts == []


def test_headway_streams_are_separate_and_large_gap_is_flagged() -> None:
    processor = AggregationProcessor(_config(durations=[300]))
    processor.process_crossing_event(_crossing("e1", 1))
    processor.process_crossing_event(_crossing("e2", 3))
    processor.process_crossing_event(_crossing("other", 4, gate="g2"))
    processor.process_crossing_event(_crossing("late", 400))
    result = processor.finalize(ObservationWindow(run_id="run", start_s=0, end_s=500))
    assert len(result.headways) == 2
    assert result.headways[0].headway_s == pytest.approx(2)
    assert result.headways[0].validity is ObservationValidity.VALID
    assert result.headways[1].exclusion_reason is (
        AggregationDiagnosticReason.HEADWAY_ABOVE_MAXIMUM
    )


def test_out_of_window_events_do_not_leak_into_headways() -> None:
    processor = AggregationProcessor(_config(durations=[300]))
    processor.process_crossing_event(_crossing("outside", 1))
    processor.process_crossing_event(_crossing("inside", 101))
    result = processor.finalize(
        ObservationWindow(run_id="run", start_s=100, end_s=200)
    )
    assert result.headways == []
    assert any(
        item.reason is AggregationDiagnosticReason.EVENT_TIME_OUT_OF_RANGE
        for item in result.diagnostics
    )


def test_unsorted_and_duplicate_crossings_are_not_counted() -> None:
    processor = AggregationProcessor(_config(durations=[300]))
    processor.process_crossing_event(_crossing("e1", 10))
    processor.process_crossing_event(_crossing("e1", 10))
    with pytest.raises(AggregationError, match="timestamp ordered"):
        processor.process_crossing_event(_crossing("e2", 9))
    result = processor.finalize(ObservationWindow(run_id="run", start_s=0, end_s=300))
    total = next(
        row for row in result.interval_counts if row.aggregation_level == "total"
    )
    assert total.observed_count == 1


def test_complete_and_unconfigured_movement_demand_remain_distinct() -> None:
    processor = AggregationProcessor(_config(durations=[300]))
    processor.process_movement_event(_movement("complete", 30))
    processor.process_movement_event(
        _movement(
            "unconfigured",
            40,
            movement_type=MovementType.UNKNOWN,
            status=MovementStatus.UNCONFIGURED,
        )
    )
    processor.process_movement_event(
        _movement("prohibited", 50, status=MovementStatus.PROHIBITED)
    )
    processor.process_movement_event(
        _movement("incomplete", 60, status=MovementStatus.INCOMPLETE_DESTINATION)
    )
    result = processor.finalize(ObservationWindow(run_id="run", start_s=0, end_s=300))
    assert {
        row.movement_status_scope for row in result.movement_demand
    } == {MovementStatus.COMPLETE, MovementStatus.UNCONFIGURED}
    reasons = {item.reason for item in result.diagnostics}
    assert AggregationDiagnosticReason.PROHIBITED_MOVEMENT_EXCLUDED in reasons
    assert AggregationDiagnosticReason.INCOMPLETE_MOVEMENT_EXCLUDED in reasons


def test_travel_time_validity_and_statistics() -> None:
    processor = AggregationProcessor(_config(durations=[300]))
    processor.process_movement_event(_movement("valid", 30, travel_time_s=10))
    processor.process_movement_event(_movement("too-long", 1900, travel_time_s=1801))
    result = processor.finalize(
        ObservationWindow(run_id="run", start_s=0, end_s=2000)
    )
    assert [item.validity for item in result.travel_times] == [
        ObservationValidity.VALID,
        ObservationValidity.EXCLUDED,
    ]
    statistic = next(
        item
        for item in result.statistics
        if item.metric_name == "movement_travel_time"
    )
    assert statistic.sample_count == 2
    assert statistic.valid_count == 1
    assert statistic.mean == pytest.approx(10)


def test_pcu_is_class_traceable_and_truck_sensitivity_is_separate() -> None:
    processor = AggregationProcessor(_config(durations=[300]))
    processor.process_crossing_event(_crossing("car", 1))
    processor.process_crossing_event(
        _crossing("truck", 2, vehicle_class=VehicleClass.TRUCK)
    )
    processor.process_crossing_event(
        _crossing("other", 3, vehicle_class=VehicleClass.OTHER_VEHICLE)
    )
    result = processor.finalize(ObservationWindow(run_id="run", start_s=0, end_s=300))
    rows = [
        row
        for row in result.pcu_demand
        if row.grouping_type == "crossing:vehicle_class"
    ]
    truck = next(row for row in rows if row.vehicle_class is VehicleClass.TRUCK)
    other = next(
        row for row in rows if row.vehicle_class is VehicleClass.OTHER_VEHICLE
    )
    assert truck.vehicle_count == 1
    assert truck.pcu_contribution == pytest.approx(2.5)
    assert truck.truck_sensitivity_contribution == pytest.approx(3.0)
    assert other.excluded_from_pcu
    assert other.pcu_contribution is None


def test_missing_pcu_factor_error_policy_is_enforced() -> None:
    data = _config(durations=[300]).model_dump(mode="json")
    data["pcu"]["unknown_class_policy"] = "error"
    processor = AggregationProcessor(
        AggregationConfiguration.model_validate(data)
    )
    processor.process_crossing_event(
        _crossing("other", 1, vehicle_class=VehicleClass.OTHER_VEHICLE)
    )
    with pytest.raises(AggregationError, match="No PCU factor"):
        processor.finalize(
            ObservationWindow(run_id="run", start_s=0, end_s=300)
        )


def test_statistics_use_population_variance_and_inclusive_quartiles() -> None:
    processor = AggregationProcessor(_config(durations=[300]))
    processor.process_crossing_event(_crossing("one", 1))
    processor.process_crossing_event(_crossing("two", 2))
    processor.process_crossing_event(_crossing("three", 4))
    result = processor.finalize(
        ObservationWindow(run_id="run", start_s=0, end_s=300)
    )
    statistic = next(
        row for row in result.statistics if row.metric_name == "time_headway"
    )
    assert statistic.sample_count == 2
    assert statistic.mean == pytest.approx(1.5)
    assert statistic.median == pytest.approx(1.5)
    assert statistic.variance == pytest.approx(0.25)
    assert statistic.standard_deviation == pytest.approx(0.5)
    assert statistic.first_quartile == pytest.approx(1.25)
    assert statistic.third_quartile == pytest.approx(1.75)
    assert statistic.interquartile_range == pytest.approx(0.5)
    assert statistic.coefficient_of_variation == pytest.approx(1 / 3)


def test_phf_requires_complete_hour_and_uses_four_quarters() -> None:
    processor = AggregationProcessor(_config(durations=[900, 3600], include_empty=True))
    for index, count in enumerate([10, 20, 30, 40]):
        for number in range(count):
            processor.process_crossing_event(
                _crossing(f"{index}-{number}", index * 900 + number + 1)
            )
    result = processor.finalize(
        ObservationWindow(run_id="run", start_s=0, end_s=3600)
    )
    assert result.phf[0].available
    assert result.phf[0].phf == pytest.approx(100 / 160)
    peak = next(
        item
        for item in result.peaks
        if item.metric == "vehicle_count"
        and item.grouping_type == "total"
        and item.interval_duration_s == 900
    )
    assert peak.interval_start_s == 2700


def test_pcu_phf_is_separate_and_only_enabled_explicitly() -> None:
    data = _config(
        durations=[900, 3600], include_empty=True
    ).model_dump(mode="json")
    data["pcu"]["calculate_pcu_phf"] = True
    processor = AggregationProcessor(
        AggregationConfiguration.model_validate(data)
    )
    for index, count in enumerate([1, 2, 3, 4]):
        for number in range(count):
            processor.process_crossing_event(
                _crossing(f"pcu-{index}-{number}", index * 900 + number + 1)
            )
    result = processor.finalize(
        ObservationWindow(run_id="run", start_s=0, end_s=3600)
    )
    pcu_phf = next(
        row for row in result.phf if row.grouping_type == "pcu_total"
    )
    assert pcu_phf.available
    assert pcu_phf.phf == pytest.approx(10 / 16)


def test_reset_prevents_cross_run_headway_linkage() -> None:
    processor = AggregationProcessor(_config(durations=[300]))
    processor.process_crossing_event(_crossing("e1", 1))
    processor.reset()
    processor.process_crossing_event(_crossing("e2", 2))
    result = processor.finalize(ObservationWindow(run_id="run", start_s=0, end_s=300))
    assert not result.headways
