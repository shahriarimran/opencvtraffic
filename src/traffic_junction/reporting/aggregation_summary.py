"""Compact user-facing Stage 6 demand-summary formatting."""

from __future__ import annotations

import csv
import io
import os
from pathlib import Path
from uuid import uuid4

from traffic_junction.aggregation.models import AggregationResult, PcuDemand
from traffic_junction.domain.exceptions import ArtifactStorageError

DEMAND_SUMMARY_FILENAME = "demand_summary.csv"
_COLUMNS = [
    "interval_duration_min",
    "interval_start_s",
    "interval_end_s",
    "approach_id",
    "lane_id",
    "movement_type",
    "vehicle_class",
    "vehicle_count",
    "flow_rate_veh_h",
    "pcu_total",
    "flow_rate_pcu_h",
    "is_partial",
    "data_quality_status",
]


def render_demand_summary(result: AggregationResult) -> str:
    """Return a deliberately compact CSV, leaving detailed rows in Parquet."""

    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=_COLUMNS, lineterminator="\n")
    writer.writeheader()
    pcu_lookup: dict[
        tuple[int | None, int | None, str, str, object], PcuDemand
    ] = {
        (
            row.interval_duration_s,
            row.interval_index,
            row.grouping_type,
            row.dimension_scope,
            row.vehicle_class,
        ): row
        for row in result.pcu_demand
    }
    for interval_row in result.interval_counts:
        if interval_row.aggregation_level not in {
            "approach_vehicle_class",
            "lane_vehicle_class",
            "vehicle_class",
        }:
            continue
        if interval_row.vehicle_class is None:
            continue
        pcu = pcu_lookup.get(
            (
                interval_row.interval_duration_s,
                interval_row.interval_index,
                f"crossing:{interval_row.aggregation_level}",
                interval_row.dimension_scope,
                interval_row.vehicle_class,
            )
        )
        pcu_contribution = pcu.pcu_contribution if pcu is not None else None
        pcu_flow = (
            pcu.equivalent_flow_rate_pcu_h if pcu is not None else None
        )
        writer.writerow(
            {
                "interval_duration_min": interval_row.interval_duration_s / 60,
                "interval_start_s": interval_row.interval_start_s,
                "interval_end_s": interval_row.interval_end_s,
                "approach_id": interval_row.approach_id or "",
                "lane_id": interval_row.lane_id or "",
                "movement_type": "",
                "vehicle_class": interval_row.vehicle_class.value,
                "vehicle_count": interval_row.observed_count,
                "flow_rate_veh_h": (
                    interval_row.equivalent_flow_rate_veh_h or ""
                ),
                "pcu_total": pcu_contribution
                if pcu_contribution is not None
                else "",
                "flow_rate_pcu_h": pcu_flow if pcu_flow is not None else "",
                "is_partial": interval_row.is_partial,
                "data_quality_status": (
                    "partial" if interval_row.is_partial else "complete"
                ),
            }
        )
    for movement_row in result.movement_demand:
        pcu = pcu_lookup.get(
            (
                movement_row.interval_duration_s,
                movement_row.interval_index,
                "movement",
                movement_row.movement_definition_id
                or (
                    f"{movement_row.origin_zone_id}"
                    f"->{movement_row.destination_zone_id}"
                ),
                movement_row.vehicle_class,
            )
        )
        pcu_contribution = pcu.pcu_contribution if pcu is not None else None
        pcu_flow = (
            pcu.equivalent_flow_rate_pcu_h if pcu is not None else None
        )
        writer.writerow(
            {
                "interval_duration_min": movement_row.interval_duration_s / 60,
                "interval_start_s": movement_row.interval_start_s,
                "interval_end_s": movement_row.interval_end_s,
                "approach_id": movement_row.origin_approach_id or "",
                "lane_id": "",
                "movement_type": movement_row.movement_type.value,
                "vehicle_class": movement_row.vehicle_class.value,
                "vehicle_count": movement_row.observed_count,
                "flow_rate_veh_h": (
                    movement_row.equivalent_flow_rate_veh_h or ""
                ),
                "pcu_total": pcu_contribution
                if pcu_contribution is not None
                else "",
                "flow_rate_pcu_h": pcu_flow if pcu_flow is not None else "",
                "is_partial": movement_row.is_partial,
                "data_quality_status": movement_row.movement_status_scope.value,
            }
        )
    return stream.getvalue()


def write_demand_summary(
    run_directory: str | Path,
    result: AggregationResult,
) -> Path:
    """Atomically publish the compact CSV without overwriting."""

    directory = Path(run_directory)
    target = directory / DEMAND_SUMMARY_FILENAME
    temporary = directory / f".{DEMAND_SUMMARY_FILENAME}.{uuid4().hex}.tmp"
    if target.exists():
        raise ArtifactStorageError(
            f"Demand summary already exists and will not be overwritten: {target}"
        )
    try:
        with temporary.open("x", encoding="utf-8", newline="") as stream:
            stream.write(render_demand_summary(result))
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, target)
        temporary.unlink()
    except Exception as exc:
        temporary.unlink(missing_ok=True)
        if isinstance(exc, ArtifactStorageError):
            raise
        raise ArtifactStorageError(
            f"Could not publish demand summary {target}: {exc}"
        ) from exc
    return target


__all__ = [
    "DEMAND_SUMMARY_FILENAME",
    "render_demand_summary",
    "write_demand_summary",
]
