"""Tests for incremental, schema-stable detection artifacts."""

from __future__ import annotations

from pathlib import Path

import pyarrow.parquet as pq
import pytest

from traffic_junction.domain.enums import VehicleClass
from traffic_junction.domain.exceptions import ArtifactStorageError
from traffic_junction.domain.models import BoundingBox, Detection
from traffic_junction.storage import detection_artifact as artifact_module
from traffic_junction.storage.detection_artifact import (
    DETECTION_SCHEMA,
    DETECTION_SCHEMA_VERSION,
    DetectionArtifactWriter,
)


def make_detection(index: int = 0) -> Detection:
    """Build one canonical detection."""

    return Detection(
        run_id="run-artifact",
        frame_index=index,
        timestamp_s=index / 25,
        detection_id=f"run-artifact:{index}:0",
        source_class_id=2,
        source_class_name="car",
        vehicle_class=VehicleClass.CAR,
        confidence=0.91,
        bbox=BoundingBox(x1=10, y1=20, x2=40, y2=60),
    )


def test_writer_appends_batches_with_stable_schema(tmp_path: Path) -> None:
    with DetectionArtifactWriter(tmp_path) as writer:
        writer.write_batch([make_detection(0)])
        writer.write_batch([])
        writer.write_batch([make_detection(1), make_detection(2)])

    table = pq.read_table(writer.target_path)
    assert writer.row_count == 3
    assert table.schema == DETECTION_SCHEMA
    assert table.column_names == DETECTION_SCHEMA.names
    assert table.column("detection_id").to_pylist() == [
        "run-artifact:0:0",
        "run-artifact:1:0",
        "run-artifact:2:0",
    ]
    assert (
        table.schema.metadata[b"traffic_junction_schema_version"].decode()
        == DETECTION_SCHEMA_VERSION
    )


def test_writer_publishes_valid_empty_artifact(tmp_path: Path) -> None:
    with DetectionArtifactWriter(tmp_path) as writer:
        pass

    table = pq.read_table(writer.target_path)
    assert table.num_rows == 0
    assert table.schema == DETECTION_SCHEMA


def test_writer_refuses_to_overwrite_existing_artifact(tmp_path: Path) -> None:
    target = tmp_path / "detections.parquet"
    target.write_bytes(b"existing")

    with pytest.raises(ArtifactStorageError, match="will not be overwritten"):
        with DetectionArtifactWriter(tmp_path):
            pass

    assert target.read_bytes() == b"existing"


def test_writer_removes_temporary_artifact_when_batch_fails(
    tmp_path: Path,
) -> None:
    writer = DetectionArtifactWriter(tmp_path)

    with pytest.raises(RuntimeError, match="pipeline failure"):
        with writer:
            writer.write_batch([make_detection()])
            raise RuntimeError("pipeline failure")

    assert not writer.target_path.exists()
    assert not writer.temporary_path.exists()


def test_writer_rejects_failed_readback_before_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    writer = DetectionArtifactWriter(tmp_path)

    def reject_candidate(*_: object, **__: object) -> None:
        raise ArtifactStorageError("simulated readback failure")

    monkeypatch.setattr(
        artifact_module,
        "validate_parquet_candidate",
        reject_candidate,
    )

    with pytest.raises(ArtifactStorageError, match="readback failure"):
        with writer:
            writer.write_batch([make_detection()])

    assert not writer.target_path.exists()
    assert not writer.temporary_path.exists()
