"""Atomic, versioned Stage 4 Parquet artifacts."""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq

from traffic_junction.domain.exceptions import ArtifactStorageError
from traffic_junction.domain.models import GateState, SceneAssignment, TrajectoryPoint
from traffic_junction.storage.parquet_validation import validate_parquet_candidate

SCENE_ASSIGNMENT_FILENAME = "scene_assignments.parquet"
TRAJECTORY_POINT_FILENAME = "trajectory_points.parquet"
GATE_STATE_FILENAME = "gate_states.parquet"
SCENE_ASSIGNMENT_SCHEMA_VERSION = "1.0.0"
TRAJECTORY_POINT_SCHEMA_VERSION = "1.0.0"
GATE_STATE_SCHEMA_VERSION = "1.0.0"

SCENE_ASSIGNMENT_SCHEMA = pa.schema(
    [
        pa.field("run_id", pa.string(), nullable=False),
        pa.field("frame_index", pa.int64(), nullable=False),
        pa.field("timestamp_s", pa.float64(), nullable=False),
        pa.field("track_id", pa.string(), nullable=False),
        pa.field("representative_x", pa.float64(), nullable=False),
        pa.field("representative_y", pa.float64(), nullable=False),
        pa.field("coordinate_system", pa.string(), nullable=False),
        pa.field("assignment_status", pa.string(), nullable=False),
        pa.field("approach_id", pa.string(), nullable=True),
        pa.field("lane_id", pa.string(), nullable=True),
        pa.field(
            "zone_ids",
            pa.list_(pa.field("element", pa.string())),
            nullable=False,
        ),
        pa.field("ambiguity_reason", pa.string(), nullable=True),
    ],
    metadata={
        b"traffic_junction_schema": b"scene_assignments",
        b"traffic_junction_schema_version": (
            SCENE_ASSIGNMENT_SCHEMA_VERSION.encode("ascii")
        ),
    },
)

TRAJECTORY_POINT_SCHEMA = pa.schema(
    [
        pa.field("run_id", pa.string(), nullable=False),
        pa.field("frame_index", pa.int64(), nullable=False),
        pa.field("timestamp_s", pa.float64(), nullable=False),
        pa.field("track_id", pa.string(), nullable=False),
        pa.field("representative_x", pa.float64(), nullable=False),
        pa.field("representative_y", pa.float64(), nullable=False),
        pa.field("approach_id", pa.string(), nullable=True),
        pa.field("lane_id", pa.string(), nullable=True),
        pa.field("sample_count", pa.int64(), nullable=False),
        pa.field("elapsed_s", pa.float64(), nullable=False),
        pa.field("displacement_px", pa.float64(), nullable=False),
        pa.field("velocity_x_px_per_s", pa.float64(), nullable=True),
        pa.field("velocity_y_px_per_s", pa.float64(), nullable=True),
        pa.field("heading_degrees", pa.float64(), nullable=True),
        pa.field("motion_state", pa.string(), nullable=False),
        pa.field("travel_direction", pa.string(), nullable=False),
        pa.field("direction_valid", pa.bool_(), nullable=False),
        pa.field("direction_reason", pa.string(), nullable=False),
    ],
    metadata={
        b"traffic_junction_schema": b"trajectory_points",
        b"traffic_junction_schema_version": TRAJECTORY_POINT_SCHEMA_VERSION.encode(
            "ascii"
        ),
    },
)

GATE_STATE_SCHEMA = pa.schema(
    [
        pa.field("run_id", pa.string(), nullable=False),
        pa.field("frame_index", pa.int64(), nullable=False),
        pa.field("timestamp_s", pa.float64(), nullable=False),
        pa.field("track_id", pa.string(), nullable=False),
        pa.field("gate_id", pa.string(), nullable=False),
        pa.field("signed_distance_px", pa.float64(), nullable=False),
        pa.field("projection_fraction", pa.float64(), nullable=False),
        pa.field("within_segment_extent", pa.bool_(), nullable=False),
        pa.field("within_proximity_buffer", pa.bool_(), nullable=False),
        pa.field("side", pa.string(), nullable=False),
        pa.field("relevance_scope", pa.string(), nullable=False),
    ],
    metadata={
        b"traffic_junction_schema": b"gate_states",
        b"traffic_junction_schema_version": GATE_STATE_SCHEMA_VERSION.encode("ascii"),
    },
)


