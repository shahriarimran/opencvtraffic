"""Integration tests for CLI presentation and exit behavior."""

from __future__ import annotations

import importlib
from pathlib import Path
from types import SimpleNamespace

import pytest
import uvicorn

from traffic_junction.cli.main import main
from traffic_junction.domain.enums import VehicleClass
from traffic_junction.domain.exceptions import DetectionError

cli_module = importlib.import_module("traffic_junction.cli.main")


def test_api_and_gui_cli_use_local_defaults_and_built_frontend(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    calls: list[dict[str, object]] = []

    def fake_run(app: str, **kwargs: object) -> None:
        calls.append({"app": app, **kwargs})

    monkeypatch.setattr(uvicorn, "run", fake_run)
    monkeypatch.chdir(tmp_path)
    frontend = tmp_path / "apps" / "web" / "dist"
    frontend.mkdir(parents=True)
    (frontend / "index.html").write_text("<h1>GUI</h1>", encoding="utf-8")

    assert main(["api"]) == 0
    assert main(["gui", "--no-browser", "--port", "8123"]) == 0

    assert calls == [
        {
            "app": "traffic_junction.api.app:app",
            "host": "127.0.0.1",
            "port": 8000,
            "reload": False,
        },
        {
            "app": "traffic_junction.api.app:app",
            "host": "127.0.0.1",
            "port": 8123,
            "reload": False,
        },
    ]
    assert "Traffic Junction GUI: http://127.0.0.1:8123" in capsys.readouterr().out


def test_cli_reports_detection_summary_and_forwards_stage_two_options(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    captured_arguments: dict[str, object] = {}

    class FakeService:
        def analyze(self, **kwargs: object) -> SimpleNamespace:
            captured_arguments.update(kwargs)
            return SimpleNamespace(
                run_id="run-cli-test",
                processed_frame_count=2,
                detection_row_count=3,
                unique_track_count=2,
                track_observation_row_count=4,
                terminated_track_count=2,
                class_counts={
                    VehicleClass.CAR: 1,
                    VehicleClass.MOTORCYCLE: 0,
                    VehicleClass.BUS: 1,
                    VehicleClass.TRUCK: 1,
                    VehicleClass.OTHER_VEHICLE: 0,
                },
                detection_artifact_path=tmp_path / "detections.parquet",
                track_artifact_path=tmp_path / "track_observations.parquet",
                annotated_video_path=None,
                pipeline_stage_reached="multi_object_tracking",
            )

    monkeypatch.setattr(cli_module, "InitializeRunService", FakeService)
    video_path = tmp_path / "junction.mp4"
    video_path.write_bytes(b"mocked-mp4-content")

    exit_code = main(
        [
            "analyze",
            "--video",
            str(video_path),
            "--scene",
            str(config_paths[0]),
            "--cv-config",
            str(config_paths[1]),
            "--engineering-config",
            str(config_paths[2]),
            "--output",
            str(tmp_path / "artifacts"),
            "--max-frames",
            "2",
            "--no-annotated-video",
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 0
    assert captured.err == ""
    assert "Run completed successfully" in captured.out
    assert "Frames processed: 2" in captured.out
    assert "Detections: 3" in captured.out
    assert "Unique tracks: 2" in captured.out
    assert "Active observations: 4" in captured.out
    assert "Tracks terminated: 2" in captured.out
    assert "Cars: 1" in captured.out
    assert "Annotated video: [disabled]" in captured.out
    assert "Stage reached: multi_object_tracking" in captured.out
    assert "Next stage: scene_and_trajectory_processing [not implemented]" in captured.out
    assert captured_arguments["max_frames"] == 2
    assert captured_arguments["generate_annotated_video"] is False


def test_cli_missing_model_has_actionable_error_without_traceback(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    class FailingService:
        def analyze(self, **_: object) -> None:
            raise DetectionError(
                "Could not load YOLO model 'missing.pt': model file was not found."
            )

    monkeypatch.setattr(cli_module, "InitializeRunService", FailingService)

    exit_code = main(
        [
            "analyze",
            "--video",
            str(tmp_path / "junction.mp4"),
            "--scene",
            str(config_paths[0]),
            "--cv-config",
            str(config_paths[1]),
            "--engineering-config",
            str(config_paths[2]),
            "--output",
            str(tmp_path / "artifacts"),
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 1
    assert captured.out == ""
    assert captured.err.startswith("Error: Could not load YOLO model 'missing.pt'")
    assert "Traceback" not in captured.err


def test_cli_rejects_non_positive_max_frames(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(
            [
                "analyze",
                "--video",
                "junction.mp4",
                "--scene",
                "scene.yaml",
                "--cv-config",
                "cv.yaml",
                "--engineering-config",
                "engineering.yaml",
                "--max-frames",
                "0",
            ]
        )

    assert exc_info.value.code == 2
    assert "must be a positive integer" in capsys.readouterr().err


def test_cli_handles_keyboard_interrupt_without_traceback(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    class InterruptedService:
        def analyze(self, **_: object) -> None:
            raise KeyboardInterrupt

    monkeypatch.setattr(cli_module, "InitializeRunService", InterruptedService)

    exit_code = main(
        [
            "analyze",
            "--video",
            str(tmp_path / "junction.mp4"),
            "--scene",
            str(config_paths[0]),
            "--cv-config",
            str(config_paths[1]),
            "--engineering-config",
            str(config_paths[2]),
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 130
    assert captured.out == ""
    assert captured.err == "Error: analysis interrupted by user.\n"
    assert "Traceback" not in captured.err


def test_aggregate_reprocess_reports_stage_six_summary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    captured_arguments: list[object] = []
    summary = SimpleNamespace(
        accepted_crossing_event_input_rows=7,
        accepted_complete_movement_event_input_rows=3,
        excluded_incomplete_movement_rows=2,
        total_pcu_demand=8.5,
        phf=None,
        phf_unavailable_reason="insufficient_phf_coverage",
        warnings=["synthetic source"],
    )

    class FakeAggregateService:
        def reprocess(self, *args: object) -> SimpleNamespace:
            captured_arguments.extend(args)
            return SimpleNamespace(
                parent_run_id="parent-events",
                derived_run_id="derived-aggregation",
                output_directory=tmp_path / "aggregation",
                summary_path=tmp_path / "aggregation" / "aggregation_summary.json",
                manifest_path=tmp_path
                / "aggregation"
                / "aggregation_manifest.json",
                summary=summary,
            )

    monkeypatch.setattr(
        cli_module, "AggregateReprocessService", FakeAggregateService
    )
    exit_code = main(
        [
            "aggregate-reprocess",
            "--run-dir",
            str(tmp_path / "events"),
            "--aggregation-config",
            str(tmp_path / "aggregation.yaml"),
            "--output",
            str(tmp_path / "aggregation"),
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 0
    assert captured.err == ""
    assert "Event artifacts reused: yes" in captured.out
    assert "Parent run ID: parent-events" in captured.out
    assert "Derived aggregation run ID: derived-aggregation" in captured.out
    assert "Crossing events aggregated: 7" in captured.out
    assert "PHF: unavailable (insufficient_phf_coverage)" in captured.out
    assert "junction_engineering_assessment [replay available]" in captured.out
    assert captured_arguments == [
        str(tmp_path / "events"),
        str(tmp_path / "aggregation.yaml"),
        str(tmp_path / "aggregation"),
    ]


def test_full_cli_reports_stage_six_artifacts(
    tmp_path: Path,
    config_paths: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    stage6_summary = SimpleNamespace(
        total_complete_movements=2,
        total_accepted_crossing_events=4,
        total_pcu_demand=5.5,
        peak_interval_by_duration={
            "900": {"interval_start_s": 900.0}
        },
        phf=0.8,
        phf_unavailable_reason=None,
    )

    class FakeService:
        def analyze(self, **_: object) -> SimpleNamespace:
            path = tmp_path / "artifact"
            return SimpleNamespace(
                run_id="stage6-run",
                processed_frame_count=100,
                detection_row_count=10,
                unique_track_count=4,
                track_observation_row_count=20,
                terminated_track_count=4,
                class_counts={vehicle_class: 0 for vehicle_class in VehicleClass},
                detection_artifact_path=path,
                track_artifact_path=path,
                annotated_video_path=None,
                pipeline_stage_reached="traffic_aggregation",
                crossing_event_artifact_path=path,
                crossing_event_row_count=4,
                zone_event_row_count=4,
                event_diagnostic_row_count=0,
                zone_event_artifact_path=path,
                movement_event_artifact_path=path,
                event_diagnostic_artifact_path=path,
                aggregation_summary=stage6_summary,
                interval_count_row_count=8,
                movement_demand_row_count=2,
                headway_observation_row_count=3,
                travel_time_observation_row_count=2,
                pcu_demand_row_count=6,
                statistics_row_count=5,
                aggregation_diagnostic_row_count=1,
                demand_summary_path=path,
                interval_count_artifact_path=path,
                movement_demand_artifact_path=path,
                headway_artifact_path=path,
                travel_time_artifact_path=path,
                pcu_demand_artifact_path=path,
                aggregate_statistics_artifact_path=path,
            )

    monkeypatch.setattr(cli_module, "InitializeRunService", FakeService)
    exit_code = main(
        [
            "analyze",
            "--video",
            str(tmp_path / "video.mp4"),
            "--scene",
            str(config_paths[0]),
            "--cv-config",
            str(config_paths[1]),
            "--engineering-config",
            str(config_paths[2]),
        ]
    )

    output = capsys.readouterr().out
    assert exit_code == 0
    assert "Confirmed crossing events: 4" in output
    assert "Complete movement events: 2" in output
    assert "Total vehicles counted: 4" in output
    assert "Peak 15-minute interval: 900.0 s" in output
    assert "PHF: 0.8" in output
    assert "Stage reached: traffic_aggregation" in output
