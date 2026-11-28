"""Incremental, atomically finalized canonical tracking artifacts."""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq

from traffic_junction.domain.enums import TrackingState
from traffic_junction.domain.exceptions import ArtifactStorageError
from traffic_junction.domain.models import TrackLifecycleEvent, TrackObservation
from traffic_junction.storage.parquet_validation import validate_parquet_candidate

TRACK_ARTIFACT_FILENAME = "track_observations.parquet"
TRACK_LIFECYCLE_FILENAME = "track_lifecycle.parquet"
TRACK_SCHEMA_VERSION = "1.0.0"
TRACK_LIFECYCLE_SCHEMA_VERSION = "1.0.0"

TRACK_SCHEMA = pa.schema(
    [
        pa.field("run_id", pa.string(), nullable=False),
        pa.field("frame_index", pa.int64(), nullable=False),
        pa.field("timestamp_s", pa.float64(), nullable=False),
        pa.field("track_id", pa.string(), nullable=False),
        pa.field("source_detection_id", pa.string(), nullable=False),
        pa.field("vehicle_class", pa.string(), nullable=False),
        pa.field("confidence", pa.float64(), nullable=False),
        pa.field("x1", pa.float64(), nullable=False),
        pa.field("y1", pa.float64(), nullable=False),
        pa.field("x2", pa.float64(), nullable=False),
        pa.field("y2", pa.float64(), nullable=False),
        pa.field("representative_x", pa.float64(), nullable=False),
        pa.field("representative_y", pa.float64(), nullable=False),
        pa.field("tracking_state", pa.string(), nullable=False),
    ],
    metadata={
        b"traffic_junction_schema": b"track_observations",
        b"traffic_junction_schema_version": TRACK_SCHEMA_VERSION.encode("ascii"),
    },
)

TRACK_LIFECYCLE_SCHEMA = pa.schema(
    [
        pa.field("run_id", pa.string(), nullable=False),
        pa.field("track_id", pa.string(), nullable=False),
        pa.field("event_frame_index", pa.int64(), nullable=False),
        pa.field("event_timestamp_s", pa.float64(), nullable=False),
        pa.field("previous_state", pa.string(), nullable=True),
        pa.field("new_state", pa.string(), nullable=False),
        pa.field("reason", pa.string(), nullable=False),
    ],
    metadata={
        b"traffic_junction_schema": b"track_lifecycle",
        b"traffic_junction_schema_version": TRACK_LIFECYCLE_SCHEMA_VERSION.encode(
            "ascii"
        ),
    },
)


class _ParquetArtifactWriter:
    """Shared collision-safe Parquet lifecycle for canonical row mappings."""

    def __init__(self, run_directory: str | Path, filename: str, schema: pa.Schema):
        self.run_directory = Path(run_directory)
        self.target_path = self.run_directory / filename
        self.temporary_path = self.run_directory / f".{filename}.{uuid4().hex}.tmp"
        self.schema = schema
        self.row_count = 0
        self._writer: pq.ParquetWriter | None = None
        self._finalized = False

    def _open(self) -> None:
        if not self.run_directory.is_dir():
            raise ArtifactStorageError(
                f"Tracking artifact directory does not exist: {self.run_directory}"
            )
        if self.target_path.exists():
            raise ArtifactStorageError(
                f"Tracking artifact already exists and will not be overwritten: "
                f"{self.target_path}"
            )
        try:
            self._writer = pq.ParquetWriter(
                str(self.temporary_path),
                self.schema,
                compression="zstd",
            )
        except KeyboardInterrupt:
            self._cleanup_temporary()
            raise
        except Exception as exc:
            self._cleanup_temporary()
            raise ArtifactStorageError(
                f"Could not open tracking artifact {self.target_path}: {exc}"
            ) from exc

    def _write_rows(self, rows: Sequence[Mapping[str, object]]) -> None:
        if self._writer is None:
            raise ArtifactStorageError("Tracking artifact writer is not open.")
        if not rows:
            return
        try:
            table = pa.Table.from_pylist(list(rows), schema=self.schema)
            self._writer.write_table(table)
        except Exception as exc:
            raise ArtifactStorageError(
                f"Could not append tracking rows to {self.target_path}: {exc}"
            ) from exc
        self.row_count += len(rows)

    def close(self) -> Path:
        if self._finalized:
            return self.target_path
        writer = self._writer
        if writer is None:
            raise ArtifactStorageError("Tracking artifact writer is not open.")
        self._writer = None
        try:
            writer.close()
            validate_parquet_candidate(
                self.temporary_path,
                expected_schema=self.schema,
                expected_row_count=self.row_count,
                artifact_label="tracking artifact",
            )
            os.link(self.temporary_path, self.target_path)
            self.temporary_path.unlink()
        except FileExistsError as exc:
            self._cleanup_temporary()
            raise ArtifactStorageError(
                f"Tracking artifact already exists and will not be overwritten: "
                f"{self.target_path}"
            ) from exc
        except OSError as exc:
            self._cleanup_temporary()
            raise ArtifactStorageError(
                f"Could not finalize tracking artifact {self.target_path}: {exc}"
            ) from exc
        except KeyboardInterrupt:
            self._cleanup_temporary()
            raise
        except Exception as exc:
            self._cleanup_temporary()
            raise ArtifactStorageError(
                f"Could not close tracking artifact {self.target_path}: {exc}"
            ) from exc
        self._finalized = True
        return self.target_path

    def abort(self) -> None:
        writer = self._writer
        self._writer = None
        if writer is not None:
            try:
                writer.close()
            except Exception:
                pass
        self._cleanup_temporary()

    def _exit(self, exc_type: object) -> None:
        if exc_type is None:
            self.close()
        else:
            self.abort()

    def _cleanup_temporary(self) -> None:
        try:
            self.temporary_path.unlink(missing_ok=True)
        except OSError:
            pass


