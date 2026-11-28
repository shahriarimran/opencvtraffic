"""Unit tests for canonical model serialization."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from traffic_junction.domain.enums import AnalysisStatus, TrackingState, VehicleClass
from traffic_junction.domain.models import (
    AnalysisRun,
    BoundingBox,
    Detection,
    RunManifest,
    TrackObservation,
    VideoMetadata,
)


def test_domain_models_serialize_without_framework_objects() -> None:
    created_at = datetime(2026, 7, 25, 15, 30, 12, tzinfo=UTC)
    run = AnalysisRun(
        run_id="20260725T153012Z_a1b2c3d4",
        created_at_utc=created_at,
        status=AnalysisStatus.INITIALIZED,
        video_id="0123456789abcdef",
        video_path="/input/junction.mp4",
        scene_config_id="scene",
        cv_config_id="cv",
        engineering_config_id="engineering",
        software_version="0.0.1",
        artifact_directory="/artifacts/20260725T153012Z_a1b2c3d4",
    )
    manifest = RunManifest(
        analysis_run=run,
        input_files={"video": "/input/junction.mp4"},
        configuration_files={"scene": "/configs/scene.yaml"},
        generated_artifacts=["manifest.json"],
        warnings=[],
        pipeline_stage_reached="video_ingestion",
        created_at_utc=created_at,
    )

    serialized = manifest.model_dump(mode="json")
    json.dumps(serialized)

    assert serialized["analysis_run"]["status"] == "initialized"
    assert serialized["analysis_run"]["created_at_utc"] == "2026-07-25T15:30:12Z"


def test_video_metadata_and_future_detection_are_plain_models() -> None:
    metadata = VideoMetadata(
        video_id="0123456789abcdef",
        source_path="/input/junction.mp4",
        checksum_sha256="0" * 64,
        width_px=1920,
        height_px=1080,
        fps=25.0,
        frame_count=100,
        duration_s=4.0,
        file_size_bytes=1024,
    )
    detection = Detection(
        run_id=metadata.video_id,
        frame_index=0,
        timestamp_s=0.0,
        detection_id="det-1",
        source_class_id=2,
        source_class_name="car",
        vehicle_class=VehicleClass.CAR,
        confidence=0.9,
        bbox=BoundingBox(x1=1, y1=2, x2=3, y2=4),
    )

    assert detection.model_dump()["bbox"] == {
        "x1": 1.0,
        "y1": 2.0,
        "x2": 3.0,
        "y2": 4.0,
    }


@pytest.mark.parametrize(("field", "value"), [("fps", math.inf), ("duration_s", math.nan)])
def test_video_metadata_rejects_non_finite_numbers(field: str, value: float) -> None:
    values = {
        "video_id": "0123456789abcdef",
        "source_path": "/input/junction.mp4",
        "checksum_sha256": "0" * 64,
        "width_px": 1920,
        "height_px": 1080,
        "fps": 25.0,
        "frame_count": 100,
        "duration_s": 4.0,
        "file_size_bytes": 1024,
    }
    values[field] = value

    with pytest.raises(ValidationError):
        VideoMetadata.model_validate(values)


def test_bounding_box_uses_valid_pixel_corner_coordinates() -> None:
    box = BoundingBox(x1=1, y1=2, x2=30, y2=40)

    assert box.model_dump() == {"x1": 1.0, "y1": 2.0, "x2": 30.0, "y2": 40.0}


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"x1": 2, "y1": 1, "x2": 2, "y2": 3}, "must exceed"),
        ({"x1": 1, "y1": 2, "x2": 3, "y2": 2}, "must exceed"),
        ({"x1": 5, "y1": 1, "x2": 2, "y2": 3}, "must exceed"),
        ({"x1": 1, "y1": 5, "x2": 3, "y2": 2}, "must exceed"),
    ],
)
def test_bounding_box_rejects_zero_or_inverted_extent(
    values: dict[str, int],
    message: str,
) -> None:
    with pytest.raises(ValidationError, match=message):
        BoundingBox.model_validate(values)


@pytest.mark.parametrize("value", [math.inf, -math.inf, math.nan])
def test_bounding_box_rejects_non_finite_values(value: float) -> None:
    with pytest.raises(ValidationError):
        BoundingBox(x1=0, y1=0, x2=value, y2=10)


def test_track_observation_rejects_non_active_trajectory_rows() -> None:
    with pytest.raises(ValidationError, match="active associations"):
        TrackObservation(
            run_id="run",
            frame_index=1,
            timestamp_s=0.04,
            track_id="car:1",
            vehicle_class=VehicleClass.CAR,
            confidence=0.9,
            bbox=BoundingBox(x1=1, y1=2, x2=3, y2=4),
            representative_x=2,
            representative_y=4,
            tracking_state=TrackingState.LOST,
            source_detection_id="run:1:0",
        )