class _SceneParquetWriter:
    """Shared collision-safe lifecycle for Stage 4 row mappings."""

    def __init__(
        self,
        run_directory: str | Path,
        *,
        filename: str,
        schema: pa.Schema,
    ) -> None:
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
                f"Scene artifact directory does not exist: {self.run_directory}"
            )
        if self.target_path.exists():
            raise ArtifactStorageError(
                f"Scene artifact already exists and will not be overwritten: "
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
                f"Could not open scene artifact {self.target_path}: {exc}"
            ) from exc

    def _write_rows(self, rows: Sequence[Mapping[str, object]]) -> None:
        if self._writer is None:
            raise ArtifactStorageError("Scene artifact writer is not open.")
        if not rows:
            return
        try:
            self._writer.write_table(
                pa.Table.from_pylist(list(rows), schema=self.schema)
            )
        except Exception as exc:
            raise ArtifactStorageError(
                f"Could not append scene rows to {self.target_path}: {exc}"
            ) from exc
        self.row_count += len(rows)

    def close(self) -> Path:
        if self._finalized:
            return self.target_path
        writer = self._writer
        if writer is None:
            raise ArtifactStorageError("Scene artifact writer is not open.")
        self._writer = None
        try:
            writer.close()
            validate_parquet_candidate(
                self.temporary_path,
                expected_schema=self.schema,
                expected_row_count=self.row_count,
                artifact_label="scene artifact",
            )
            os.link(self.temporary_path, self.target_path)
            self.temporary_path.unlink()
        except FileExistsError as exc:
            self._cleanup_temporary()
            raise ArtifactStorageError(
                f"Scene artifact already exists and will not be overwritten: "
                f"{self.target_path}"
            ) from exc
        except OSError as exc:
            self._cleanup_temporary()
            raise ArtifactStorageError(
                f"Could not finalize scene artifact {self.target_path}: {exc}"
            ) from exc
        except KeyboardInterrupt:
            self._cleanup_temporary()
            raise
        except Exception as exc:
            self._cleanup_temporary()
            raise ArtifactStorageError(
                f"Could not close scene artifact {self.target_path}: {exc}"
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


class SceneAssignmentArtifactWriter(_SceneParquetWriter):
    """Write canonical scene assignments."""

    def __init__(self, run_directory: str | Path) -> None:
        super().__init__(
            run_directory,
            filename=SCENE_ASSIGNMENT_FILENAME,
            schema=SCENE_ASSIGNMENT_SCHEMA,
        )

    def __enter__(self) -> SceneAssignmentArtifactWriter:
        self._open()
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self._exit(exc_type)

    def write_batch(self, values: Sequence[SceneAssignment]) -> None:
        self._write_rows(
            [
                {
                    "run_id": value.run_id,
                    "frame_index": value.frame_index,
                    "timestamp_s": value.timestamp_s,
                    "track_id": value.track_id,
                    "representative_x": value.representative_x,
                    "representative_y": value.representative_y,
                    "coordinate_system": value.coordinate_system.value,
                    "assignment_status": value.assignment_status.value,
                    "approach_id": value.approach_id,
                    "lane_id": value.lane_id,
                    "zone_ids": value.zone_ids,
                    "ambiguity_reason": value.ambiguity_reason,
                }
                for value in values
            ]
        )


class TrajectoryPointArtifactWriter(_SceneParquetWriter):
    """Write bounded-history pixel motion estimates."""

    def __init__(self, run_directory: str | Path) -> None:
        super().__init__(
            run_directory,
            filename=TRAJECTORY_POINT_FILENAME,
            schema=TRAJECTORY_POINT_SCHEMA,
        )

    def __enter__(self) -> TrajectoryPointArtifactWriter:
        self._open()
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self._exit(exc_type)

    def write_batch(self, values: Sequence[TrajectoryPoint]) -> None:
        self._write_rows(
            [
                {
                    "run_id": value.run_id,
                    "frame_index": value.frame_index,
                    "timestamp_s": value.timestamp_s,
                    "track_id": value.track_id,
                    "representative_x": value.representative_x,
                    "representative_y": value.representative_y,
                    "approach_id": value.approach_id,
                    "lane_id": value.lane_id,
                    "sample_count": value.sample_count,
                    "elapsed_s": value.elapsed_s,
                    "displacement_px": value.displacement_px,
                    "velocity_x_px_per_s": value.velocity_x_px_per_s,
                    "velocity_y_px_per_s": value.velocity_y_px_per_s,
                    "heading_degrees": value.heading_degrees,
                    "motion_state": value.motion_state.value,
                    "travel_direction": value.travel_direction.value,
                    "direction_valid": value.direction_valid,
                    "direction_reason": value.direction_reason,
                }
                for value in values
            ]
        )


class GateStateArtifactWriter(_SceneParquetWriter):
    """Write geometric gate-state diagnostics without crossing semantics."""

    def __init__(self, run_directory: str | Path) -> None:
        super().__init__(
            run_directory,
            filename=GATE_STATE_FILENAME,
            schema=GATE_STATE_SCHEMA,
        )

    def __enter__(self) -> GateStateArtifactWriter:
        self._open()
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self._exit(exc_type)

    def write_batch(self, values: Sequence[GateState]) -> None:
        self._write_rows(
            [
                {
                    "run_id": value.run_id,
                    "frame_index": value.frame_index,
                    "timestamp_s": value.timestamp_s,
                    "track_id": value.track_id,
                    "gate_id": value.gate_id,
                    "signed_distance_px": value.signed_distance_px,
                    "projection_fraction": value.projection_fraction,
                    "within_segment_extent": value.within_segment_extent,
                    "within_proximity_buffer": value.within_proximity_buffer,
                    "side": value.side.value,
                    "relevance_scope": value.relevance_scope,
                }
                for value in values
            ]
        )


__all__ = [
    "GATE_STATE_FILENAME",
    "GATE_STATE_SCHEMA",
    "GATE_STATE_SCHEMA_VERSION",
    "GateStateArtifactWriter",
    "SCENE_ASSIGNMENT_FILENAME",
    "SCENE_ASSIGNMENT_SCHEMA",
    "SCENE_ASSIGNMENT_SCHEMA_VERSION",
    "SceneAssignmentArtifactWriter",
    "TRAJECTORY_POINT_FILENAME",
    "TRAJECTORY_POINT_SCHEMA",
    "TRAJECTORY_POINT_SCHEMA_VERSION",
    "TrajectoryPointArtifactWriter",
]
