"""Atomic, explicitly versioned Stage 5 Parquet artifacts."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Self
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq

from traffic_junction.domain.exceptions import ArtifactStorageError
from traffic_junction.domain.models import (
    CrossingEvent,
    EventDiagnostic,
    MovementEvent,
    ZoneEvent,
)
from traffic_junction.storage.parquet_validation import validate_parquet_candidate

CROSSING_EVENT_FILENAME = "crossing_events.parquet"
ZONE_EVENT_FILENAME = "zone_events.parquet"
MOVEMENT_EVENT_FILENAME = "movement_events.parquet"
EVENT_DIAGNOSTIC_FILENAME = "event_diagnostics.parquet"
CROSSING_EVENT_SCHEMA_VERSION = "1.0.0"
ZONE_EVENT_SCHEMA_VERSION = "1.0.0"
MOVEMENT_EVENT_SCHEMA_VERSION = "1.0.0"
EVENT_DIAGNOSTIC_SCHEMA_VERSION = "1.0.0"


def _schema(name: str, version: str, fields: list[pa.Field]) -> pa.Schema:
    return pa.schema(
        fields,
        metadata={
            b"traffic_junction_schema": name.encode("ascii"),
            b"traffic_junction_schema_version": version.encode("ascii"),
        },
    )


CROSSING_EVENT_SCHEMA = _schema(
    "crossing_events",
    CROSSING_EVENT_SCHEMA_VERSION,
    [
        pa.field("run_id", pa.string(), False),
        pa.field("event_id", pa.string(), False),
        pa.field("event_key", pa.string(), False),
        pa.field("event_type", pa.string(), False),
        pa.field("acceptance", pa.string(), False),
        pa.field("track_id", pa.string(), False),
        pa.field("vehicle_class", pa.string(), False),
        pa.field("gate_id", pa.string(), False),
        pa.field("crossing_direction", pa.string(), False),
        pa.field("travel_direction", pa.string(), False),
        pa.field("event_frame_index", pa.int64(), False),
        pa.field("event_timestamp_s", pa.float64(), False),
        pa.field("crossing_x", pa.float64(), False),
        pa.field("crossing_y", pa.float64(), False),
        pa.field("coordinate_system", pa.string(), False),
        pa.field("previous_frame_index", pa.int64(), False),
        pa.field("current_frame_index", pa.int64(), False),
        pa.field("previous_signed_distance_px", pa.float64(), False),
        pa.field("current_signed_distance_px", pa.float64(), False),
        pa.field("gate_projection_fraction", pa.float64(), False),
        pa.field("confidence", pa.float64(), False),
        pa.field("origin_approach_id", pa.string(), True),
        pa.field("lane_id", pa.string(), True),
    ],
)

ZONE_EVENT_SCHEMA = _schema(
    "zone_events",
    ZONE_EVENT_SCHEMA_VERSION,
    [
        pa.field("run_id", pa.string(), False),
        pa.field("event_id", pa.string(), False),
        pa.field("event_key", pa.string(), False),
        pa.field("event_type", pa.string(), False),
        pa.field("track_id", pa.string(), False),
        pa.field("vehicle_class", pa.string(), False),
        pa.field("zone_id", pa.string(), False),
        pa.field("zone_type", pa.string(), False),
        pa.field("approach_id", pa.string(), True),
        pa.field("previous_zone_id", pa.string(), True),
        pa.field("next_zone_id", pa.string(), True),
        pa.field("event_frame_index", pa.int64(), False),
        pa.field("event_timestamp_s", pa.float64(), False),
        pa.field("confirmation_frame_index", pa.int64(), False),
        pa.field("confirmation_timestamp_s", pa.float64(), False),
        pa.field("representative_x", pa.float64(), False),
        pa.field("representative_y", pa.float64(), False),
        pa.field("coordinate_system", pa.string(), False),
        pa.field("confidence", pa.float64(), False),
    ],
)

MOVEMENT_EVENT_SCHEMA = _schema(
    "movement_events",
    MOVEMENT_EVENT_SCHEMA_VERSION,
    [
        pa.field("run_id", pa.string(), False),
        pa.field("event_id", pa.string(), False),
        pa.field("event_key", pa.string(), False),
        pa.field("event_type", pa.string(), False),
        pa.field("track_id", pa.string(), False),
        pa.field("vehicle_class", pa.string(), False),
        pa.field("movement_definition_id", pa.string(), True),
        pa.field("movement_type", pa.string(), False),
        pa.field("movement_status", pa.string(), False),
        pa.field("origin_zone_id", pa.string(), True),
        pa.field("destination_zone_id", pa.string(), True),
        pa.field("origin_approach_id", pa.string(), True),
        pa.field("destination_approach_id", pa.string(), True),
        pa.field("origin_zone_event_id", pa.string(), True),
        pa.field("destination_zone_event_id", pa.string(), True),
        pa.field("junction_zone_event_id", pa.string(), True),
        pa.field("event_frame_index", pa.int64(), False),
        pa.field("event_timestamp_s", pa.float64(), False),
        pa.field("started_frame_index", pa.int64(), True),
        pa.field("started_timestamp_s", pa.float64(), True),
        pa.field("travel_time_s", pa.float64(), True),
        pa.field("confidence", pa.float64(), False),
        pa.field("uncertainty_reason", pa.string(), True),
    ],
)

EVENT_DIAGNOSTIC_SCHEMA = _schema(
    "event_diagnostics",
    EVENT_DIAGNOSTIC_SCHEMA_VERSION,
    [
        pa.field("run_id", pa.string(), False),
        pa.field("diagnostic_id", pa.string(), False),
        pa.field("event_type", pa.string(), False),
        pa.field("track_id", pa.string(), False),
        pa.field("event_frame_index", pa.int64(), False),
        pa.field("event_timestamp_s", pa.float64(), False),
        pa.field("reason", pa.string(), False),
        pa.field("severity", pa.string(), False),
        pa.field("gate_id", pa.string(), True),
        pa.field("zone_id", pa.string(), True),
        pa.field("movement_definition_id", pa.string(), True),
        pa.field("candidate_event_key", pa.string(), True),
        pa.field("details_json", pa.string(), False),
    ],
)


class _EventParquetWriter:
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
                f"Event artifact directory does not exist: {self.run_directory}"
            )
        if self.target_path.exists():
            raise ArtifactStorageError(
                f"Event artifact already exists and will not be overwritten: "
                f"{self.target_path}"
            )
        try:
            self._writer = pq.ParquetWriter(
                str(self.temporary_path), self.schema, compression="zstd"
            )
        except KeyboardInterrupt:
            self.temporary_path.unlink(missing_ok=True)
            raise
        except Exception as exc:
            self.temporary_path.unlink(missing_ok=True)
            raise ArtifactStorageError(
                f"Could not open event artifact {self.target_path}: {exc}"
            ) from exc
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        if exc_type is None:
            self.close()
        else:
            self.abort()

    def _write(self, rows: Sequence[Mapping[str, object]]) -> None:
        if self._writer is None:
            raise ArtifactStorageError("Event artifact writer is not open.")
        if rows:
            try:
                self._writer.write_table(
                    pa.Table.from_pylist(list(rows), schema=self.schema)
                )
            except Exception as exc:
                raise ArtifactStorageError(
                    f"Could not append event rows to {self.target_path}: {exc}"
                ) from exc
            self.row_count += len(rows)

    def close(self) -> Path:
        if self._finalized:
            return self.target_path
        if self._writer is None:
            raise ArtifactStorageError("Event artifact writer is not open.")
        writer, self._writer = self._writer, None
        try:
            writer.close()
            validate_parquet_candidate(
                self.temporary_path,
                expected_schema=self.schema,
                expected_row_count=self.row_count,
                artifact_label="event artifact",
            )
            os.link(self.temporary_path, self.target_path)
            self.temporary_path.unlink()
        except Exception as exc:
            self.temporary_path.unlink(missing_ok=True)
            if isinstance(exc, ArtifactStorageError):
                raise
            raise ArtifactStorageError(
                f"Could not finalize event artifact {self.target_path}: {exc}"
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


def _plain(model: object) -> dict[str, object]:
    return model.model_dump(mode="json")  # type: ignore[attr-defined, no-any-return]


class CrossingEventArtifactWriter(_EventParquetWriter):
    def __init__(self, run_directory: str | Path):
        super().__init__(run_directory, CROSSING_EVENT_FILENAME, CROSSING_EVENT_SCHEMA)

    def write_batch(self, values: Sequence[CrossingEvent]) -> None:
        self._write([_plain(value) for value in values])


class ZoneEventArtifactWriter(_EventParquetWriter):
    def __init__(self, run_directory: str | Path):
        super().__init__(run_directory, ZONE_EVENT_FILENAME, ZONE_EVENT_SCHEMA)

    def write_batch(self, values: Sequence[ZoneEvent]) -> None:
        self._write([_plain(value) for value in values])


class MovementEventArtifactWriter(_EventParquetWriter):
    def __init__(self, run_directory: str | Path):
        super().__init__(run_directory, MOVEMENT_EVENT_FILENAME, MOVEMENT_EVENT_SCHEMA)

    def write_batch(self, values: Sequence[MovementEvent]) -> None:
        self._write([_plain(value) for value in values])


class EventDiagnosticArtifactWriter(_EventParquetWriter):
    def __init__(self, run_directory: str | Path):
        super().__init__(
            run_directory, EVENT_DIAGNOSTIC_FILENAME, EVENT_DIAGNOSTIC_SCHEMA
        )

    def write_batch(self, values: Sequence[EventDiagnostic]) -> None:
        rows = []
        for value in values:
            row = _plain(value)
            row["details_json"] = json.dumps(
                row.pop("details"), sort_keys=True, separators=(",", ":")
            )
            rows.append(row)
        self._write(rows)


__all__ = [
    "CROSSING_EVENT_FILENAME",
    "CROSSING_EVENT_SCHEMA",
    "CROSSING_EVENT_SCHEMA_VERSION",
    "CrossingEventArtifactWriter",
    "EVENT_DIAGNOSTIC_FILENAME",
    "EVENT_DIAGNOSTIC_SCHEMA",
    "EVENT_DIAGNOSTIC_SCHEMA_VERSION",
    "EventDiagnosticArtifactWriter",
    "MOVEMENT_EVENT_FILENAME",
    "MOVEMENT_EVENT_SCHEMA",
    "MOVEMENT_EVENT_SCHEMA_VERSION",
    "MovementEventArtifactWriter",
    "ZONE_EVENT_FILENAME",
    "ZONE_EVENT_SCHEMA",
    "ZONE_EVENT_SCHEMA_VERSION",
    "ZoneEventArtifactWriter",
]
