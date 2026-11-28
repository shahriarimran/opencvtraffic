"""Integration tests for immutable canonical-track scene reprocessing."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import cv2
import numpy as np
import pyarrow.parquet as pq
import pytest
import yaml

import traffic_junction.orchestration.reprocess_scene as reprocess_module
from traffic_junction.domain.enums import AnalysisStatus, TrackingState, VehicleClass
from traffic_junction.domain.exceptions import ArtifactStorageError, ReportingError
from traffic_junction.domain.models import (
    AnalysisRun,
    BoundingBox,
    RunManifest,
    TrackingRunSummary,
    TrackObservation,
    VideoMetadata,
)
from traffic_junction.orchestration.reprocess_scene import SceneReprocessService
from traffic_junction.storage.scene_artifact import (
    GATE_STATE_SCHEMA,
    SCENE_ASSIGNMENT_SCHEMA,
    TRAJECTORY_POINT_SCHEMA,
)
from traffic_junction.storage.track_artifact import (
    TRACK_LIFECYCLE_SCHEMA_VERSION,
    TRACK_SCHEMA_VERSION,
    TrackArtifactWriter,
    TrackLifecycleArtifactWriter,
)
from traffic_junction.video_io.checksum import calculate_file_sha256


def _video(path: Path) -> Path:
    writer = cv2.VideoWriter(
        str(path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        10,
        (64, 48),
    )
    if not writer.isOpened():
        raise RuntimeError("OpenCV mp4v support is required for reprocessing tests.")
    try:
        for value in (20, 30, 40):
            writer.write(np.full((48, 64, 3), value, dtype=np.uint8))
    finally:
        writer.release()
    return path


def _source_run(tmp_path: Path, *, observation_count: int = 2) -> Path:
    run_id = "20260725T000000Z_parent00"
    run_directory = tmp_path / run_id
    run_directory.mkdir()
    video = _video(tmp_path / "source.mp4")
    checksum = calculate_file_sha256(video)
    metadata = VideoMetadata(
        video_id=checksum[:16],
        source_path=str(video),
        checksum_sha256=checksum,
        width_px=64,
        height_px=48,
        fps=10,
        frame_count=3,
        duration_s=0.3,
        file_size_bytes=video.stat().st_size,
    )
    (run_directory / "video_metadata.json").write_text(
        metadata.model_dump_json(indent=2),
        encoding="utf-8",
    )
    observations = [
        TrackObservation(
            run_id=run_id,
            frame_index=index,
            timestamp_s=index / 10,
            track_id="car:1",
            vehicle_class=VehicleClass.CAR,
            confidence=0.9,
            bbox=BoundingBox(x1=50, y1=30, x2=60, y2=40),
            representative_x=55,
            representative_y=40,
            tracking_state=TrackingState.ACTIVE,
            source_detection_id=f"{run_id}:{index}:0",
        )
        for index in range(observation_count)
    ]
    with TrackArtifactWriter(run_directory) as writer:
        writer.write_batch(observations)
    with TrackLifecycleArtifactWriter(run_directory):
        pass
    created = datetime.now(UTC)
    manifest = RunManifest(
        analysis_run=AnalysisRun(
            run_id=run_id,
            created_at_utc=created,
            status=AnalysisStatus.COMPLETED,
            video_id=metadata.video_id,
            video_path=str(video),
            scene_config_id="original",
            cv_config_id="cv",
            engineering_config_id="engineering",
            software_version="test",
            artifact_directory=str(run_directory),
        ),
        input_files={"video": str(video)},
        configuration_files={
            "scene": "scene.yaml",
            "computer_vision": "cv.yaml",
            "engineering": "engineering.yaml",
        },
        generated_artifacts=[
            "manifest.json",
            "video_metadata.json",
            "track_observations.parquet",
            "track_lifecycle.parquet",
        ],
        warnings=[],
        pipeline_stage_reached="multi_object_tracking",
        created_at_utc=created,
        tracking=TrackingRunSummary(
            tracker_type="bytetrack",
            tracker_backend="test",
            tracker_version="test",
            track_high_threshold=0.5,
            track_low_threshold=0.1,
            match_threshold=0.8,
            track_buffer_frames=30,
            observation_row_count=observation_count,
            lifecycle_event_row_count=0,
            unique_track_count=1 if observation_count else 0,
            active_observation_count=observation_count,
            lost_event_count=0,
            terminated_track_count=0,
            track_schema_version=TRACK_SCHEMA_VERSION,
            lifecycle_schema_version=TRACK_LIFECYCLE_SCHEMA_VERSION,
        ),
    )
    (run_directory / "manifest.json").write_text(
        manifest.model_dump_json(indent=2),
        encoding="utf-8",
    )
    return run_directory


def _empty_scene(source_run: Path, path: Path) -> Path:
    metadata = VideoMetadata.model_validate_json(
        (source_run / "video_metadata.json").read_text(encoding="utf-8")
    )
    path.write_text(
        yaml.safe_dump(
            {
                "scene_id": "empty_draft",
                "coordinate_system": "normalized_image",
                "reference_frame": {"width_px": 64, "height_px": 48},
                "calibration": {
                    "status": "draft",
                    "source_video_name": "source.mp4",
                    "source_video_sha256": metadata.checksum_sha256,
                    "source_frame_index": 0,
                    "notes": ["manual calibration pending"],
                },
                "approaches": [],
                "lanes": [],
                "zones": [],
                "gates": [],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return path


@pytest.mark.parametrize("observation_count", [0, 2])
def test_reprocess_creates_immutable_derived_run_and_safe_diagnostics(
    tmp_path: Path,
    observation_count: int,
) -> None:
    source = _source_run(tmp_path, observation_count=observation_count)
    scene = _empty_scene(source, tmp_path / "scene.yaml")
    before = {
        path.name: calculate_file_sha256(path)
        for path in source.iterdir()
        if path.is_file()
    }
    service = SceneReprocessService(
        run_id_factory=lambda: "20260725T000100Z_derived0"
    )

    result = service.reprocess(source, scene, tmp_path / "derived")

    expected = {
        "calibration_manifest.json",
        "resolved_scene.yaml",
        "calibration_summary.json",
        "scene_assignments.parquet",
        "trajectory_points.parquet",
        "gate_states.parquet",
        "scene_preview.png",
        "source_run_reference.json",
    }
    assert {path.name for path in result.output_directory.iterdir()} == expected
    assert result.parent_run_id == source.name
    assert result.summary.active_observations_processed == observation_count
    assert result.summary.fully_unassigned_observations == observation_count
    assert result.summary.unassigned_rate == (1.0 if observation_count else 0.0)
    assert result.summary.gate_state_rows == 0
    assert "No gate states were generated." in result.summary.warnings
    if observation_count:
        assert "All observations are unassigned." in result.summary.warnings
    after = {
        path.name: calculate_file_sha256(path)
        for path in source.iterdir()
        if path.is_file()
    }
    assert after == before

    assignments = pq.read_table(
        result.output_directory / "scene_assignments.parquet"
    )
    trajectories = pq.read_table(
        result.output_directory / "trajectory_points.parquet"
    )
    gates = pq.read_table(result.output_directory / "gate_states.parquet")
    assert assignments.schema.equals(SCENE_ASSIGNMENT_SCHEMA, check_metadata=True)
    assert trajectories.schema.equals(TRAJECTORY_POINT_SCHEMA, check_metadata=True)
    assert gates.schema.equals(GATE_STATE_SCHEMA, check_metadata=True)
    assert assignments.num_rows == trajectories.num_rows == observation_count
    assert gates.num_rows == 0
    if observation_count:
        assert set(assignments.column("run_id").to_pylist()) == {
            result.derived_run_id
        }


def test_reprocess_refuses_collision_without_touching_parent(tmp_path: Path) -> None:
    source = _source_run(tmp_path)
    scene = _empty_scene(source, tmp_path / "scene.yaml")
    service = SceneReprocessService(run_id_factory=lambda: "fixed_derived")
    service.reprocess(source, scene, tmp_path / "derived")
    parent_manifest_hash = calculate_file_sha256(source / "manifest.json")

    with pytest.raises(ArtifactStorageError, match="already exists"):
        service.reprocess(source, scene, tmp_path / "derived")

    assert calculate_file_sha256(source / "manifest.json") == parent_manifest_hash


def test_reprocess_failure_cleans_only_owned_derived_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _source_run(tmp_path)
    scene = _empty_scene(source, tmp_path / "scene.yaml")
    output = tmp_path / "derived"

    def fail_preview(*_: object, **__: object) -> None:
        raise ReportingError("simulated preview failure")

    monkeypatch.setattr(reprocess_module, "create_scene_preview", fail_preview)
    service = SceneReprocessService(run_id_factory=lambda: "failed_derived")

    with pytest.raises(ReportingError, match="simulated preview failure"):
        service.reprocess(source, scene, output)

    assert output.is_dir()
    assert list(output.iterdir()) == []
    assert source.is_dir()


def test_reprocess_module_has_no_detector_or_tracker_dependency() -> None:
    source = Path(reprocess_module.__file__).read_text(encoding="utf-8")
    assert "traffic_junction.detection" not in source
    assert "traffic_junction.tracking" not in source
