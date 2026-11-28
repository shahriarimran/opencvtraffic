"""Argument parsing and terminal presentation through Stage 7."""

from __future__ import annotations

import argparse
import sys
import threading
import webbrowser
from collections.abc import Sequence
from pathlib import Path
from typing import NoReturn

from traffic_junction.config.loader import load_scene_configuration
from traffic_junction.domain.enums import (
    CalibrationStatus,
    CoordinateSystem,
    VehicleClass,
)
from traffic_junction.domain.exceptions import (
    ConfigurationError,
    TrafficJunctionError,
    VideoIngestionError,
)
from traffic_junction.orchestration.initialize_run import InitializeRunService
from traffic_junction.orchestration.reprocess_aggregation import (
    AggregateReprocessService,
)
from traffic_junction.orchestration.reprocess_engineering import (
    EngineeringReprocessService,
)
from traffic_junction.orchestration.reprocess_events import EventReprocessService
from traffic_junction.orchestration.reprocess_scene import SceneReprocessService
from traffic_junction.reporting.frame_export import export_scene_frame
from traffic_junction.reporting.scene_overlay import SceneOverlayOptions
from traffic_junction.reporting.scene_preview import create_scene_preview
from traffic_junction.scene.calibration import (
    initialize_scene_configuration,
    validate_scene_for_video,
)
from traffic_junction.video_io.probe import probe_video


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""

    parser = argparse.ArgumentParser(
        prog="traffic-junction",
        description=(
            "Run reproducible vehicle detection, tracking, scene processing, "
            "traffic-event extraction, demand aggregation, and optional "
            "preliminary junction assessment for a local MP4."
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    analyze = subparsers.add_parser(
        "analyze",
        help="Validate inputs and run Stage 0–6 with optional Stage 7.",
    )
    analyze.add_argument("--video", required=True, help="Path to a local MP4 file.")
    analyze.add_argument(
        "--scene",
        required=True,
        help="Path to the scene YAML configuration.",
    )
    analyze.add_argument(
        "--cv-config",
        required=True,
        help="Path to the computer-vision YAML configuration.",
    )
    analyze.add_argument(
        "--engineering-config",
        required=True,
        help="Path to the engineering YAML configuration.",
    )
    analyze.add_argument(
        "--aggregation-config",
        default="configs/aggregation/default.yaml",
        help=(
            "Path to the Stage 6 aggregation YAML configuration "
            "(default: configs/aggregation/default.yaml)."
        ),
    )
    analyze.add_argument(
        "--stage7-engineering-config",
        help=(
            "Optional analysis-ready SEAA3842 Stage 7 YAML. If omitted or "
            "invalid, valid Stage 6 output remains the final completed stage."
        ),
    )
    analyze.add_argument(
        "--output",
        default="artifacts",
        help="Artifact root directory (default: artifacts).",
    )
    analyze.add_argument(
        "--max-frames",
        type=_positive_integer,
        help="Process only the first N frames (development and smoke tests).",
    )
    analyze.add_argument(
        "--no-annotated-video",
        action="store_true",
        help="Skip generation of annotated_video.mp4.",
    )
    preview = subparsers.add_parser(
        "scene-preview",
        help="Render one requested video frame with configured scene geometry.",
    )
    preview.add_argument("--video", required=True, help="Path to a local MP4 file.")
    preview.add_argument(
        "--scene",
        required=True,
        help="Path to the scene YAML configuration.",
    )
    preview.add_argument(
        "--frame-index",
        type=_non_negative_integer,
        default=0,
        help="Zero-based frame to decode (default: 0).",
    )
    preview.add_argument(
        "--output",
        required=True,
        help="PNG output path.",
    )
    preview.add_argument(
        "--show-approaches",
        action="store_true",
        help="Render approach polygons and direction vectors.",
    )
    preview.add_argument(
        "--show-lanes",
        action="store_true",
        help="Render lane polygons.",
    )
    preview.add_argument(
        "--show-zones",
        action="store_true",
        help="Render semantic zones.",
    )
    preview.add_argument(
        "--show-gates",
        action="store_true",
        help="Render directed gates.",
    )
    preview.add_argument(
        "--show-vertices",
        action="store_true",
        help="Label polygon and gate vertices.",
    )
    preview.add_argument(
        "--show-coordinates",
        action="store_true",
        help="Label vertex coordinates in the configured coordinate system.",
    )
    preview.add_argument(
        "--no-geometry",
        action="store_true",
        help="Export the clean requested frame without any overlay.",
    )
    preview.add_argument(
        "--force",
        action="store_true",
        help="Explicitly replace an existing output PNG.",
    )

    scene_init = subparsers.add_parser(
        "scene-init",
        help="Initialize an empty, schema-valid scene YAML from an MP4.",
    )
    scene_init.add_argument("--video", required=True, help="Path to a local MP4 file.")
    scene_init.add_argument("--output", required=True, help="YAML output path.")
    scene_init.add_argument(
        "--coordinate-system",
        choices=[
            CoordinateSystem.NORMALIZED_IMAGE.value,
            CoordinateSystem.PIXEL.value,
        ],
        default=CoordinateSystem.NORMALIZED_IMAGE.value,
        help="Geometry coordinate system (default: normalized_image).",
    )
    scene_init.add_argument(
        "--frame-index",
        type=_non_negative_integer,
        default=0,
        help="Reference frame index (default: 0).",
    )
    scene_init.add_argument(
        "--status",
        choices=[
            CalibrationStatus.DRAFT.value,
            CalibrationStatus.PLACEHOLDER.value,
        ],
        default=CalibrationStatus.DRAFT.value,
        help="Initial status; never promotes a scene beyond draft.",
    )
    scene_init.add_argument("--scene-id", help="Override the video-stem scene ID.")
    scene_init.add_argument(
        "--force",
        action="store_true",
        help="Explicitly replace an existing YAML file.",
    )

    scene_frame = subparsers.add_parser(
        "scene-frame",
        help="Export one clean reference frame with no overlays.",
    )
    scene_frame.add_argument("--video", required=True, help="Path to a local MP4 file.")
    scene_frame.add_argument("--output", required=True, help="PNG output path.")
    scene_frame.add_argument(
        "--frame-index",
        type=_non_negative_integer,
        default=0,
        help="Zero-based frame to export (default: 0).",
    )
    scene_frame.add_argument(
        "--force",
        action="store_true",
        help="Explicitly replace an existing output PNG.",
    )

    scene_validate = subparsers.add_parser(
        "scene-validate",
        help="Report schema, video compatibility, and analysis readiness.",
    )
    scene_validate.add_argument(
        "--video",
        required=True,
        help="Path to the target local MP4 file.",
    )
    scene_validate.add_argument(
        "--scene",
        required=True,
        help="Path to the scene YAML configuration.",
    )

    scene_reprocess = subparsers.add_parser(
        "scene-reprocess",
        help="Reapply scene geometry to immutable canonical Stage 3 tracks.",
    )
    scene_reprocess.add_argument(
        "--run-dir",
        required=True,
        help="Parent analysis run directory.",
    )
    scene_reprocess.add_argument(
        "--scene",
        required=True,
        help="Path to the scene YAML configuration.",
    )
    scene_reprocess.add_argument(
        "--output",
        default="artifacts/scene_calibration",
        help="Derived calibration-run root (default: artifacts/scene_calibration).",
    )
    event_reprocess = subparsers.add_parser(
        "event-reprocess",
        help="Extract Stage 5 events from immutable canonical Stage 4 artifacts.",
    )
    event_reprocess.add_argument(
        "--run-dir",
        required=True,
        help="Parent full-analysis or calibration Stage 4 run directory.",
    )
    event_reprocess.add_argument(
        "--scene",
        required=True,
        help="Exact scene YAML used by the parent Stage 4 run.",
    )
    event_reprocess.add_argument(
        "--output",
        default="artifacts/event_reprocessing",
        help="Derived event-run root (default: artifacts/event_reprocessing).",
    )
    aggregate_reprocess = subparsers.add_parser(
        "aggregate-reprocess",
        help="Aggregate immutable canonical Stage 5 event artifacts.",
    )
    aggregate_reprocess.add_argument(
        "--run-dir",
        required=True,
        help="Parent full-analysis or derived Stage 5 event run directory.",
    )
    engineering_reprocess = subparsers.add_parser(
        "engineering-reprocess",
        help="Assess immutable canonical Stage 6 demand artifacts.",
    )
    engineering_reprocess.add_argument(
        "--run-dir",
        required=True,
        help="Parent full-analysis or derived Stage 6 aggregation run directory.",
    )
    engineering_reprocess.add_argument(
        "--engineering-config",
        required=True,
        help="Path to an analysis-ready Stage 7 engineering YAML.",
    )
    engineering_reprocess.add_argument(
        "--output",
        default="artifacts/engineering",
        help="Derived engineering-run root (default: artifacts/engineering).",
    )
    aggregate_reprocess.add_argument(
        "--aggregation-config",
        default="configs/aggregation/default.yaml",
        help=(
            "Path to the aggregation YAML configuration "
            "(default: configs/aggregation/default.yaml)."
        ),
    )
    aggregate_reprocess.add_argument(
        "--output",
        default="artifacts/aggregation_reprocessing",
        help=(
            "Derived aggregation-run root "
            "(default: artifacts/aggregation_reprocessing)."
        ),
    )
    api = subparsers.add_parser(
        "api",
        help="Start the versioned local FastAPI backend.",
    )
    api.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind host (default: 127.0.0.1; use another host explicitly).",
    )
    api.add_argument(
        "--port",
        type=_positive_integer,
        default=8000,
        help="Bind port (default: 8000).",
    )
    api.add_argument(
        "--reload",
        action="store_true",
        help="Reload backend modules during development.",
    )
    gui = subparsers.add_parser(
        "gui",
        help="Start the local backend and production frontend, then open a browser.",
    )
    gui.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind host (default: 127.0.0.1).",
    )
    gui.add_argument(
        "--port",
        type=_positive_integer,
        default=8000,
        help="Bind port (default: 8000).",
    )
    gui.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not open the system browser automatically.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""

    arguments = build_parser().parse_args(argv)
    if arguments.command in {"api", "gui"}:
        import uvicorn

        if arguments.command == "gui":
            frontend = Path.cwd() / "apps" / "web" / "dist" / "index.html"
            if not frontend.is_file():
                print(
                    "Error: production frontend is missing. Run "
                    "'cd apps/web && npm run build'.",
                    file=sys.stderr,
                )
                return 1
            url = f"http://{arguments.host}:{arguments.port}"
            print(f"Traffic Junction GUI: {url}")
            if not arguments.no_browser:
                threading.Timer(1.0, webbrowser.open, args=(url,)).start()
        uvicorn.run(
            "traffic_junction.api.app:app",
            host=arguments.host,
            port=arguments.port,
            reload=(arguments.reload if arguments.command == "api" else False),
        )
        return 0
    try:
        if arguments.command == "scene-init":
            initialized = initialize_scene_configuration(
                arguments.video,
                arguments.output,
                coordinate_system=CoordinateSystem(arguments.coordinate_system),
                frame_index=arguments.frame_index,
                status=CalibrationStatus(arguments.status),
                force=arguments.force,
                scene_id=arguments.scene_id,
            )
            print("Scene draft initialized successfully")
            print(f"Scene: {initialized.output_path}")
            print(
                "Dimensions: "
                f"{initialized.video_metadata.width_px} x "
                f"{initialized.video_metadata.height_px}"
            )
            print(f"Frames: {initialized.video_metadata.frame_count}")
            print(f"FPS: {initialized.video_metadata.fps:.6g}")
            print(f"Checksum: {initialized.video_metadata.checksum_sha256}")
            print(f"Calibration status: {arguments.status}")
            print("Analysis readiness: not ready (geometry collections are empty)")
            return 0
        if arguments.command == "scene-frame":
            exported = export_scene_frame(
                arguments.video,
                arguments.output,
                frame_index=arguments.frame_index,
                force=arguments.force,
            )
            print("Clean scene frame exported successfully")
            print(f"Output: {exported.output_path}")
            print(f"Frame: {exported.frame_index}")
            print(f"Timestamp: {exported.timestamp_s:.6f} s")
            print(f"Dimensions: {exported.width_px} x {exported.height_px}")
            return 0
        if arguments.command == "scene-validate":
            try:
                scene = load_scene_configuration(arguments.scene)
            except ConfigurationError as exc:
                print("Schema: invalid", file=sys.stderr)
                print(f"Error: {exc}", file=sys.stderr)
                return 1
            print("Schema: valid")
            try:
                metadata = probe_video(arguments.video)
            except VideoIngestionError as exc:
                print("Video compatibility: invalid")
                print("Analysis readiness: not evaluated")
                print("Calibration status: not evaluated")
                print(f"Compatibility error: {exc}")
                return 1
            report = validate_scene_for_video(scene, metadata)
            print(
                "Video compatibility: "
                f"{'valid' if report.video_compatible else 'invalid'}"
            )
            print(
                "Analysis readiness: "
                f"{'ready' if report.analysis_ready else 'not ready'}"
            )
            status = (
                report.calibration_status.value
                if report.calibration_status is not None
                else "unspecified (legacy)"
            )
            print(f"Calibration status: {status}")
            for error in report.compatibility_errors:
                print(f"Compatibility error: {error}")
            for issue in report.readiness_issues:
                print(f"Readiness issue: {issue}")
            for warning in report.warnings:
                print(f"Warning: {warning}")
            return 0 if report.video_compatible else 1
        if arguments.command == "scene-preview":
            selected_layers = (
                arguments.show_approaches,
                arguments.show_lanes,
                arguments.show_zones,
                arguments.show_gates,
            )
            if arguments.no_geometry and any(selected_layers):
                raise TrafficJunctionError(
                    "--no-geometry cannot be combined with geometry layer options."
                )
            all_layers = not any(selected_layers)
            options = SceneOverlayOptions(
                show_approaches=all_layers or arguments.show_approaches,
                show_lanes=all_layers or arguments.show_lanes,
                show_zones=all_layers or arguments.show_zones,
                show_gates=all_layers or arguments.show_gates,
                show_directions=all_layers or arguments.show_approaches,
                show_vertices=arguments.show_vertices,
                show_coordinates=arguments.show_coordinates,
            )
            preview = create_scene_preview(
                arguments.video,
                arguments.scene,
                arguments.output,
                frame_index=arguments.frame_index,
                options=options,
                no_geometry=arguments.no_geometry,
                force=arguments.force,
            )
            print("Scene preview completed successfully")
            print(f"Frame: {preview.frame_index}")
            print(f"Timestamp: {preview.timestamp_s:.6f} s")
            print(f"Dimensions: {preview.width_px} x {preview.height_px}")
            print(f"Scene preview: {preview.output_path}")
            for warning in preview.warnings:
                print(f"Warning: {warning}")
            return 0
        if arguments.command == "scene-reprocess":
            reprocess_result = SceneReprocessService().reprocess(
                arguments.run_dir,
                arguments.scene,
                arguments.output,
            )
            print("Scene reprocessing completed successfully")
            print(f"Parent run ID: {reprocess_result.parent_run_id}")
            print(f"Derived run ID: {reprocess_result.derived_run_id}")
            print("Perception artifacts reused: yes")
            print(
                "Active observations: "
                f"{reprocess_result.summary.active_observations_processed}"
            )
            print(
                "Approach assignment rate: "
                f"{reprocess_result.summary.approach_assignment_rate:.2%}"
            )
            print(
                "Lane assignment rate: "
                f"{reprocess_result.summary.lane_assignment_rate:.2%}"
            )
            print(f"Unassigned rate: {reprocess_result.summary.unassigned_rate:.2%}")
            print(f"Gate states: {reprocess_result.summary.gate_state_rows}")
            print(f"Output directory: {reprocess_result.output_directory}")
            print(f"Calibration summary: {reprocess_result.summary_path}")
            print(f"Calibration manifest: {reprocess_result.manifest_path}")
            for warning in reprocess_result.summary.warnings:
                print(f"Warning: {warning}")
            return 0
        if arguments.command == "event-reprocess":
            event_result = EventReprocessService().reprocess(
                arguments.run_dir,
                arguments.scene,
                arguments.output,
            )
            print("Event reprocessing completed successfully")
            print(f"Parent run ID: {event_result.parent_run_id}")
            print(f"Derived run ID: {event_result.derived_run_id}")
            print("Perception artifacts reused: yes")
            print("Scene artifacts reused: yes")
            print(
                f"Accepted crossings: "
                f"{event_result.summary.accepted_crossing_count}"
            )
            print(
                f"Zone events: {event_result.summary.zone_event_row_count}"
            )
            print(
                f"Complete movements: "
                f"{event_result.summary.complete_movement_count}"
            )
            print(
                f"Incomplete movements: "
                f"{event_result.summary.incomplete_movement_count}"
            )
            print(f"Diagnostics: {event_result.summary.diagnostic_row_count}")
            print(f"Output directory: {event_result.output_directory}")
            print(f"Event summary: {event_result.summary_path}")
            print(f"Event manifest: {event_result.manifest_path}")
            for warning in event_result.summary.warnings:
                print(f"Warning: {warning}")
            return 0
        if arguments.command == "aggregate-reprocess":
            aggregate_result = AggregateReprocessService().reprocess(
                arguments.run_dir,
                arguments.aggregation_config,
                arguments.output,
            )
            aggregation_summary = aggregate_result.summary
            print("Aggregation reprocessing completed successfully")
            print(f"Parent run ID: {aggregate_result.parent_run_id}")
            print(
                "Derived aggregation run ID: "
                f"{aggregate_result.derived_run_id}"
            )
            print("Perception artifacts reused: yes")
            print("Scene artifacts reused: yes")
            print("Event artifacts reused: yes")
            print(
                "Crossing events aggregated: "
                f"{aggregation_summary.accepted_crossing_event_input_rows}"
            )
            print(
                "Complete movements: "
                f"{aggregation_summary.accepted_complete_movement_event_input_rows}"
            )
            print(
                "Incomplete movements excluded: "
                f"{aggregation_summary.excluded_incomplete_movement_rows}"
            )
            print(f"Total PCU: {aggregation_summary.total_pcu_demand:.6g}")
            print(
                "PHF: "
                f"{aggregation_summary.phf:.6g}"
                if aggregation_summary.phf is not None
                else (
                    "PHF: unavailable "
                    f"({aggregation_summary.phf_unavailable_reason})"
                )
            )
            print(f"Output directory: {aggregate_result.output_directory}")
            print(f"Aggregation summary: {aggregate_result.summary_path}")
            print(f"Aggregation manifest: {aggregate_result.manifest_path}")
            print("Next stage: junction_engineering_assessment [replay available]")
            for warning in aggregation_summary.warnings:
                print(f"Warning: {warning}")
            return 0
        if arguments.command == "engineering-reprocess":
            engineering_result = EngineeringReprocessService().reprocess(
                arguments.run_dir,
                arguments.engineering_config,
                arguments.output,
            )
            engineering_summary = engineering_result.summary
            print("Engineering assessment completed")
            print(f"Parent aggregation run: {engineering_result.parent_run_id}")
            print(f"Engineering run ID: {engineering_result.derived_run_id}")
            print("Methodology: SEAA3842 pre-timed")
            print(f"Scenario: {engineering_summary.scenario_id}")
            print(
                "Design interval: "
                f"{engineering_summary.selected_interval_start_s:.6g}-"
                f"{engineering_summary.selected_interval_end_s:.6g} s"
            )
            print(
                f"Design demand: "
                f"{engineering_summary.selected_demand_pcu_h:.6g} pcu/h"
            )
            print(f"Phases: {engineering_summary.phase_count}")
            print(f"Y: {engineering_summary.sum_critical_flow_ratios:.6g}")
            print(f"L: {engineering_summary.total_lost_time_s:.6g} s")
            if engineering_summary.reserve_capacity_percent is None:
                print("Reserve capacity: unavailable")
            else:
                print(
                    "Reserve capacity: "
                    f"{engineering_summary.reserve_capacity_percent:.6g} %"
                )
            if engineering_summary.optimum_cycle_s is None:
                print("Optimum cycle Co: unavailable")
            else:
                print(
                    f"Optimum cycle Co: "
                    f"{engineering_summary.optimum_cycle_s:.6g} s"
                )
            print(
                "Configured minimum cycle Cm: "
                + (
                    f"{engineering_summary.minimum_cycle_configured_s:.6g} s"
                    if engineering_summary.minimum_cycle_configured_s
                    is not None
                    else "unavailable"
                )
            )
            print(
                "Configured practical cycle Cp: "
                + (
                    f"{engineering_summary.practical_cycle_configured_s:.6g} s"
                    if engineering_summary.practical_cycle_configured_s
                    is not None
                    else "unavailable"
                )
            )
            print(
                f"Selected cycle C: "
                f"{engineering_summary.selected_cycle_s:.6g} s"
            )
            print(
                "Maximum degree of saturation: "
                f"{engineering_summary.maximum_degree_of_saturation:.6g}"
            )
            print(
                "Timing plan: "
                f"{engineering_result.output_directory / 'timing_plan.json'}"
            )
            print(f"Engineering summary: {engineering_result.summary_path}")
            print("Stage reached: junction_engineering_assessment")
            print("Next milestone: GUI MVP / validation and reporting")
            for warning in engineering_summary.warnings:
                print(f"Warning: {warning}")
            return 0
        if arguments.command != "analyze":
            return 2
        result = InitializeRunService().analyze(
            video_path=arguments.video,
            scene_config_path=arguments.scene,
            cv_config_path=arguments.cv_config,
            engineering_config_path=arguments.engineering_config,
            aggregation_config_path=arguments.aggregation_config,
            stage7_engineering_config_path=(
                arguments.stage7_engineering_config
            ),
            output_directory=arguments.output,
            max_frames=arguments.max_frames,
            generate_annotated_video=not arguments.no_annotated_video,
        )
    except TrafficJunctionError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        operation = "analysis" if arguments.command == "analyze" else "operation"
        print(f"Error: {operation} interrupted by user.", file=sys.stderr)
        return 130

    counts = result.class_counts
    print("Run completed successfully")
    print(f"Run ID: {result.run_id}")
    print(f"Frames processed: {result.processed_frame_count}")
    print(f"Detections: {result.detection_row_count}")
    print(f"Unique tracks: {result.unique_track_count}")
    print(f"Active observations: {result.track_observation_row_count}")
    print(f"Tracks terminated: {result.terminated_track_count}")
    if hasattr(result, "scene_assignment_row_count"):
        print(f"Scene assignments: {result.scene_assignment_row_count}")
        print(f"Trajectory points: {result.trajectory_point_row_count}")
        print(f"Gate states: {result.gate_state_row_count}")
        print(f"Direction-valid points: {result.direction_valid_count}")
    print(f"Cars: {counts[VehicleClass.CAR]}")
    print(f"Motorcycles: {counts[VehicleClass.MOTORCYCLE]}")
    print(f"Buses: {counts[VehicleClass.BUS]}")
    print(f"Trucks: {counts[VehicleClass.TRUCK]}")
    print(f"Other vehicles: {counts[VehicleClass.OTHER_VEHICLE]}")
    print(f"Detection artifact: {result.detection_artifact_path}")
    print(f"Track artifact: {result.track_artifact_path}")
    if hasattr(result, "scene_assignment_artifact_path"):
        print(f"Scene assignment artifact: {result.scene_assignment_artifact_path}")
        print(f"Trajectory artifact: {result.trajectory_point_artifact_path}")
        print(f"Gate-state artifact: {result.gate_state_artifact_path}")
    if hasattr(result, "crossing_event_artifact_path"):
        print(f"Confirmed crossing events: {result.crossing_event_row_count}")
        print(f"Zone events: {result.zone_event_row_count}")
        print(
            "Complete movement events: "
            f"{result.aggregation_summary.total_complete_movements}"
        )
        print(f"Event diagnostics: {result.event_diagnostic_row_count}")
        print(f"Crossing artifact: {result.crossing_event_artifact_path}")
        print(f"Zone-event artifact: {result.zone_event_artifact_path}")
        print(f"Movement artifact: {result.movement_event_artifact_path}")
        print(f"Event diagnostics artifact: {result.event_diagnostic_artifact_path}")
    if hasattr(result, "aggregation_summary"):
        print(f"Interval count rows: {result.interval_count_row_count}")
        print(f"Movement demand rows: {result.movement_demand_row_count}")
        print(f"Headway observations: {result.headway_observation_row_count}")
        print(f"Travel-time observations: {result.travel_time_observation_row_count}")
        print(f"PCU demand rows: {result.pcu_demand_row_count}")
        print(f"Aggregate statistic rows: {result.statistics_row_count}")
        print(f"Aggregation diagnostics: {result.aggregation_diagnostic_row_count}")
        print(
            "Total vehicles counted: "
            f"{result.aggregation_summary.total_accepted_crossing_events}"
        )
        print(f"Total PCU: {result.aggregation_summary.total_pcu_demand:.6g}")
        peak = result.aggregation_summary.peak_interval_by_duration.get("900")
        print(
            f"Peak 15-minute interval: {peak['interval_start_s']} s"
            if peak is not None
            else "Peak 15-minute interval: unavailable"
        )
        print(
            f"PHF: {result.aggregation_summary.phf:.6g}"
            if result.aggregation_summary.phf is not None
            else (
                "PHF: unavailable "
                f"({result.aggregation_summary.phf_unavailable_reason})"
            )
        )
        print(f"Interval-count artifact: {result.interval_count_artifact_path}")
        print(f"Movement-demand artifact: {result.movement_demand_artifact_path}")
        print(f"Headway artifact: {result.headway_artifact_path}")
        print(f"Travel-time artifact: {result.travel_time_artifact_path}")
        print(f"PCU artifact: {result.pcu_demand_artifact_path}")
        print(
            "Statistics artifact: "
            f"{result.aggregate_statistics_artifact_path}"
        )
        print(f"Demand summary: {result.demand_summary_path}")
    full_engineering_summary = getattr(result, "engineering_summary", None)
    if full_engineering_summary is not None:
        engineering_summary = full_engineering_summary
        print(
            "Engineering scenario: "
            f"{engineering_summary.scenario_id}"
        )
        print(
            "Engineering selected cycle: "
            f"{engineering_summary.selected_cycle_s:.6g} s"
        )
        print(
            "Engineering maximum degree of saturation: "
            f"{engineering_summary.maximum_degree_of_saturation:.6g}"
        )
    annotated = (
        str(result.annotated_video_path)
        if result.annotated_video_path is not None
        else "[disabled]"
    )
    print(f"Annotated video: {annotated}")
    print(f"Stage reached: {result.pipeline_stage_reached}")
    if result.pipeline_stage_reached == "junction_engineering_assessment":
        print("Next milestone: GUI MVP / validation and reporting")
    elif result.pipeline_stage_reached == "traffic_aggregation":
        print("Next stage: junction_engineering_assessment [configuration required]")
    elif result.pipeline_stage_reached == "traffic_event_extraction":
        print("Next stage: traffic_aggregation [not completed]")
    elif result.pipeline_stage_reached == "scene_and_trajectory_processing":
        print("Next stage: traffic_event_extraction [not completed]")
    else:
        print("Next stage: scene_and_trajectory_processing [not implemented]")
    return 0


def _positive_integer(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a positive integer") from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return parsed


def _non_negative_integer(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a non-negative integer") from exc
    if parsed < 0:
        raise argparse.ArgumentTypeError("must be a non-negative integer")
    return parsed


def entrypoint() -> NoReturn:
    """Console-script adapter that exits with :func:`main`'s status."""

    raise SystemExit(main())


if __name__ == "__main__":
    entrypoint()
