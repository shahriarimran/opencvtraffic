"""Truthful Stage 6 manifest-summary construction."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

from traffic_junction.aggregation.configuration import AggregationConfiguration
from traffic_junction.aggregation.models import (
    AGGREGATION_SCHEMA_VERSION,
    AggregationDiagnosticReason,
    AggregationResult,
    ObservationValidity,
)
from traffic_junction.domain.enums import EventAcceptance, MovementStatus, VehicleClass
from traffic_junction.domain.models import (
    AggregationRunSummary,
    CrossingEvent,
    MovementEvent,
)


def build_aggregation_summary(
    result: AggregationResult,
    *,
    configuration: AggregationConfiguration,
    configuration_sha256: str,
    source_run_id: str,
    crossing_events: Sequence[CrossingEvent],
    movement_events: Sequence[MovementEvent],
    warnings: Sequence[str] = (),
) -> AggregationRunSummary:
    """Build counts from canonical inputs and finalized Stage 6 rows."""

    accepted_crossings = [
        event
        for event in crossing_events
        if event.acceptance is EventAcceptance.ACCEPTED
    ]
    class_counts = Counter(event.vehicle_class for event in accepted_crossings)
    complete_movements = [
        event
        for event in movement_events
        if event.movement_status is MovementStatus.COMPLETE
    ]
    excluded_movements = [
        event
        for event in movement_events
        if event.movement_status
        not in {MovementStatus.COMPLETE, MovementStatus.UNCONFIGURED}
    ]
    primary_duration = min(configuration.intervals.durations_s)
    total_pcu = sum(
        row.pcu_contribution or 0.0
        for row in result.pcu_demand
        if row.interval_duration_s == primary_duration
        and row.grouping_type == "crossing:vehicle_class"
    )
    peaks = {
        str(peak.interval_duration_s): peak.model_dump(mode="json")
        for peak in result.peaks
        if peak.metric == "vehicle_count"
        and peak.grouping_type == "total"
        and peak.grouping_id == "total"
    }
    available_phf = next((item for item in result.phf if item.available), None)
    unavailable_phf = next(
        (item for item in result.phf if not item.available), None
    )
    return AggregationRunSummary(
        aggregation_schema_version=AGGREGATION_SCHEMA_VERSION,
        configured_interval_durations_s=configuration.intervals.durations_s,
        accepted_crossing_event_input_rows=len(accepted_crossings),
        accepted_complete_movement_event_input_rows=len(complete_movements),
        excluded_incomplete_movement_rows=len(excluded_movements),
        interval_count_rows=len(result.interval_counts),
        movement_demand_rows=len(result.movement_demand),
        headway_observation_rows=len(result.headways),
        valid_headway_rows=sum(
            item.validity is ObservationValidity.VALID for item in result.headways
        ),
        travel_time_observation_rows=len(result.travel_times),
        valid_travel_time_rows=sum(
            item.validity is ObservationValidity.VALID
            for item in result.travel_times
        ),
        pcu_demand_rows=len(result.pcu_demand),
        statistics_rows=len(result.statistics),
        diagnostics_rows=len(result.diagnostics),
        total_accepted_crossing_events=len(accepted_crossings),
        total_complete_movements=len(complete_movements),
        counts_by_vehicle_class={
            vehicle_class: class_counts[vehicle_class]
            for vehicle_class in VehicleClass
        },
        total_pcu_demand=total_pcu,
        peak_interval_by_duration=peaks,
        phf=available_phf.phf if available_phf is not None else None,
        phf_unavailable_reason=(
            unavailable_phf.unavailable_reason.value
            if available_phf is None
            and unavailable_phf is not None
            and unavailable_phf.unavailable_reason is not None
            else None
        ),
        partial_interval_count=sum(
            item.is_partial
            for item in result.interval_counts
            if item.aggregation_level == "total"
        ),
        missing_pcu_factor_count=sum(
            item.reason is AggregationDiagnosticReason.MISSING_PCU_FACTOR
            for item in result.diagnostics
        ),
        source_run_id=source_run_id,
        aggregation_configuration_sha256=configuration_sha256,
        warnings=list(warnings),
    )


__all__ = ["build_aggregation_summary"]
