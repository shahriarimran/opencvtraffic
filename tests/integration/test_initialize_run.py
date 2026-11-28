"""Integration tests for the Stage 0–1 initialization workflow."""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pytest
import yaml

import traffic_junction.orchestration.initialize_run as initialize_module
from traffic_junction.domain.enums import AnalysisStatus, TrackingState, VehicleClass
from traffic_junction.domain.exceptions import (
    ArtifactStorageError,
    DetectionError,
    TrackingError,
)
from traffic_junction.domain.models import (
    BoundingBox,
    Detection,
    FrameContext,
    TrackObservation,
    VideoMetadata,
)
from traffic_junction.engineering.models import DesignDemand, JunctionDemand
from traffic_junction.orchestration.initialize_run import InitializeRunService
from traffic_junction.orchestration.reprocess_aggregation import (
    AggregateReprocessService,
)
from traffic_junction.orchestration.reprocess_events import EventReprocessService
from traffic_junction.storage.artifact_store import LocalArtifactStore


def test_initializes_run_and_writes_complete_artifacts(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    video_path = tmp_path / "junction.mp4"
    video_path.write_bytes(b"mocked-video-boundary")
    checksum = "b" * 64

    def fake_probe(path: str | Path, checksum_sha256: str | None = None) -> VideoMetadata:
        assert Path(path) == video_path
        assert checksum_sha256 is None
        return VideoMetadata(
            video_id=checksum[:16],
            source_path=str(path),
            checksum_sha256=checksum,
            width_px=1920,
            height_px=1080,
            fps=25.0,
            frame_count=45000,
            duration_s=1800.0,
            file_size_bytes=video_path.stat().st_size,
        )

    service = InitializeRunService(
        video_probe=fake_probe,
        run_id_factory=lambda: "20260725T153012Z_a1b2c3d4",
    )
    result = service.initialize(
        video_path=video_path,
        scene_config_path=config_paths[0],
        cv_config_path=config_paths[1],
        engineering_config_path=config_paths[2],
        output_directory=tmp_path / "artifacts",
    )

    run_directory = tmp_path / "artifacts" / result.run_id
    assert run_directory == result.artifact_directory
    assert {path.name for path in run_directory.iterdir()} == {
        "manifest.json",
        "resolved_config.yaml",
        "video_metadata.json",
    }

    manifest = json.loads((run_directory / "manifest.json").read_text(encoding="utf-8"))
    metadata = json.loads(
        (run_directory / "video_metadata.json").read_text(encoding="utf-8")
    )
    resolved = yaml.safe_load(
        (run_directory / "resolved_config.yaml").read_text(encoding="utf-8")
    )

    assert manifest["analysis_run"]["run_id"] == result.run_id
    assert manifest["analysis_run"]["status"] == "initialized"
    assert manifest["analysis_run"]["video_id"] == checksum[:16]
    assert manifest["pipeline_stage_reached"] == "video_ingestion"
    assert manifest["generated_artifacts"] == [
        "manifest.json",
        "resolved_config.yaml",
        "video_metadata.json",
    ]
    assert metadata["checksum_sha256"] == checksum
    assert metadata["duration_s"] == 1800.0
    assert resolved["scene"]["scene_id"] == "example_scene"
    assert resolved["computer_vision"]["cv_config_id"] == "example_cv"
    assert resolved["engineering"]["engineering_config_id"] == "example_engineering"


def test_partial_run_directory_is_cleaned_when_artifact_write_fails(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    video_path = tmp_path / "junction.mp4"
    video_path.write_bytes(b"mocked-video-boundary")
    checksum = "c" * 64

    class FailingStore(LocalArtifactStore):
        def write_json(
            self,
            run_directory: str | Path,
            filename: str,
            value: object,
        ) -> Path:
            raise ArtifactStorageError("simulated write failure")

    service = InitializeRunService(
        video_probe=lambda path, checksum_sha256=None: VideoMetadata(
            video_id=checksum[:16],
            source_path=str(path),
            checksum_sha256=checksum,
            width_px=640,
            height_px=480,
            fps=25,
            frame_count=25,
            duration_s=1,
            file_size_bytes=video_path.stat().st_size,
        ),
        run_id_factory=lambda: "20260725T153012Z_deadbeef",
        artifact_store=FailingStore(tmp_path / "artifacts"),
    )

    with pytest.raises(ArtifactStorageError, match="simulated write failure"):
        service.initialize(
            video_path,
            config_paths[0],
            config_paths[1],
            config_paths[2],
            tmp_path / "artifacts",
        )

    assert not (tmp_path / "artifacts" / "20260725T153012Z_deadbeef").exists()


def _stage_two_video_metadata(video_path: Path) -> VideoMetadata:
    return VideoMetadata(
        video_id="d" * 16,
        source_path=str(video_path),
        checksum_sha256="d" * 64,
        width_px=32,
        height_px=24,
        fps=25,
        frame_count=10,
        duration_s=0.4,
        file_size_bytes=video_path.stat().st_size,
    )


class FakeFrameStream:
    """Two-frame stream used to exercise the complete orchestration boundary."""

    def __init__(self, run_id: str):
        self.run_id = run_id

    def __enter__(self) -> FakeFrameStream:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def __iter__(self) -> Iterator[tuple[object, FrameContext]]:
        for frame_index in range(2):
            yield np.zeros((24, 32, 3), dtype=np.uint8), FrameContext(
                run_id=self.run_id,
                frame_index=frame_index,
                timestamp_s=frame_index / 25,
                width_px=32,
                height_px=24,
            )


class FakeDetector:
    def detect(
        self,
        _: object,
        context: FrameContext,
    ) -> list[Detection]:
        if context.frame_index == 1:
            return []
        return [
            Detection(
                run_id=context.run_id,
                frame_index=context.frame_index,
                timestamp_s=context.timestamp_s,
                detection_id=f"{context.run_id}:{context.frame_index}:0",
                source_class_id=2,
                source_class_name="car",
                vehicle_class=VehicleClass.CAR,
                confidence=0.9,
                bbox=BoundingBox(x1=1, y1=2, x2=10, y2=12),
            )
        ]


class FakeTracker:
    """Stable-ID tracker fake consuming only canonical detections."""

    def __init__(self) -> None:
        self.reset_count = 0

    def reset(self) -> None:
        self.reset_count += 1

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
                track_id=f"{detection.vehicle_class.value}:1",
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


class FakeAnnotatedWriter:
    """Context-managed stand-in that records frames and publishes an MP4."""

    def __init__(self, run_directory: Path):
        self.target_path = run_directory / "annotated_video.mp4"
        self.frame_indices: list[int] = []

    def __enter__(self) -> FakeAnnotatedWriter:
        return self

    def __exit__(self, exc_type: object, *_: object) -> None:
        if exc_type is None:
            self.target_path.write_bytes(b"annotated")

    def write(
        self,
        _: object,
        __: Sequence[Detection],
        *,
        frame_index: int,
        track_observations: Sequence[TrackObservation] | None = None,
    ) -> None:
        self.frame_indices.append(frame_index)
        if track_observations:
            assert {item.track_id for item in track_observations} == {"car:1"}


@pytest.mark.parametrize("annotated", [False, True])
def test_stage_two_pipeline_writes_detections_and_truthful_manifest(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
    annotated: bool,
) -> None:
    video_path = tmp_path / "junction.mp4"
    video_path.write_bytes(b"mock-video")
    forwarded_max_frames: list[int | None] = []
    created_annotation_writers: list[FakeAnnotatedWriter] = []
    fake_tracker = FakeTracker()

    def frame_stream_factory(
        _: Path,
        run_id: str,
        max_frames: int | None,
    ) -> FakeFrameStream:
        forwarded_max_frames.append(max_frames)
        return FakeFrameStream(run_id)

    def annotated_writer_factory(
        run_directory: Path,
        _: int,
        __: int,
        ___: float,
    ) -> FakeAnnotatedWriter:
        writer = FakeAnnotatedWriter(run_directory)
        created_annotation_writers.append(writer)
        return writer

    service = InitializeRunService(
        video_probe=lambda path: _stage_two_video_metadata(Path(path)),
        run_id_factory=lambda: "20260725T153012Z_stage200",
        frame_stream_factory=frame_stream_factory,
        detector_factory=lambda _: FakeDetector(),
        tracker_factory=lambda _configuration, _run_id: fake_tracker,
        annotated_writer_factory=annotated_writer_factory,
        package_versions_provider=lambda: {
            "traffic-junction-analysis": "0.1.0a1",
            "pyarrow": "25.0.0",
            "trackers": "2.5.0.post0",
        },
    )

    result = service.analyze(
        video_path,
        config_paths[0],
        config_paths[1],
        config_paths[2],
        tmp_path / "artifacts",
        max_frames=2,
        generate_annotated_video=annotated,
    )

    assert forwarded_max_frames == [2]
    assert result.analysis_run.status is AnalysisStatus.COMPLETED
    assert result.processed_frame_count == 2
    assert result.detection_row_count == 1
    assert result.track_observation_row_count == 1
    assert result.unique_track_count == 1
    assert result.lost_event_count == 1
    assert result.terminated_track_count == 1
    assert fake_tracker.reset_count == 1
    assert result.class_counts[VehicleClass.CAR] == 1
    table = pq.read_table(result.detection_artifact_path)
    assert table.num_rows == 1
    assert table.column("run_id").to_pylist() == [result.run_id]
    manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
    assert manifest["analysis_run"]["status"] == "completed"
    assert manifest["pipeline_stage_reached"] == "traffic_aggregation"
    assert manifest["detection"]["processed_frame_count"] == 2
    assert manifest["detection"]["detection_row_count"] == 1
    assert manifest["detection"]["class_counts"]["car"] == 1
    assert manifest["detection"]["annotated_video_generated"] is annotated
    assert manifest["tracking"]["observation_row_count"] == 1
    assert manifest["tracking"]["unique_track_count"] == 1
    assert manifest["tracking"]["lost_event_count"] == 1
    assert manifest["tracking"]["terminated_track_count"] == 1
    assert manifest["tracking"]["tracker_version"] == "2.5.0.post0"
    assert manifest["scene_processing"]["assignment_row_count"] == 1
    assert manifest["scene_processing"]["trajectory_row_count"] == 1
    assert result.scene_assignment_artifact_path.exists()
    assert result.trajectory_point_artifact_path.exists()
    assert result.gate_state_artifact_path.exists()
    assert result.crossing_event_artifact_path.exists()
    assert result.zone_event_artifact_path.exists()
    assert result.movement_event_artifact_path.exists()
    assert result.event_diagnostic_artifact_path.exists()
    assert result.interval_count_artifact_path.exists()
    assert result.movement_demand_artifact_path.exists()
    assert result.headway_artifact_path.exists()
    assert result.travel_time_artifact_path.exists()
    assert result.pcu_demand_artifact_path.exists()
    assert result.aggregate_statistics_artifact_path.exists()
    assert result.aggregation_diagnostics_artifact_path.exists()
    assert result.demand_summary_path.exists()
    assert manifest["aggregation"]["aggregation_schema_version"] == "1.0.0"
    assert result.track_artifact_path.exists()
    assert result.track_lifecycle_artifact_path.exists()
    assert ("annotated_video.mp4" in manifest["generated_artifacts"]) is annotated
    assert (result.annotated_video_path is not None) is annotated
    if annotated:
        assert created_annotation_writers[0].frame_indices == [0, 1]
    else:
        replay = EventReprocessService(
            run_id_factory=lambda: "20260725T153012Z_events00"
        ).reprocess(
            result.artifact_directory,
            config_paths[0],
            tmp_path / "event-artifacts",
        )
        assert replay.summary.crossing_event_row_count == 0
        assert replay.summary_path.exists()
        assert replay.manifest_path.name == "event_manifest.json"
        replay_manifest = json.loads(
            replay.manifest_path.read_text(encoding="utf-8")
        )
        assert replay_manifest["perception_artifacts_reused"] is True
        assert replay_manifest["scene_artifacts_reused"] is True
        aggregate_replay = AggregateReprocessService(
            run_id_factory=lambda: "20260725T153012Z_aggregate"
        ).reprocess(
            result.artifact_directory,
            Path("configs/aggregation/default.yaml"),
            tmp_path / "aggregate-artifacts",
        )
        assert aggregate_replay.summary.source_run_id == result.run_id
        aggregation_manifest = json.loads(
            aggregate_replay.manifest_path.read_text(encoding="utf-8")
        )
        assert aggregation_manifest["event_artifacts_reused"] is True
        assert aggregation_manifest["artifact_checksums"]
        for filename in (
            "interval_counts.parquet",
            "movement_demand.parquet",
            "headway_observations.parquet",
            "travel_time_observations.parquet",
            "pcu_demand.parquet",
            "aggregate_statistics.parquet",
            "aggregation_diagnostics.parquet",
        ):
            ignored = (
                ["run_id", "diagnostic_id", "details_json"]
                if filename == "aggregation_diagnostics.parquet"
                else ["run_id"]
            )
            online = pq.read_table(result.artifact_directory / filename).drop(ignored)
            replayed = pq.read_table(
                aggregate_replay.output_directory / filename
            ).drop(ignored)
            assert online.equals(replayed)


def test_full_analysis_optional_stage_seven_finalizes_before_manifest(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video_path = tmp_path / "junction.mp4"
    video_path.write_bytes(b"mock-video")

    def selected_demand(*_: object) -> JunctionDemand:
        movement = DesignDemand(
            source_run_id="20260725T153012Z_stage700",
            interval_duration_s=900,
            interval_index=0,
            interval_start_s=0,
            interval_end_s=900,
            selection_method="peak_complete_interval",
            movement_definition_id="through-1",
            movement_type="through",
            vehicle_count=100,
            demand_veh_h=400,
            pcu_demand=100,
            demand_rate_pcu_h=400,
            source_artifact="synthetic_test_boundary",
        )
        return JunctionDemand(
            source_run_id="20260725T153012Z_stage700",
            interval_duration_s=900,
            interval_index=0,
            interval_start_s=0,
            interval_end_s=900,
            selection_method="peak_complete_interval",
            selection_rationale="Synthetic full-pipeline boundary fixture.",
            movements=[movement],
            total_demand_veh_h=400,
            total_demand_pcu_h=400,
        )

    monkeypatch.setattr(
        initialize_module, "select_design_demand", selected_demand
    )
    service = InitializeRunService(
        video_probe=lambda path: _stage_two_video_metadata(Path(path)),
        run_id_factory=lambda: "20260725T153012Z_stage700",
        frame_stream_factory=lambda _path, run_id, _max: FakeFrameStream(
            run_id
        ),
        detector_factory=lambda _: FakeDetector(),
        tracker_factory=lambda _configuration, _run_id: FakeTracker(),
        package_versions_provider=lambda: {
            "traffic-junction-analysis": "0.1.0a8",
            "pyarrow": "25.0.0",
            "trackers": "2.5.0.post0",
        },
    )
    result = service.analyze(
        video_path,
        config_paths[0],
        config_paths[1],
        config_paths[2],
        tmp_path / "artifacts",
        max_frames=2,
        generate_annotated_video=False,
        stage7_engineering_config_path=(
            Path("configs/engineering/synthetic_stage6_smoke.yaml")
        ),
    )
    manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
    assert result.pipeline_stage_reached == "junction_engineering_assessment"
    assert result.engineering_summary is not None
    assert manifest["engineering"]["selected_demand_pcu_h"] == 400
    assert manifest["generated_artifacts"][-1] == "engineering_summary.json"
    for filename in (
        "resolved_engineering.yaml",
        "design_demand.parquet",
        "timing_plan.json",
        "timing_diagram.csv",
        "timing_diagram.png",
        "engineering_summary.json",
    ):
        assert (result.artifact_directory / filename).is_file()


def test_full_analysis_preserves_stage_six_for_invalid_stage_seven_config(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    video_path = tmp_path / "junction.mp4"
    video_path.write_bytes(b"mock-video")
    invalid_stage7 = tmp_path / "invalid_stage7.yaml"
    invalid_stage7.write_text("junction: {}\nunknown_key: true\n", encoding="utf-8")
    service = InitializeRunService(
        video_probe=lambda path: _stage_two_video_metadata(Path(path)),
        run_id_factory=lambda: "20260725T153012Z_stage6fallback",
        frame_stream_factory=lambda _path, run_id, _max: FakeFrameStream(
            run_id
        ),
        detector_factory=lambda _: FakeDetector(),
        tracker_factory=lambda _configuration, _run_id: FakeTracker(),
        package_versions_provider=lambda: {
            "traffic-junction-analysis": "0.1.0a8",
            "pyarrow": "25.0.0",
            "trackers": "2.5.0.post0",
        },
    )
    result = service.analyze(
        video_path,
        config_paths[0],
        config_paths[1],
        config_paths[2],
        tmp_path / "artifacts",
        max_frames=2,
        generate_annotated_video=False,
        stage7_engineering_config_path=invalid_stage7,
    )
    manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
    assert result.pipeline_stage_reached == "traffic_aggregation"
    assert result.engineering_summary is None
    assert manifest["engineering"] is None
    assert any(
        "valid Stage 6 artifacts were preserved" in warning
        for warning in manifest["warnings"]
    )
    assert not (result.artifact_directory / "design_demand.parquet").exists()


def test_stage_two_model_load_failure_keeps_base_artifacts_and_failed_manifest(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    video_path = tmp_path / "junction.mp4"
    video_path.write_bytes(b"mock-video")
    run_id = "20260725T153012Z_failed00"

    def fail_detector(_: object) -> FakeDetector:
        raise DetectionError("Could not load YOLO model 'missing.pt'.")

    service = InitializeRunService(
        video_probe=lambda path: _stage_two_video_metadata(Path(path)),
        run_id_factory=lambda: run_id,
        detector_factory=fail_detector,
        package_versions_provider=lambda: {
            "traffic-junction-analysis": "0.1.0a1"
        },
    )

    with pytest.raises(DetectionError, match="missing.pt"):
        service.analyze(
            video_path,
            config_paths[0],
            config_paths[1],
            config_paths[2],
            tmp_path / "artifacts",
        )

    run_directory = tmp_path / "artifacts" / run_id
    assert {path.name for path in run_directory.iterdir()} == {
        "manifest.json",
        "resolved_aggregation.yaml",
        "resolved_config.yaml",
        "video_metadata.json",
    }
    manifest = json.loads(
        (run_directory / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["analysis_run"]["status"] == "failed"
    assert manifest["pipeline_stage_reached"] == "video_ingestion"
    assert manifest["detection"] is None
    assert manifest["tracking"] is None
    assert "DetectionError" in manifest["warnings"][0]


def test_tracking_pipeline_preserves_two_ids_through_short_occlusion(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    video_path = tmp_path / "junction.mp4"
    video_path.write_bytes(b"mock-video")
    annotation_ids: list[set[str]] = []

    class FourFrameStream(FakeFrameStream):
        def __iter__(self) -> Iterator[tuple[object, FrameContext]]:
            for frame_index in range(4):
                yield np.zeros((24, 32, 3), dtype=np.uint8), FrameContext(
                    run_id=self.run_id,
                    frame_index=frame_index,
                    timestamp_s=frame_index / 25,
                    width_px=32,
                    height_px=24,
                )

    class TwoVehicleDetector:
        def detect(
            self,
            _: object,
            context: FrameContext,
        ) -> list[Detection]:
            positions = [2 + context.frame_index]
            if context.frame_index != 2:
                positions.append(18 + context.frame_index)
            return [
                Detection(
                    run_id=context.run_id,
                    frame_index=context.frame_index,
                    timestamp_s=context.timestamp_s,
                    detection_id=f"{context.run_id}:{context.frame_index}:{index}",
                    source_class_id=2,
                    source_class_name="car",
                    vehicle_class=VehicleClass.CAR,
                    confidence=0.9,
                    bbox=BoundingBox(x1=x1, y1=2, x2=x1 + 8, y2=15),
                )
                for index, x1 in enumerate(positions)
            ]

    class TwoVehicleTracker:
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
                    track_id="car:1" if detection.bbox.x1 < 15 else "car:2",
                    vehicle_class=VehicleClass.CAR,
                    confidence=detection.confidence,
                    bbox=detection.bbox,
                    representative_x=(detection.bbox.x1 + detection.bbox.x2) / 2,
                    representative_y=detection.bbox.y2,
                    tracking_state=TrackingState.ACTIVE,
                    source_detection_id=detection.detection_id,
                )
                for detection in detections
            ]

    class CapturingAnnotation(FakeAnnotatedWriter):
        def write(
            self,
            _: object,
            __: Sequence[Detection],
            *,
            frame_index: int,
            track_observations: Sequence[TrackObservation] | None = None,
        ) -> None:
            self.frame_indices.append(frame_index)
            annotation_ids.append(
                {
                    observation.track_id
                    for observation in (track_observations or [])
                }
            )

    service = InitializeRunService(
        video_probe=lambda path: _stage_two_video_metadata(Path(path)),
        run_id_factory=lambda: "20260725T153012Z_two00000",
        frame_stream_factory=lambda _path, run_id, _max: FourFrameStream(run_id),
        detector_factory=lambda _: TwoVehicleDetector(),
        tracker_factory=lambda _configuration, _run_id: TwoVehicleTracker(),
        annotated_writer_factory=lambda directory, _width, _height, _fps: (
            CapturingAnnotation(directory)
        ),
        package_versions_provider=lambda: {
            "traffic-junction-analysis": "0.1.0a3",
            "pyarrow": "25.0.0",
            "trackers": "2.5.0.post0",
        },
    )

    result = service.analyze(
        video_path,
        config_paths[0],
        config_paths[1],
        config_paths[2],
        tmp_path / "artifacts",
    )

    tracks = pq.read_table(result.track_artifact_path)
    lifecycle = pq.read_table(result.track_lifecycle_artifact_path)
    assert result.unique_track_count == 2
    assert result.track_observation_row_count == 7
    assert result.lost_event_count == 1
    assert result.terminated_track_count == 2
    assert set(tracks.column("track_id").to_pylist()) == {"car:1", "car:2"}
    assert lifecycle.column("reason").to_pylist() == [
        "created",
        "created",
        "missing_detection",
        "recovered",
        "end_of_video",
        "end_of_video",
    ]
    assert annotation_ids == [
        {"car:1", "car:2"},
        {"car:1", "car:2"},
        {"car:1"},
        {"car:1", "car:2"},
    ]


def test_tracker_failure_aborts_partial_tracking_artifacts(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
) -> None:
    video_path = tmp_path / "junction.mp4"
    video_path.write_bytes(b"mock-video")
    run_id = "20260725T153012Z_trackfail"

    class FailingTracker:
        def reset(self) -> None:
            return None

        def update(
            self,
            _: Sequence[Detection],
            context: FrameContext,
        ) -> list[TrackObservation]:
            raise TrackingError(f"association failed at frame {context.frame_index}")

    service = InitializeRunService(
        video_probe=lambda path: _stage_two_video_metadata(Path(path)),
        run_id_factory=lambda: run_id,
        frame_stream_factory=lambda _path, current_run_id, _max: FakeFrameStream(
            current_run_id
        ),
        detector_factory=lambda _: FakeDetector(),
        tracker_factory=lambda _configuration, _run_id: FailingTracker(),
        package_versions_provider=lambda: {
            "traffic-junction-analysis": "0.1.0a3",
            "trackers": "2.5.0.post0",
        },
    )

    with pytest.raises(TrackingError, match="association failed"):
        service.analyze(
            video_path,
            config_paths[0],
            config_paths[1],
            config_paths[2],
            tmp_path / "artifacts",
            generate_annotated_video=False,
        )

    run_directory = tmp_path / "artifacts" / run_id
    assert not (run_directory / "detections.parquet").exists()
    assert not (run_directory / "track_observations.parquet").exists()
    assert not (run_directory / "track_lifecycle.parquet").exists()
    assert not list(run_directory.glob(".*.tmp"))
    manifest = json.loads(
        (run_directory / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["analysis_run"]["status"] == "failed"
    assert manifest["pipeline_stage_reached"] == "video_ingestion"
    assert manifest["detection"] is None
    assert manifest["tracking"] is None
    assert "TrackingError" in manifest["warnings"][0]
