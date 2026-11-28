"""Atomic, exact-schema Stage 6 Parquet artifacts."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Self
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq

from traffic_junction.aggregation.models import (
    AGGREGATION_SCHEMA_VERSION,
    AggregateStatistic,
    AggregationDiagnostic,
    CrossingIntervalCount,
    HeadwayObservation,
    MovementDemand,
    PcuDemand,
    TravelTimeObservation,
)
from traffic_junction.domain.exceptions import ArtifactStorageError
from traffic_junction.storage.parquet_validation import validate_parquet_candidate

INTERVAL_COUNT_FILENAME = "interval_counts.parquet"
MOVEMENT_DEMAND_FILENAME = "movement_demand.parquet"
HEADWAY_FILENAME = "headway_observations.parquet"
TRAVEL_TIME_FILENAME = "travel_time_observations.parquet"
PCU_DEMAND_FILENAME = "pcu_demand.parquet"
AGGREGATE_STATISTICS_FILENAME = "aggregate_statistics.parquet"
AGGREGATION_DIAGNOSTICS_FILENAME = "aggregation_diagnostics.parquet"


def _schema(name: str, fields: list[pa.Field]) -> pa.Schema:
    return pa.schema(
        fields,
        metadata={
            b"traffic_junction_schema": name.encode("ascii"),
            b"traffic_junction_schema_version": (
                AGGREGATION_SCHEMA_VERSION.encode("ascii")
            ),
        },
    )


_INTERVAL_PREFIX = [
    pa.field("run_id", pa.string(), False),
    pa.field("interval_duration_s", pa.int64(), False),
    pa.field("interval_index", pa.int64(), False),
    pa.field("interval_start_s", pa.float64(), False),
    pa.field("interval_end_s", pa.float64(), False),
]

INTERVAL_COUNT_SCHEMA = _schema(
    "interval_counts",
    [
        *_INTERVAL_PREFIX,
        pa.field("observed_start_s", pa.float64(), False),
        pa.field("observed_end_s", pa.float64(), False),
        pa.field("coverage_s", pa.float64(), False),
        pa.field("coverage_fraction", pa.float64(), False),
        pa.field("is_partial", pa.bool_(), False),
        pa.field("aggregation_level", pa.string(), False),
        pa.field("dimension_scope", pa.string(), False),
        pa.field("gate_id", pa.string(), True),
        pa.field("approach_id", pa.string(), True),
        pa.field("lane_id", pa.string(), True),
        pa.field("crossing_direction", pa.string(), True),
        pa.field("vehicle_class", pa.string(), True),
        pa.field("observed_count", pa.int64(), False),
        pa.field("composition_fraction", pa.float64(), True),
        pa.field("composition_percent", pa.float64(), True),
        pa.field("equivalent_flow_rate_veh_h", pa.float64(), True),
        pa.field("flow_rate_basis", pa.string(), False),
        pa.field("aggregation_schema_version", pa.string(), False),
    ],
)

MOVEMENT_DEMAND_SCHEMA = _schema(
    "movement_demand",
    [
        *_INTERVAL_PREFIX,
        pa.field("coverage_s", pa.float64(), False),
        pa.field("coverage_fraction", pa.float64(), False),
        pa.field("is_partial", pa.bool_(), False),
        pa.field("movement_definition_id", pa.string(), True),
        pa.field("origin_zone_id", pa.string(), True),
        pa.field("destination_zone_id", pa.string(), True),
        pa.field("origin_approach_id", pa.string(), True),
        pa.field("destination_approach_id", pa.string(), True),
        pa.field("movement_type", pa.string(), False),
        pa.field("vehicle_class", pa.string(), False),
        pa.field("movement_status_scope", pa.string(), False),
        pa.field("observed_count", pa.int64(), False),
        pa.field("composition_fraction", pa.float64(), True),
        pa.field("composition_percent", pa.float64(), True),
        pa.field("equivalent_flow_rate_veh_h", pa.float64(), True),
        pa.field("flow_rate_basis", pa.string(), False),
        pa.field("aggregation_schema_version", pa.string(), False),
    ],
)

HEADWAY_SCHEMA = _schema(
    "headway_observations",
    [
        pa.field("run_id", pa.string(), False),
        pa.field("stream_id", pa.string(), False),
        pa.field("gate_id", pa.string(), False),
        pa.field("approach_id", pa.string(), True),
        pa.field("lane_id", pa.string(), True),
        pa.field("crossing_direction", pa.string(), False),
        pa.field("leading_event_id", pa.string(), False),
        pa.field("following_event_id", pa.string(), False),
        pa.field("leading_track_id", pa.string(), False),
        pa.field("following_track_id", pa.string(), False),
        pa.field("leading_vehicle_class", pa.string(), False),
        pa.field("following_vehicle_class", pa.string(), False),
        pa.field("leading_time_s", pa.float64(), False),
        pa.field("following_time_s", pa.float64(), False),
        pa.field("headway_s", pa.float64(), False),
        pa.field("interval_duration_s", pa.int64(), True),
        pa.field("interval_index", pa.int64(), True),
        pa.field("validity", pa.string(), False),
        pa.field("exclusion_reason", pa.string(), True),
        pa.field("aggregation_schema_version", pa.string(), False),
    ],
)

TRAVEL_TIME_SCHEMA = _schema(
    "travel_time_observations",
    [
        pa.field("run_id", pa.string(), False),
        pa.field("movement_event_id", pa.string(), False),
        pa.field("track_id", pa.string(), False),
        pa.field("movement_definition_id", pa.string(), True),
        pa.field("origin_zone_id", pa.string(), True),
        pa.field("destination_zone_id", pa.string(), True),
        pa.field("movement_type", pa.string(), False),
        pa.field("vehicle_class", pa.string(), False),
        pa.field("start_time_s", pa.float64(), False),
        pa.field("end_time_s", pa.float64(), False),
        pa.field("travel_time_s", pa.float64(), False),
        pa.field("validity", pa.string(), False),
        pa.field("exclusion_reason", pa.string(), True),
        pa.field("aggregation_schema_version", pa.string(), False),
    ],
)

PCU_DEMAND_SCHEMA = _schema(
    "pcu_demand",
    [
        pa.field("run_id", pa.string(), False),
        pa.field("grouping_type", pa.string(), False),
        pa.field("dimension_scope", pa.string(), False),
        pa.field("interval_duration_s", pa.int64(), True),
        pa.field("interval_index", pa.int64(), True),
        pa.field("gate_id", pa.string(), True),
        pa.field("lane_id", pa.string(), True),
        pa.field("approach_id", pa.string(), True),
        pa.field("movement_definition_id", pa.string(), True),
        pa.field("vehicle_class", pa.string(), False),
        pa.field("vehicle_count", pa.int64(), False),
        pa.field("pcu_factor", pa.float64(), True),
        pa.field("pcu_contribution", pa.float64(), True),
        pa.field("truck_sensitivity_factor", pa.float64(), True),
        pa.field("truck_sensitivity_contribution", pa.float64(), True),
        pa.field("equivalent_flow_rate_pcu_h", pa.float64(), True),
        pa.field("excluded_from_pcu", pa.bool_(), False),
        pa.field("exclusion_reason", pa.string(), True),
        pa.field("roadway_context", pa.string(), False),
        pa.field("pcu_methodology_id", pa.string(), False),
        pa.field("aggregation_schema_version", pa.string(), False),
    ],
)

AGGREGATE_STATISTICS_SCHEMA = _schema(
    "aggregate_statistics",
    [
        pa.field("run_id", pa.string(), False),
        pa.field("metric_name", pa.string(), False),
        pa.field("unit", pa.string(), False),
        pa.field("grouping_type", pa.string(), False),
        pa.field("grouping_id", pa.string(), True),
        pa.field("vehicle_class", pa.string(), True),
        pa.field("movement_type", pa.string(), True),
        pa.field("interval_duration_s", pa.int64(), True),
        pa.field("sample_count", pa.int64(), False),
        pa.field("valid_count", pa.int64(), False),
        pa.field("excluded_count", pa.int64(), False),
        pa.field("mean", pa.float64(), True),
        pa.field("median", pa.float64(), True),
        pa.field("minimum", pa.float64(), True),
        pa.field("maximum", pa.float64(), True),
        pa.field("range_value", pa.float64(), True),
        pa.field("variance", pa.float64(), True),
        pa.field("standard_deviation", pa.float64(), True),
        pa.field("first_quartile", pa.float64(), True),
        pa.field("third_quartile", pa.float64(), True),
        pa.field("interquartile_range", pa.float64(), True),
        pa.field("coefficient_of_variation", pa.float64(), True),
        pa.field("statistic_methodology_version", pa.string(), False),
        pa.field("aggregation_schema_version", pa.string(), False),
    ],
)

AGGREGATION_DIAGNOSTICS_SCHEMA = _schema(
    "aggregation_diagnostics",
    [
        pa.field("run_id", pa.string(), False),
        pa.field("diagnostic_id", pa.string(), False),
        pa.field("event_id", pa.string(), True),
        pa.field("interval_duration_s", pa.int64(), True),
        pa.field("interval_index", pa.int64(), True),
        pa.field("reason", pa.string(), False),
        pa.field("severity", pa.string(), False),
        pa.field("details_json", pa.string(), False),
        pa.field("aggregation_schema_version", pa.string(), False),
    ],
)


class _AggregationWriter:
    def __init__(self, run_directory: str | Path, filename: str, schema: pa.Schema):
        self.run_directory = Path(run_directory)
        self.target_path = self.run_directory / filename
        self.temporary_path = self.run_directory / f".{filename}.{uuid4().hex}.tmp"
        self.schema = schema
        self.row_count = 0
        self._writer: pq.ParquetWriter | None = None
        self._finalized = False

    def __enter__(self) -> Self:
        if not self.run_directory.is_dir():
            raise ArtifactStorageError(
                f"Aggregation artifact directory does not exist: {self.run_directory}"
            )
        if self.target_path.exists():
            raise ArtifactStorageError(
                f"Aggregation artifact exists and will not be overwritten: "
                f"{self.target_path}"
            )
        try:
            self._writer = pq.ParquetWriter(
                str(self.temporary_path), self.schema, compression="zstd"
            )
        except Exception as exc:
            self.temporary_path.unlink(missing_ok=True)
            raise ArtifactStorageError(
                f"Could not open aggregation artifact {self.target_path}: {exc}"
            ) from exc
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        if exc_type is None:
            self.close()
        else:
            self.abort()

    def _write(self, rows: Sequence[Mapping[str, object]]) -> None:
        if self._writer is None:
            raise ArtifactStorageError("Aggregation artifact writer is not open.")
        if not rows:
            return
        try:
            self._writer.write_table(
                pa.Table.from_pylist(list(rows), schema=self.schema)
            )
        except Exception as exc:
            raise ArtifactStorageError(
                f"Could not append aggregation rows to {self.target_path}: {exc}"
            ) from exc
        self.row_count += len(rows)

    def close(self) -> Path:
        if self._finalized:
            return self.target_path
        if self._writer is None:
            raise ArtifactStorageError("Aggregation artifact writer is not open.")
        writer, self._writer = self._writer, None
        try:
            writer.close()
            validate_parquet_candidate(
                self.temporary_path,
                expected_schema=self.schema,
                expected_row_count=self.row_count,
                artifact_label="aggregation artifact",
            )
            os.link(self.temporary_path, self.target_path)
            self.temporary_path.unlink()
        except Exception as exc:
            self.temporary_path.unlink(missing_ok=True)
            if isinstance(exc, ArtifactStorageError):
                raise
            raise ArtifactStorageError(
                f"Could not finalize aggregation artifact {self.target_path}: {exc}"
            ) from exc
        self._finalized = True
        return self.target_path

    def abort(self) -> None:
        if self._writer is not None:
            try:
                self._writer.close()
            except Exception:
                pass
            self._writer = None
        self.temporary_path.unlink(missing_ok=True)


def _rows(values: Sequence[object]) -> list[dict[str, object]]:
    return [
        value.model_dump(mode="json")  # type: ignore[attr-defined]
        for value in values
    ]


class IntervalCountArtifactWriter(_AggregationWriter):
    def __init__(self, run_directory: str | Path):
        super().__init__(run_directory, INTERVAL_COUNT_FILENAME, INTERVAL_COUNT_SCHEMA)

    def write_batch(self, values: Sequence[CrossingIntervalCount]) -> None:
        self._write(_rows(values))


class MovementDemandArtifactWriter(_AggregationWriter):
    def __init__(self, run_directory: str | Path):
        super().__init__(
            run_directory, MOVEMENT_DEMAND_FILENAME, MOVEMENT_DEMAND_SCHEMA
        )

    def write_batch(self, values: Sequence[MovementDemand]) -> None:
        self._write(_rows(values))


class HeadwayArtifactWriter(_AggregationWriter):
    def __init__(self, run_directory: str | Path):
        super().__init__(run_directory, HEADWAY_FILENAME, HEADWAY_SCHEMA)

    def write_batch(self, values: Sequence[HeadwayObservation]) -> None:
        self._write(_rows(values))


class TravelTimeArtifactWriter(_AggregationWriter):
    def __init__(self, run_directory: str | Path):
        super().__init__(run_directory, TRAVEL_TIME_FILENAME, TRAVEL_TIME_SCHEMA)

    def write_batch(self, values: Sequence[TravelTimeObservation]) -> None:
        self._write(_rows(values))


class PcuDemandArtifactWriter(_AggregationWriter):
    def __init__(self, run_directory: str | Path):
        super().__init__(run_directory, PCU_DEMAND_FILENAME, PCU_DEMAND_SCHEMA)

    def write_batch(self, values: Sequence[PcuDemand]) -> None:
        self._write(_rows(values))


class AggregateStatisticsArtifactWriter(_AggregationWriter):
    def __init__(self, run_directory: str | Path):
        super().__init__(
            run_directory,
            AGGREGATE_STATISTICS_FILENAME,
            AGGREGATE_STATISTICS_SCHEMA,
        )

    def write_batch(self, values: Sequence[AggregateStatistic]) -> None:
        self._write(_rows(values))


class AggregationDiagnosticsArtifactWriter(_AggregationWriter):
    def __init__(self, run_directory: str | Path):
        super().__init__(
            run_directory,
            AGGREGATION_DIAGNOSTICS_FILENAME,
            AGGREGATION_DIAGNOSTICS_SCHEMA,
        )

    def write_batch(self, values: Sequence[AggregationDiagnostic]) -> None:
        rows = []
        for value in values:
            row = value.model_dump(mode="json")
            row["details_json"] = json.dumps(
                row.pop("details"), sort_keys=True, separators=(",", ":")
            )
            rows.append(row)
        self._write(rows)


__all__ = [
    "AGGREGATE_STATISTICS_FILENAME",
    "AGGREGATE_STATISTICS_SCHEMA",
    "AGGREGATION_DIAGNOSTICS_FILENAME",
    "AGGREGATION_DIAGNOSTICS_SCHEMA",
    "HEADWAY_FILENAME",
    "HEADWAY_SCHEMA",
    "INTERVAL_COUNT_FILENAME",
    "INTERVAL_COUNT_SCHEMA",
    "MOVEMENT_DEMAND_FILENAME",
    "MOVEMENT_DEMAND_SCHEMA",
    "PCU_DEMAND_FILENAME",
    "PCU_DEMAND_SCHEMA",
    "TRAVEL_TIME_FILENAME",
    "TRAVEL_TIME_SCHEMA",
    "AggregateStatisticsArtifactWriter",
    "AggregationDiagnosticsArtifactWriter",
    "HeadwayArtifactWriter",
    "IntervalCountArtifactWriter",
    "MovementDemandArtifactWriter",
    "PcuDemandArtifactWriter",
    "TravelTimeArtifactWriter",
]
