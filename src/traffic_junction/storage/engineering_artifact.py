"""Atomic, exact-schema Stage 7 Parquet artifacts."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel

from traffic_junction.domain.exceptions import ArtifactStorageError
from traffic_junction.engineering.models import ENGINEERING_SCHEMA_VERSION
from traffic_junction.storage.parquet_validation import validate_parquet_candidate

DESIGN_DEMAND_FILENAME = "design_demand.parquet"
LANE_GROUP_DEMAND_FILENAME = "lane_group_demand.parquet"
SATURATION_FLOW_FILENAME = "saturation_flow_results.parquet"
FLOW_RATIO_FILENAME = "flow_ratio_results.parquet"
PHASE_RESULTS_FILENAME = "phase_results.parquet"
LANE_GROUP_CAPACITY_FILENAME = "lane_group_capacity.parquet"
ENGINEERING_WARNINGS_FILENAME = "engineering_warnings.parquet"


def _schema(name: str, fields: list[pa.Field]) -> pa.Schema:
    return pa.schema(
        fields,
        metadata={
            b"traffic_junction_schema": name.encode("ascii"),
            b"traffic_junction_schema_version": (
                ENGINEERING_SCHEMA_VERSION.encode("ascii")
            ),
        },
    )


DESIGN_DEMAND_SCHEMA = _schema(
    "design_demand",
    [
        pa.field("source_run_id", pa.string(), False),
        pa.field("interval_duration_s", pa.int64(), False),
        pa.field("interval_index", pa.int64(), False),
        pa.field("interval_start_s", pa.float64(), False),
        pa.field("interval_end_s", pa.float64(), False),
        pa.field("selection_method", pa.string(), False),
        pa.field("movement_definition_id", pa.string(), False),
        pa.field("movement_type", pa.string(), False),
        pa.field("vehicle_count", pa.float64(), False),
        pa.field("demand_veh_h", pa.float64(), False),
        pa.field("pcu_demand", pa.float64(), False),
        pa.field("demand_rate_pcu_h", pa.float64(), False),
        pa.field("source_artifact", pa.string(), False),
        pa.field("source_grouping_keys_json", pa.string(), False),
        pa.field("provenance", pa.string(), False),
        pa.field("design_step", pa.int64(), False),
        pa.field("method_id", pa.string(), False),
        pa.field("engineering_schema_version", pa.string(), False),
    ],
)

LANE_GROUP_DEMAND_SCHEMA = _schema(
    "lane_group_demand",
    [
        pa.field("scenario_id", pa.string(), False),
        pa.field("lane_group_id", pa.string(), False),
        pa.field("approach_id", pa.string(), False),
        pa.field("movement_definition_ids_json", pa.string(), False),
        pa.field("demand_pcu_h", pa.float64(), False),
        pa.field("demand_veh_h", pa.float64(), False),
        pa.field("left_turn_fraction", pa.float64(), False),
        pa.field("through_fraction", pa.float64(), False),
        pa.field("right_turn_fraction", pa.float64(), False),
        pa.field("u_turn_fraction", pa.float64(), False),
        pa.field("demand_source", pa.string(), False),
        pa.field("unresolved_demand_pcu_h", pa.float64(), False),
        pa.field("provenance", pa.string(), False),
        pa.field("design_step", pa.int64(), False),
        pa.field("method_id", pa.string(), False),
        pa.field("engineering_schema_version", pa.string(), False),
    ],
)

SATURATION_FLOW_SCHEMA = _schema(
    "saturation_flow_results",
    [
        pa.field("scenario_id", pa.string(), False),
        pa.field("lane_group_id", pa.string(), False),
        pa.field("width_m", pa.float64(), False),
        pa.field("base_method", pa.string(), False),
        pa.field("base_method_detail", pa.string(), False),
        pa.field("base_saturation_flow_pcu_h", pa.float64(), False),
        pa.field("right_turn_factor", pa.float64(), True),
        pa.field("left_turn_factor", pa.float64(), True),
        pa.field("turning_radius_factor", pa.float64(), True),
        pa.field("gradient_factor", pa.float64(), False),
        pa.field("corrected_saturation_flow_pcu_h", pa.float64(), False),
        pa.field("factor_source", pa.string(), False),
        pa.field("lane_use", pa.string(), False),
        pa.field("provenance", pa.string(), False),
        pa.field("assumption_status", pa.string(), False),
        pa.field("design_step", pa.int64(), False),
        pa.field("method_id", pa.string(), False),
        pa.field("engineering_schema_version", pa.string(), False),
    ],
)

FLOW_RATIO_SCHEMA = _schema(
    "flow_ratio_results",
    [
        pa.field("scenario_id", pa.string(), False),
        pa.field("lane_group_id", pa.string(), False),
        pa.field("demand_pcu_h", pa.float64(), False),
        pa.field("corrected_saturation_flow_pcu_h", pa.float64(), False),
        pa.field("flow_ratio", pa.float64(), False),
        pa.field("zero_demand", pa.bool_(), False),
        pa.field("provenance", pa.string(), False),
        pa.field("design_step", pa.int64(), False),
        pa.field("method_id", pa.string(), False),
        pa.field("engineering_schema_version", pa.string(), False),
    ],
)

PHASE_RESULTS_SCHEMA = _schema(
    "phase_results",
    [
        pa.field("scenario_id", pa.string(), False),
        pa.field("phase_id", pa.string(), False),
        pa.field("phase_order", pa.int64(), False),
        pa.field("critical_lane_group_id", pa.string(), False),
        pa.field("critical_flow_ratio", pa.float64(), False),
        pa.field("proportional_effective_green_s", pa.float64(), False),
        pa.field("minimum_effective_green_s", pa.float64(), False),
        pa.field("selected_effective_green_s", pa.float64(), False),
        pa.field("rounded_effective_green_s", pa.float64(), False),
        pa.field("rounding_adjustment_s", pa.float64(), False),
        pa.field("actual_phase_allocation_s", pa.float64(), False),
        pa.field("displayed_green_s", pa.float64(), False),
        pa.field("amber_s", pa.float64(), False),
        pa.field("all_red_s", pa.float64(), False),
        pa.field("intergreen_s", pa.float64(), False),
        pa.field("startup_lost_time_s", pa.float64(), False),
        pa.field("effective_red_s", pa.float64(), False),
        pa.field("minimum_displayed_green_s", pa.float64(), False),
        pa.field("displayed_green_deficit_s", pa.float64(), False),
        pa.field("meets_minimum_displayed_green", pa.bool_(), False),
        pa.field("conversion_policy", pa.string(), False),
        pa.field("engineering_schema_version", pa.string(), False),
    ],
)

LANE_GROUP_CAPACITY_SCHEMA = _schema(
    "lane_group_capacity",
    [
        pa.field("scenario_id", pa.string(), False),
        pa.field("lane_group_id", pa.string(), False),
        pa.field("phase_id", pa.string(), False),
        pa.field("demand_pcu_h", pa.float64(), False),
        pa.field("corrected_saturation_flow_pcu_h", pa.float64(), False),
        pa.field("effective_green_s", pa.float64(), False),
        pa.field("selected_cycle_s", pa.float64(), False),
        pa.field("capacity_pcu_h", pa.float64(), False),
        pa.field("degree_of_saturation", pa.float64(), False),
        pa.field("volume_capacity_ratio", pa.float64(), False),
        pa.field("controlling", pa.bool_(), False),
        pa.field("status", pa.string(), False),
        pa.field("provenance", pa.string(), False),
        pa.field("design_step", pa.int64(), False),
        pa.field("method_id", pa.string(), False),
        pa.field("engineering_schema_version", pa.string(), False),
    ],
)

ENGINEERING_WARNINGS_SCHEMA = _schema(
    "engineering_warnings",
    [
        pa.field("warning_id", pa.string(), False),
        pa.field("code", pa.string(), False),
        pa.field("message", pa.string(), False),
        pa.field("severity", pa.string(), False),
        pa.field("design_step", pa.int64(), False),
        pa.field("related_id", pa.string(), True),
        pa.field("provenance", pa.string(), False),
        pa.field("engineering_schema_version", pa.string(), False),
    ],
)


def model_rows(
    values: Sequence[BaseModel],
    *,
    json_fields: Sequence[str] = (),
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for value in values:
        row = value.model_dump(mode="json")
        for field in json_fields:
            row[f"{field}_json"] = json.dumps(
                row.pop(field), sort_keys=True, separators=(",", ":")
            )
        rows.append(row)
    return rows


def write_engineering_parquet(
    directory: Path,
    filename: str,
    schema: pa.Schema,
    rows: Sequence[Mapping[str, object]],
) -> Path:
    """Write, reopen, validate, and exclusively publish one Parquet artifact."""
    target = directory / filename
    temporary = directory / f".{filename}.{uuid4().hex}.tmp"
    if target.exists():
        raise ArtifactStorageError(
            f"Engineering artifact exists and will not be overwritten: {target}"
        )
    try:
        table = pa.Table.from_pylist(list(rows), schema=schema)
        pq.write_table(table, temporary, compression="zstd")
        validate_parquet_candidate(
            temporary,
            expected_schema=schema,
            expected_row_count=len(rows),
            artifact_label="engineering artifact",
        )
        os.link(temporary, target)
        temporary.unlink()
    except Exception as exc:
        temporary.unlink(missing_ok=True)
        if isinstance(exc, ArtifactStorageError):
            raise
        raise ArtifactStorageError(
            f"Could not publish engineering artifact {target}: {exc}"
        ) from exc
    return target


__all__ = [
    "DESIGN_DEMAND_FILENAME",
    "DESIGN_DEMAND_SCHEMA",
    "ENGINEERING_WARNINGS_FILENAME",
    "ENGINEERING_WARNINGS_SCHEMA",
    "FLOW_RATIO_FILENAME",
    "FLOW_RATIO_SCHEMA",
    "LANE_GROUP_CAPACITY_FILENAME",
    "LANE_GROUP_CAPACITY_SCHEMA",
    "LANE_GROUP_DEMAND_FILENAME",
    "LANE_GROUP_DEMAND_SCHEMA",
    "PHASE_RESULTS_FILENAME",
    "PHASE_RESULTS_SCHEMA",
    "SATURATION_FLOW_FILENAME",
    "SATURATION_FLOW_SCHEMA",
    "model_rows",
    "write_engineering_parquet",
]
