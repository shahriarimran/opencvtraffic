"""Deterministic Stage 6 design-demand selection for Stage 7."""

from __future__ import annotations

import math
from collections import defaultdict

from traffic_junction.aggregation.models import (
    CrossingIntervalCount,
    MovementDemand,
    PcuDemand,
)
from traffic_junction.domain.enums import MovementStatus
from traffic_junction.domain.exceptions import EngineeringAssessmentError
from traffic_junction.engineering.configuration import DesignPeriodConfiguration
from traffic_junction.engineering.models import DesignDemand, JunctionDemand


def _movement_key(row: MovementDemand) -> str:
    return row.movement_definition_id or (
        f"{row.origin_zone_id or '__unknown__'}"
        f"->{row.destination_zone_id or '__unknown__'}"
    )


def select_design_demand(
    movement_rows: list[MovementDemand],
    pcu_rows: list[PcuDemand],
    configuration: DesignPeriodConfiguration,
    interval_rows: list[CrossingIntervalCount] | None = None,
) -> JunctionDemand:
    """Select a complete interval and join canonical movement and PCU demand."""
    eligible_movements = [
        row
        for row in movement_rows
        if row.interval_duration_s == configuration.source_interval_duration_s
        and row.movement_status_scope
        in {MovementStatus.COMPLETE, MovementStatus.UNCONFIGURED}
        and row.equivalent_flow_rate_veh_h is not None
        and (configuration.allow_partial_interval or not row.is_partial)
    ]
    if not eligible_movements:
        raise EngineeringAssessmentError(
            "No eligible complete configured Stage 6 movement demand exists."
        )
    grouped_pcu: defaultdict[tuple[int, str], float] = defaultdict(float)
    for pcu_row in pcu_rows:
        if (
            pcu_row.grouping_type == "movement"
            and pcu_row.interval_duration_s
            == configuration.source_interval_duration_s
            and pcu_row.interval_index is not None
            and not pcu_row.excluded_from_pcu
            and pcu_row.equivalent_flow_rate_pcu_h is not None
        ):
            grouped_pcu[
                (
                    pcu_row.interval_index,
                    pcu_row.movement_definition_id
                    or pcu_row.dimension_scope,
                )
            ] += pcu_row.equivalent_flow_rate_pcu_h
    interval_totals: defaultdict[int, float] = defaultdict(float)
    for (interval_index, _), value in grouped_pcu.items():
        interval_totals[interval_index] += value
    interval_starts = {
        row.interval_index: row.interval_start_s for row in eligible_movements
    }
    candidates = sorted(
        set(row.interval_index for row in eligible_movements)
        & set(interval_totals),
        key=lambda index: interval_starts[index],
    )
    if not candidates:
        raise EngineeringAssessmentError(
            "Stage 6 movement and PCU artifacts have no matching eligible interval."
        )
    selected_indexes: list[int]
    if configuration.selection_method == "explicitly_selected_interval":
        selected_start = configuration.selected_interval_start_s
        matches = [
            index
            for index in candidates
            if selected_start is not None
            and math.isclose(
                interval_starts[index], selected_start, abs_tol=1e-9
            )
        ]
        if not matches:
            raise EngineeringAssessmentError(
                "The explicitly selected interval is absent or partial."
            )
        selected_index = matches[0]
        selected_indexes = [selected_index]
        rationale = "Explicit complete interval selected by configured start time."
    elif configuration.selection_method == "whole_observation_average":
        if interval_rows is None:
            raise EngineeringAssessmentError(
                "whole_observation_average requires canonical interval coverage."
            )
        coverage_indexes = sorted(
            {
                row.interval_index
                for row in interval_rows
                if row.interval_duration_s
                == configuration.source_interval_duration_s
                and row.aggregation_level == "total"
                and row.dimension_scope == "total"
                and not row.is_partial
                and math.isclose(row.coverage_fraction, 1.0, abs_tol=1e-9)
            }
        )
        if (
            not coverage_indexes
            or coverage_indexes
            != list(
                range(coverage_indexes[0], coverage_indexes[-1] + 1)
            )
        ):
            raise EngineeringAssessmentError(
                "Whole-observation averaging requires contiguous complete intervals."
            )
        selected_indexes = coverage_indexes
        selected_index = selected_indexes[0]
        rationale = (
            "Arithmetic mean across contiguous complete observation intervals; "
            "missing movement rows contribute zero."
        )
    else:
        selected_index = min(
            candidates,
            key=lambda index: (
                -interval_totals[index],
                interval_starts[index],
            ),
        )
        selected_indexes = [selected_index]
        rationale = (
            "Highest complete interval total PCU demand; ties choose earliest start."
        )
    selected_rows = [
        row
        for row in eligible_movements
        if row.interval_index in selected_indexes
    ]
    first = selected_rows[0]
    by_movement: defaultdict[str, list[MovementDemand]] = defaultdict(list)
    for row in selected_rows:
        by_movement[_movement_key(row)].append(row)
    movements: list[DesignDemand] = []
    for movement_id in sorted(by_movement):
        rows = by_movement[movement_id]
        vehicle_count = math.fsum(row.observed_count for row in rows)
        divisor = float(len(selected_indexes))
        veh_rate = math.fsum(
            row.equivalent_flow_rate_veh_h or 0.0 for row in rows
        ) / divisor
        pcu_rate = math.fsum(
            grouped_pcu.get((index, movement_id), 0.0)
            for index in selected_indexes
        ) / divisor
        movements.append(
            DesignDemand(
                source_run_id=first.run_id,
                interval_duration_s=first.interval_duration_s,
                interval_index=selected_index,
                interval_start_s=first.interval_start_s,
                interval_end_s=max(
                    row.interval_end_s for row in selected_rows
                ),
                selection_method=configuration.selection_method,
                movement_definition_id=movement_id,
                movement_type=rows[0].movement_type.value,
                vehicle_count=vehicle_count,
                demand_veh_h=veh_rate,
                pcu_demand=pcu_rate * first.interval_duration_s / 3600.0,
                demand_rate_pcu_h=pcu_rate,
                source_artifact="movement_demand.parquet|pcu_demand.parquet",
                source_grouping_keys=[
                    f"interval_index={selected_index}",
                    f"movement_definition_id={movement_id}",
                ],
            )
        )
    return JunctionDemand(
        source_run_id=first.run_id,
        interval_duration_s=first.interval_duration_s,
        interval_index=selected_index,
        interval_start_s=first.interval_start_s,
        interval_end_s=max(row.interval_end_s for row in selected_rows),
        selection_method=configuration.selection_method,
        selection_rationale=rationale,
        movements=movements,
        total_demand_veh_h=math.fsum(row.demand_veh_h for row in movements),
        total_demand_pcu_h=math.fsum(
            row.demand_rate_pcu_h for row in movements
        ),
    )


__all__ = ["select_design_demand"]
