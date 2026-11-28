"""Alpha integration hardening with a generated, network-free MP4 fixture."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import cv2
import numpy as np
import pyarrow.parquet as pq
import pytest

from traffic_junction.domain.enums import AnalysisStatus, TrackingState, VehicleClass
from traffic_junction.domain.exceptions import (
    ArtifactStorageError,
    DetectionError,
    ReportingError,
)
from traffic_junction.domain.models import (
    BoundingBox,
    Detection,
    FrameContext,
    TrackObservation,
)
from traffic_junction.orchestration.initialize_run import InitializeRunService
from traffic_junction.reporting.annotated_video import AnnotatedVideoWriter
from traffic_junction.storage.detection_artifact import DetectionArtifactWriter

_WIDTH = 160
_HEIGHT = 96
_FPS = 10.0
_FRAME_COUNT = 12


def _generate_geometric_mp4(path: Path, frame_count: int = _FRAME_COUNT) -> Path:
    """Create original geometric frames; no third-party footage is involved."""

    writer = cv2.VideoWriter(
        str(path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        _FPS,
        (_WIDTH, _HEIGHT),
    )
    if not writer.isOpened():
        raise RuntimeError("OpenCV mp4v support is required by the alpha fixture.")
    try:
        for frame_index in range(frame_count):
            frame = np.zeros((_HEIGHT, _WIDTH, 3), dtype=np.uint8)
            cv2.rectangle(
                frame,
                (10 + (3 * frame_index), 20),
                (32 + (3 * frame_index), 42),
                (0, 180, 0),
                -1,
            )
            if frame_index not in {5, 6}:
                cv2.rectangle(
                    frame,
                    (105 - (2 * frame_index), 55),
                    (135 - (2 * frame_index), 82),
                    (180, 80, 0),
                    -1,
                )
            writer.write(frame)
    finally:
        writer.release()
    return path


class GeometricDetector:
    """Emit canonical boxes matching the programmatically generated shapes."""

    def __init__(
        self,
        *,
        failure_frame: int | None = None,
        failure: BaseException | None = None,
    ) -> None:
        self.failure_frame = failure_frame
        self.failure = failure

    def detect(self, _: object, context: FrameContext) -> list[Detection]:
        if context.frame_index == self.failure_frame and self.failure is not None:
            raise self.failure
        boxes = [
            (VehicleClass.CAR, 2, 10 + (3 * context.frame_index), 20, 32, 42),
        ]
        if context.frame_index not in {5, 6}:
            boxes.append(
                (
                    VehicleClass.TRUCK,
                    7,
                    105 - (2 * context.frame_index),
                    55,
                    135,
                    82,
                )
            )
        detections: list[Detection] = []
        for detection_index, (vehicle_class, class_id, x1, y1, x2_base, y2) in enumerate(
            boxes
        ):
            x2 = (
                x2_base + (3 * context.frame_index)
                if vehicle_class is VehicleClass.CAR
                else x2_base - (2 * context.frame_index)
            )
            detections.append(
                Detection(
                    run_id=context.run_id,
                    frame_index=context.frame_index,
                    timestamp_s=context.timestamp_s,
                    detection_id=(
                        f"{context.run_id}:{context.frame_index}:{detection_index}"
                    ),
                    source_class_id=class_id,
                    source_class_name=vehicle_class.value,
                    vehicle_class=vehicle_class,
                    confidence=0.9,
                    bbox=BoundingBox(x1=x1, y1=y1, x2=x2, y2=y2),
                )
            )
        return detections


class StableGeometricTracker:
    """Assign one deterministic ID to each canonical fixture class."""

    def reset(self) -> None:
        return None

    def update(
        self,
        detections: Sequence[Detection],
        context: FrameContext,
    ) -> list[TrackObservation]:
        return [
            TrackObservation(
                run_id=context.run_id,
                frame_index=context.frame_index,
                timestamp_s=context.timestamp_s,
                track_id=f"{detection.vehicle_class.value}:fixture-1",
                vehicle_class=detection.vehicle_class,
                confidence=detection.confidence,
                bbox=detection.bbox,
                representative_x=(detection.bbox.x1 + detection.bbox.x2) / 2,
                representative_y=detection.bbox.y2,
                tracking_state=TrackingState.ACTIVE,
                source_detection_id=detection.detection_id,
            )
            for detection in detections
        ]


def _service(
    run_id: str,
    *,
    detector: GeometricDetector | None = None,
    **changes: object,
) -> InitializeRunService:
    dependencies: dict[str, object] = {
        "run_id_factory": lambda: run_id,
        "detector_factory": lambda _: detector or GeometricDetector(),
        "tracker_factory": lambda _configuration, _run_id: StableGeometricTracker(),
        "package_versions_provider": lambda: {
            "traffic-junction-analysis": "0.1.0a3",
            "opencv-python": cv2.__version__,
            "pyarrow": "25.0.0",
            "trackers": "2.5.0.post0",
        },
    }
    dependencies.update(changes)
    return InitializeRunService(**dependencies)  # type: ignore[arg-type]


def _analyze(
    service: InitializeRunService,
    source: Path,
    config_paths: tuple[Path, Path, Path],
    output: Path,
) -> object:
    return service.analyze(
        source,
        config_paths[0],
        config_paths[1],
        config_paths[2],
        output,
    )


def test_generated_mp4_exercises_complete_alpha_artifact_contract(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    source = _generate_geometric_mp4(tmp_path / "geometric-traffic.mp4")
    result = _analyze(
        _service("20260725T180000Z_fixture0"),
        source,
        config_paths,
        tmp_path / "artifacts",
    )

    detections = pq.read_table(result.detection_artifact_path)
    tracks = pq.read_table(result.track_artifact_path)
    lifecycle = pq.read_table(result.track_lifecycle_artifact_path)
    manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))

    assert result.analysis_run.status is AnalysisStatus.COMPLETED
    assert result.processed_frame_count == _FRAME_COUNT
    assert detections.num_rows == 22
    assert tracks.num_rows == 22
    assert lifecycle.num_rows == 6
    assert result.unique_track_count == 2
    assert result.lost_event_count == 1
    assert result.terminated_track_count == 2
    assert set(tracks.column("track_id").to_pylist()) == {
        "car:fixture-1",
        "truck:fixture-1",
    }
    assert lifecycle.column("reason").to_pylist() == [
        "created",
        "created",
        "missing_detection",
        "recovered",
        "end_of_video",
        "end_of_video",
    ]
    assert manifest["detection"]["detection_row_count"] == detections.num_rows
    assert manifest["tracking"]["observation_row_count"] == tracks.num_rows
    assert manifest["tracking"]["lifecycle_event_row_count"] == lifecycle.num_rows
    assert manifest["pipeline_stage_reached"] == "traffic_aggregation"
    assert manifest["event_processing"]["crossing_event_row_count"] >= 0
    assert manifest["scene_processing"]["assignment_row_count"] == tracks.num_rows
    assert manifest["scene_processing"]["trajectory_row_count"] == tracks.num_rows
    assert all(
        Path(name).name == name for name in manifest["generated_artifacts"]
    )

    run_directory = result.artifact_directory
    expected_names = {
        "manifest.json",
        "resolved_config.yaml",
        "video_metadata.json",
        "detections.parquet",
        "track_observations.parquet",
        "track_lifecycle.parquet",
        "scene_assignments.parquet",
        "trajectory_points.parquet",
            "gate_states.parquet",
            "crossing_events.parquet",
            "zone_events.parquet",
            "movement_events.parquet",
            "event_diagnostics.parquet",
            "resolved_aggregation.yaml",
            "interval_counts.parquet",
            "movement_demand.parquet",
            "headway_observations.parquet",
            "travel_time_observations.parquet",
            "pcu_demand.parquet",
            "aggregate_statistics.parquet",
            "aggregation_diagnostics.parquet",
            "demand_summary.csv",
            "annotated_video.mp4",
    }
    assert {path.name for path in run_directory.iterdir()} == expected_names
    manifest_mtime = result.manifest_path.stat().st_mtime_ns
    assert all(
        path == result.manifest_path or path.stat().st_mtime_ns <= manifest_mtime
        for path in run_directory.iterdir()
    )

    annotated_capture = cv2.VideoCapture(str(result.annotated_video_path))
    source_capture = cv2.VideoCapture(str(source))
    try:
        assert annotated_capture.isOpened()
        assert source_capture.isOpened()
        annotated_ok, annotated_frame = annotated_capture.read()
        source_ok, source_frame = source_capture.read()
        assert annotated_ok and annotated_frame is not None
        assert source_ok and source_frame is not None
        assert not np.array_equal(annotated_frame, source_frame)
        decoded_frames = 1
        while True:
            success, frame = annotated_capture.read()
            if not success:
                break
            assert frame is not None
            decoded_frames += 1
    finally:
        annotated_capture.release()
        source_capture.release()
    assert decoded_frames == _FRAME_COUNT


@pytest.mark.parametrize(
    ("failure", "expected_exception"),
    [
        (DetectionError("inference failed after one frame"), DetectionError),
        (KeyboardInterrupt(), KeyboardInterrupt),
    ],
)
def test_partial_processing_failure_leaves_failed_manifest_without_data_artifacts(
    failure: BaseException,
    expected_exception: type[BaseException],
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    source = _generate_geometric_mp4(tmp_path / "geometric-traffic.mp4", 3)
    run_id = "20260725T180000Z_partial0"
    service = _service(
        run_id,
        detector=GeometricDetector(failure_frame=1, failure=failure),
    )

    with pytest.raises(expected_exception):
        _analyze(service, source, config_paths, tmp_path / "artifacts")

    run_directory = tmp_path / "artifacts" / run_id
    manifest = json.loads(
        (run_directory / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["analysis_run"]["status"] == "failed"
    assert manifest["pipeline_stage_reached"] == "video_ingestion"
    assert manifest["detection"] is None
    assert manifest["tracking"] is None
    assert {path.name for path in run_directory.iterdir()} == {
        "manifest.json",
        "resolved_aggregation.yaml",
        "resolved_config.yaml",
        "video_metadata.json",
    }


def test_detection_finalization_failure_aborts_all_higher_stage_candidates(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    source = _generate_geometric_mp4(tmp_path / "geometric-traffic.mp4", 3)
    run_id = "20260725T180000Z_closebad"

    class FailingDetectionFinalizeWriter(DetectionArtifactWriter):
        def close(self) -> Path:
            self.abort()
            raise ArtifactStorageError("simulated Parquet finalization failure")

    service = _service(
        run_id,
        detection_writer_factory=FailingDetectionFinalizeWriter,
    )

    with pytest.raises(ArtifactStorageError, match="finalization failure"):
        _analyze(service, source, config_paths, tmp_path / "artifacts")

    run_directory = tmp_path / "artifacts" / run_id
    manifest = json.loads(
        (run_directory / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["pipeline_stage_reached"] == "video_ingestion"
    assert manifest["detection"] is None
    assert manifest["tracking"] is None
    assert not list(run_directory.glob("*.parquet"))
    assert not (run_directory / "annotated_video.mp4").exists()
    assert not list(run_directory.glob(".*.tmp*"))


def test_annotation_validation_failure_retains_verified_tracking_with_failed_status(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    source = _generate_geometric_mp4(tmp_path / "geometric-traffic.mp4", 3)
    run_id = "20260725T180000Z_videobad"

    def reject_video(_: Path) -> None:
        raise ReportingError("simulated annotated-video validation failure")

    service = _service(
        run_id,
        annotated_writer_factory=(
            lambda directory, width, height, fps: AnnotatedVideoWriter(
                directory,
                width_px=width,
                height_px=height,
                fps=fps,
                video_validator=reject_video,
            )
        ),
    )

    with pytest.raises(ReportingError, match="validation failure"):
        _analyze(service, source, config_paths, tmp_path / "artifacts")

    run_directory = tmp_path / "artifacts" / run_id
    manifest = json.loads(
        (run_directory / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["analysis_run"]["status"] == "failed"
    assert manifest["pipeline_stage_reached"] == "traffic_event_extraction"
    assert manifest["event_processing"] is not None
    assert manifest["detection"]["detection_row_count"] == 6
    assert manifest["tracking"]["observation_row_count"] == 6
    assert (run_directory / "detections.parquet").is_file()
    assert (run_directory / "track_observations.parquet").is_file()
    assert (run_directory / "track_lifecycle.parquet").is_file()
    assert (run_directory / "scene_assignments.parquet").is_file()
    assert (run_directory / "trajectory_points.parquet").is_file()
    assert (run_directory / "gate_states.parquet").is_file()
    assert not (run_directory / "annotated_video.mp4").exists()