class TrackArtifactWriter(_ParquetArtifactWriter):
    """Write bounded batches of active trajectory observations."""

    def __init__(self, run_directory: str | Path) -> None:
        super().__init__(run_directory, TRACK_ARTIFACT_FILENAME, TRACK_SCHEMA)

    def __enter__(self) -> TrackArtifactWriter:
        self._open()
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self._exit(exc_type)

    def write_batch(self, observations: Sequence[TrackObservation]) -> None:
        """Append active observations without retaining trajectory history."""

        rows = [
            {
                "run_id": observation.run_id,
                "frame_index": observation.frame_index,
                "timestamp_s": observation.timestamp_s,
                "track_id": observation.track_id,
                "source_detection_id": observation.source_detection_id,
                "vehicle_class": observation.vehicle_class.value,
                "confidence": observation.confidence,
                "x1": observation.bbox.x1,
                "y1": observation.bbox.y1,
                "x2": observation.bbox.x2,
                "y2": observation.bbox.y2,
                "representative_x": observation.representative_x,
                "representative_y": observation.representative_y,
                "tracking_state": observation.tracking_state.value,
            }
            for observation in observations
        ]
        self._write_rows(rows)


class TrackLifecycleArtifactWriter(_ParquetArtifactWriter):
    """Write transition events separately from observed trajectory geometry."""

    def __init__(self, run_directory: str | Path) -> None:
        super().__init__(
            run_directory,
            TRACK_LIFECYCLE_FILENAME,
            TRACK_LIFECYCLE_SCHEMA,
        )
        self.lost_event_count = 0
        self.terminated_event_count = 0

    def __enter__(self) -> TrackLifecycleArtifactWriter:
        self._open()
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self._exit(exc_type)

    def write_batch(self, events: Sequence[TrackLifecycleEvent]) -> None:
        """Append lifecycle transitions without duplicated last-known boxes."""

        rows = [
            {
                "run_id": event.run_id,
                "track_id": event.track_id,
                "event_frame_index": event.event_frame_index,
                "event_timestamp_s": event.event_timestamp_s,
                "previous_state": (
                    event.previous_state.value
                    if event.previous_state is not None
                    else None
                ),
                "new_state": event.new_state.value,
                "reason": event.reason.value,
            }
            for event in events
        ]
        self._write_rows(rows)
        self.lost_event_count += sum(
            event.new_state is TrackingState.LOST for event in events
        )
        self.terminated_event_count += sum(
            event.new_state is TrackingState.TERMINATED for event in events
        )


__all__ = [
    "TRACK_ARTIFACT_FILENAME",
    "TRACK_LIFECYCLE_FILENAME",
    "TRACK_LIFECYCLE_SCHEMA",
    "TRACK_LIFECYCLE_SCHEMA_VERSION",
    "TRACK_SCHEMA",
    "TRACK_SCHEMA_VERSION",
    "TrackArtifactWriter",
    "TrackLifecycleArtifactWriter",
]
