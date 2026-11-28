"""Incremental, atomically finalized Parquet storage for detections."""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq

from traffic_junction.domain.exceptions import ArtifactStorageError
from traffic_junction.domain.models import Detection
from traffic_junction.storage.parquet_validation import validate_parquet_candidate

DETECTION_ARTIFACT_FILENAME = "detections.parquet"
DETECTION_SCHEMA_VERSION = "1.0.0"
DETECTION_SCHEMA = pa.schema(
    [
        pa.field("run_id", pa.string(), nullable=False),
        pa.field("frame_index", pa.int64(), nullable=False),
        pa.field("timestamp_s", pa.float64(), nullable=False),
        pa.field("detection_id", pa.string(), nullable=False),
        pa.field("source_class_id", pa.int64(), nullable=False),
        pa.field("source_class_name", pa.string(), nullable=False),
        pa.field("vehicle_class", pa.string(), nullable=False),
        pa.field("confidence", pa.float64(), nullable=False),
        pa.field("x1", pa.float64(), nullable=False),
        pa.field("y1", pa.float64(), nullable=False),
        pa.field("x2", pa.float64(), nullable=False),
        pa.field("y2", pa.float64(), nullable=False),
    ],
    metadata={
        b"traffic_junction_schema": b"detections",
        b"traffic_junction_schema_version": DETECTION_SCHEMA_VERSION.encode("ascii"),
    },
)


class DetectionArtifactWriter:
    """Write bounded detection batches to one stable Parquet artifact."""

    def __init__(
        self,
        run_directory: str | Path,
        *,
        filename: str = DETECTION_ARTIFACT_FILENAME,
    ) -> None:
        """Prepare an exclusive artifact target and unique temporary path."""

        self.run_directory = Path(run_directory)
        self.target_path = self.run_directory / filename
        self.temporary_path = self.run_directory / f".{filename}.{uuid4().hex}.tmp"
        self.row_count = 0
        self._writer: pq.ParquetWriter | None = None
        self._finalized = False

    def __enter__(self) -> DetectionArtifactWriter:
        """Open a Parquet writer without touching the final target."""

        if not self.run_directory.is_dir():
            raise ArtifactStorageError(
                f"Detection artifact directory does not exist: {self.run_directory}"
            )
        if self.target_path.exists():
            raise ArtifactStorageError(
                f"Detection artifact already exists and will not be overwritten: "
                f"{self.target_path}"
            )
        try:
            self._writer = pq.ParquetWriter(
                str(self.temporary_path),
                DETECTION_SCHEMA,
                compression="zstd",
            )
        except KeyboardInterrupt:
            self._cleanup_temporary()
            raise
        except Exception as exc:
            self._cleanup_temporary()
            raise ArtifactStorageError(
                f"Could not open detection artifact {self.target_path}: {exc}"
            ) from exc
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        """Finalize on success and remove temporary data on failure."""

        if exc_type is None:
            self.close()
        else:
            self.abort()

    def write_batch(self, detections: Sequence[Detection]) -> None:
        """Append one bounded batch of canonical detections."""

        if self._writer is None:
            raise ArtifactStorageError("Detection artifact writer is not open.")
        if not detections:
            return

        rows = [
            {
                "run_id": detection.run_id,
                "frame_index": detection.frame_index,
                "timestamp_s": detection.timestamp_s,
                "detection_id": detection.detection_id,
                "source_class_id": detection.source_class_id,
                "source_class_name": detection.source_class_name,
                "vehicle_class": detection.vehicle_class.value,
                "confidence": detection.confidence,
                "x1": detection.bbox.x1,
                "y1": detection.bbox.y1,
                "x2": detection.bbox.x2,
                "y2": detection.bbox.y2,
            }
            for detection in detections
        ]
        try:
            table = pa.Table.from_pylist(rows, schema=DETECTION_SCHEMA)
            self._writer.write_table(table)
        except Exception as exc:
            raise ArtifactStorageError(
                f"Could not append detections to {self.target_path}: {exc}"
            ) from exc
        self.row_count += len(rows)

    def close(self) -> Path:
        """Close and atomically publish the final artifact without overwrite."""

        if self._finalized:
            return self.target_path
        writer = self._writer
        if writer is None:
            raise ArtifactStorageError("Detection artifact writer is not open.")
        self._writer = None
        try:
            writer.close()
            validate_parquet_candidate(
                self.temporary_path,
                expected_schema=DETECTION_SCHEMA,
                expected_row_count=self.row_count,
                artifact_label="detection artifact",
            )
            os.link(self.temporary_path, self.target_path)
            self.temporary_path.unlink()
        except FileExistsError as exc:
            self._cleanup_temporary()
            raise ArtifactStorageError(
                f"Detection artifact already exists and will not be overwritten: "
                f"{self.target_path}"
            ) from exc
        except OSError as exc:
            self._cleanup_temporary()
            raise ArtifactStorageError(
                f"Could not finalize detection artifact {self.target_path}: {exc}"
            ) from exc
        except KeyboardInterrupt:
            self._cleanup_temporary()
            raise
        except Exception as exc:
            self._cleanup_temporary()
            raise ArtifactStorageError(
                f"Could not close detection artifact {self.target_path}: {exc}"
            ) from exc
        self._finalized = True
        return self.target_path

    def abort(self) -> None:
        """Close any native writer and remove its temporary file."""

        writer = self._writer
        self._writer = None
        if writer is not None:
            try:
                writer.close()
            except Exception:
                pass
        self._cleanup_temporary()

    def _cleanup_temporary(self) -> None:
        try:
            self.temporary_path.unlink(missing_ok=True)
        except OSError:
            pass


__all__ = [
    "DETECTION_ARTIFACT_FILENAME",
    "DETECTION_SCHEMA",
    "DETECTION_SCHEMA_VERSION",
    "DetectionArtifactWriter",
]
