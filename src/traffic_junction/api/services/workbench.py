"""Project-owned application workflows over the existing analytical core."""

from __future__ import annotations

import json
import math
import os
from collections import defaultdict
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4

import cv2
import pyarrow.parquet as pq
import yaml

from traffic_junction.config.loader import load_scene_configuration
from traffic_junction.engineering.configuration import (
    EngineeringAssessmentConfiguration,
    engineering_configuration_sha256,
)
from traffic_junction.engineering.inputs import build_method_inputs
from traffic_junction.engineering.methods.seaa3842_pretimed import (
    SEAA3842PreTimedSignalMethod,
)
from traffic_junction.engineering.models import (
    DesignDemand,
    JunctionAssessment,
    JunctionDemand,
    ProvenanceCategory,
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
from traffic_junction.projects.imports import (
    CsvDemandImporter,
    ImportPreview,
    Seaa3842ExcelImporter,
)
from traffic_junction.projects.models import (
    DemandDataset,
    DemandRow,
    DemandSource,
    ProjectStatus,
    SceneDocument,
    SourceRecord,
    SourceType,
    ValidationSummary,
    utc_now,
)
from traffic_junction.projects.storage import (
    ProjectStore,
    file_sha256,
    validate_identifier,
)
from traffic_junction.reporting.engineering_report import EngineeringReportExporter
from traffic_junction.reporting.timing_diagram import write_timing_diagram
from traffic_junction.storage.file_output import publish_text
from traffic_junction.video_io.probe import probe_video

MAX_UPLOAD_BYTES = 500 * 1024 * 1024
_UPLOAD_RULES: dict[SourceType, tuple[frozenset[str], str]] = {
    SourceType.VIDEO: (frozenset({".mp4"}), "videos"),
    SourceType.CSV: (frozenset({".csv"}), "csv"),
    SourceType.EXCEL: (frozenset({".xlsx", ".xlsm"}), "spreadsheets"),
}
_UPLOAD_MEDIA_TYPES: dict[SourceType, frozenset[str]] = {
    SourceType.VIDEO: frozenset({"video/mp4", "application/octet-stream"}),
    SourceType.CSV: frozenset(
        {"text/csv", "application/vnd.ms-excel", "application/octet-stream"}
    ),
    SourceType.EXCEL: frozenset(
        {
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "application/vnd.ms-excel.sheet.macroenabled.12",
            "application/octet-stream",
        }
    ),
}


class WorkbenchService:
    def __init__(self, store: ProjectStore) -> None:
        self.store = store

    def store_upload(
        self,
        project_id: str,
        source_type: SourceType,
        original_filename: str,
        media_type: str,
        stream: BinaryIO,
    ) -> SourceRecord:
        allowed, folder = _UPLOAD_RULES[source_type]
        suffix = Path(original_filename).suffix.lower()
        if suffix not in allowed:
            raise ValueError(
                f"Unsupported {source_type.value} extension {suffix!r}; "
                f"allowed: {sorted(allowed)}."
            )
        normalized_media_type = (media_type or "application/octet-stream").lower()
        if normalized_media_type not in _UPLOAD_MEDIA_TYPES[source_type]:
            raise ValueError(
                f"Unsupported media type {normalized_media_type!r} for "
                f"{source_type.value} upload."
            )
        safe_name = f"{uuid4().hex}{suffix}"
        directory = self.store.project_directory(project_id) / "sources" / folder
        target = directory / safe_name
        temporary = directory / f".{safe_name}.{uuid4().hex}.upload"
        size = 0
        try:
            with temporary.open("xb") as output:
                while chunk := stream.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_UPLOAD_BYTES:
                        raise ValueError(
                            f"Upload exceeds {MAX_UPLOAD_BYTES} byte GUI v1 limit."
                        )
                    output.write(chunk)
                output.flush()
                os.fsync(output.fileno())
            os.link(temporary, target)
            temporary.unlink()
        except (Exception, KeyboardInterrupt):
            temporary.unlink(missing_ok=True)
            target.unlink(missing_ok=True)
            raise
        metadata: dict[str, str | int | float | bool | None] = {}
        if source_type == SourceType.VIDEO:
            try:
                video_metadata = probe_video(target)
                metadata = {
                    "width_px": video_metadata.width_px,
                    "height_px": video_metadata.height_px,
                    "fps": video_metadata.fps,
                    "frame_count": video_metadata.frame_count,
                    "duration_s": video_metadata.duration_s,
                }
            except Exception:
                target.unlink(missing_ok=True)
                raise
        source = SourceRecord(
            source_id=validate_identifier(
                f"src-{source_type.value}-{uuid4().hex[:12]}", "source ID"
            ),
            source_type=source_type,
            original_filename=Path(original_filename).name,
            stored_filename=safe_name,
            media_type=normalized_media_type,
            size_bytes=size,
            sha256=file_sha256(target),
            created_at_utc=utc_now(),
            metadata=metadata,
        )
        return self.store.add_source(project_id, source)

    def extract_reference_frame(
        self, project_id: str, source_id: str, frame_index: int
    ) -> SourceRecord:
        video = self.store.source_path(project_id, source_id)
        capture = cv2.VideoCapture(str(video))
        try:
            if not capture.isOpened():
                raise ValueError("Uploaded MP4 cannot be opened.")
            frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
            if frame_index >= frame_count:
                raise ValueError(
                    f"Frame index {frame_index} is outside 0..{max(0, frame_count - 1)}."
                )
            capture.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
            ok, frame = capture.read()
            if not ok or frame is None:
                raise ValueError(f"Could not decode frame {frame_index}.")
            encoded, buffer = cv2.imencode(".png", frame)  # type: ignore[attr-defined]
            if not encoded:
                raise ValueError("Could not encode reference frame.")
        finally:
            capture.release()
        filename = f"{uuid4().hex}.png"
        directory = self.store.project_directory(project_id) / "sources" / "frames"
        target = directory / filename
        temporary = directory / f".{filename}.{uuid4().hex}.tmp"
        with temporary.open("xb") as stream:
            stream.write(buffer.tobytes())
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, target)
        temporary.unlink()
        source = SourceRecord(
            source_id=validate_identifier(f"src-frame-{uuid4().hex[:12]}", "source ID"),
            source_type=SourceType.VIDEO,
            original_filename=f"{Path(video).stem}-frame-{frame_index}.png",
            stored_filename=filename,
            media_type="image/png",
            size_bytes=target.stat().st_size,
            sha256=file_sha256(target),
            created_at_utc=utc_now(),
            metadata={"parent_source_id": source_id, "frame_index": frame_index},
        )
        return self.store.add_source(project_id, source)

    def validate_scene(self, project_id: str) -> tuple[bool, bool, list[str], list[str]]:
        scene = self.store.read_scene_optional(project_id)
        if scene is None:
            return True, False, [], ["No scene has been configured."]
        errors: list[str] = []
        warnings: list[str] = list(scene.validation_warnings)
        kinds = {item.kind for item in scene.camera_geometry}
        for item in scene.camera_geometry:
            if item.coordinate_system not in {"pixel", "normalized_image"}:
                errors.append(
                    f"{item.element_id}: camera geometry requires pixel or "
                    "normalized_image coordinates."
                )
            if item.kind.endswith("_zone") and len(item.coordinates) < 3:
                errors.append(f"{item.element_id}: polygon requires at least 3 points.")
            if item.kind == "gate" and len(item.coordinates) != 2:
                errors.append(f"{item.element_id}: gate requires exactly 2 points.")
        required = {"entry_zone", "junction_zone", "exit_zone", "gate"}
        missing = required - kinds
        if missing:
            warnings.append(f"Missing analysis geometry: {sorted(missing)}.")
        if not scene.engineering_geometry:
            warnings.append("Engineering geometry has not been configured.")
        coordinate_systems = {
            item.coordinate_system for item in scene.camera_geometry
        }
        if len(coordinate_systems) > 1:
            errors.append(
                "Camera geometry must use one explicit coordinate system."
            )
        approaches = [
            item
            for item in scene.camera_geometry
            if item.kind == "approach_polygon"
        ]
        if not approaches:
            errors.append("At least one approach polygon is required.")
        for approach in approaches:
            for kind in ("entry_zone", "exit_zone", "lane_polygon", "gate"):
                candidates = [
                    item
                    for item in scene.camera_geometry
                    if item.kind == kind
                    and (
                        item.properties.get("approach_id")
                        == approach.element_id
                        or len(approaches) == 1
                    )
                ]
                if not candidates:
                    errors.append(
                        f"{approach.element_id}: missing referenced {kind}."
                    )
        ready = not errors and not missing
        return not errors, ready, errors, warnings

    def promote_validated_scene(self, project_id: str) -> SceneDocument:
        schema_valid, ready, errors, _ = self.validate_scene(project_id)
        if not schema_valid or not ready:
            raise ValueError(
                "Scene cannot be marked validated: " + "; ".join(errors)
            )
        scene = self.store.read_scene_optional(project_id)
        assert scene is not None
        promoted = self.store.write_scene(
            project_id,
            scene.model_copy(update={"status": ProjectStatus.VALIDATED}),
        )
        payload = self._canonical_scene_payload(project_id, promoted)
        path = (
            self.store.project_directory(project_id)
            / "scenes"
            / "canonical_scene.yaml"
        )
        publish_text(
            path,
            yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
            force=True,
        )
        load_scene_configuration(path)
        return promoted

    def _canonical_scene_payload(
        self, project_id: str, scene: SceneDocument
    ) -> dict[str, object]:
        elements = scene.camera_geometry
        approaches = [
            item for item in elements if item.kind == "approach_polygon"
        ]

        def belongs(element: object, approach_id: str) -> bool:
            from traffic_junction.projects.models import GeometryElement

            if not isinstance(element, GeometryElement):
                return False
            return (
                element.properties.get("approach_id") == approach_id
                or len(approaches) == 1
            )

        coordinate_system = (
            elements[0].coordinate_system if elements else "normalized_image"
        )
        lanes = [item for item in elements if item.kind == "lane_polygon"]
        gates = [item for item in elements if item.kind == "gate"]
        zones = [
            item
            for item in elements
            if item.kind
            in {
                "entry_zone",
                "exit_zone",
                "junction_zone",
                "exclusion_zone",
            }
        ]
        approach_rows: list[dict[str, object]] = []
        for index, approach in enumerate(approaches):
            entry = next(
                item
                for item in zones
                if item.kind == "entry_zone"
                and belongs(item, approach.element_id)
            )
            exits = [
                item.element_id
                for item in zones
                if item.kind == "exit_zone"
                and belongs(item, approach.element_id)
            ]
            direction = next(
                (
                    item
                    for item in elements
                    if item.kind == "direction_vector"
                    and belongs(item, approach.element_id)
                ),
                None,
            )
            vector = [0.0, 1.0]
            if direction is not None and len(direction.coordinates) >= 2:
                x1, y1 = direction.coordinates[0]
                x2, y2 = direction.coordinates[-1]
                vector = [x2 - x1, y2 - y1]
            approach_rows.append(
                {
                    "id": approach.element_id,
                    "entry_zone": entry.element_id,
                    "exit_zones": exits,
                    "polygon": approach.coordinates,
                    "priority": index,
                    "toward_junction_vector": vector,
                }
            )
        lane_rows = [
            {
                "id": lane.element_id,
                "approach_id": next(
                    item.element_id
                    for item in approaches
                    if belongs(lane, item.element_id)
                ),
                "polygon": lane.coordinates,
                "priority": index,
            }
            for index, lane in enumerate(lanes)
        ]
        gate_rows: list[dict[str, object]] = []
        for gate in gates:
            approach_id = next(
                item.element_id
                for item in approaches
                if belongs(gate, item.element_id)
            )
            lane_ids = [
                lane.element_id
                for lane in lanes
                if belongs(lane, approach_id)
            ]
            gate_rows.append(
                {
                    "id": gate.element_id,
                    "approach_id": approach_id,
                    "lane_ids": lane_ids,
                    "p1": gate.coordinates[0],
                    "p2": gate.coordinates[1],
                    "allowed_direction": "toward_junction",
                    "proximity_buffer_px": 8.0,
                }
            )
        zone_rows: list[dict[str, object]] = []
        type_by_kind = {
            "entry_zone": "entry",
            "exit_zone": "exit",
            "junction_zone": "junction",
            "exclusion_zone": "exclusion",
        }
        for zone in zones:
            zone_approach_id: str | None = next(
                (
                    item.element_id
                    for item in approaches
                    if belongs(zone, item.element_id)
                ),
                None,
            )
            row: dict[str, object] = {
                "id": zone.element_id,
                "zone_type": type_by_kind[zone.kind],
                "polygon": zone.coordinates,
            }
            if zone.kind in {"entry_zone", "exit_zone"}:
                row["approach_id"] = zone_approach_id
            zone_rows.append(row)
        frame_source = next(
            (
                item
                for item in self.store.list_sources(project_id)
                if item.source_id == scene.reference_frame_source_id
            ),
            None,
        )
        parent_source_id = (
            str(frame_source.metadata.get("parent_source_id"))
            if frame_source is not None
            and frame_source.metadata.get("parent_source_id")
            else None
        )
        parent_source = next(
            (
                item
                for item in self.store.list_sources(project_id)
                if item.source_id == parent_source_id
            ),
            None,
        )
        frame_index_value = (
            frame_source.metadata.get("frame_index")
            if frame_source is not None
            else None
        )
        frame_index = (
            int(frame_index_value)
            if isinstance(frame_index_value, (str, int, float))
            and not isinstance(frame_index_value, bool)
            else None
        )
        return {
            "scene_id": scene.scene_id,
            "coordinate_system": coordinate_system,
            "calibration": {
                "status": "validated",
                "source_video_name": (
                    parent_source.original_filename if parent_source else None
                ),
                "source_video_sha256": (
                    parent_source.sha256 if parent_source else None
                ),
                "source_frame_index": frame_index,
                "reference_image": (
                    frame_source.original_filename if frame_source else None
                ),
                "calibrated_by": "GUI user",
                "calibrated_at_utc": utc_now(),
                "notes": [
                    "Explicitly validated from GUI camera geometry.",
                    "Camera coordinates are not engineering metres.",
                ],
            },
            "geometry": {"boundary_tolerance_px": 1.0},
            "trajectory": {
                "history_length": 30,
                "direction_window": 8,
                "maximum_gap_frames": 30,
                "minimum_displacement_px": 3.0,
                "direction_cosine_threshold": 0.5,
            },
            "approaches": approach_rows,
            "lanes": lane_rows,
            "gates": gate_rows,
            "zones": zone_rows,
        }

    def stage6_statistics(
        self, project_id: str, run_id: str
    ) -> list[dict[str, object]]:
        path = (
            self.store.run_directory(project_id, run_id)
            / "aggregate_statistics.parquet"
        )
        if not path.is_file():
            raise FileNotFoundError("aggregate_statistics.parquet")
        return [
            {str(key): value for key, value in row.items()}
            for row in pq.read_table(path).to_pylist()
        ]

    def import_preview(
        self,
        project_id: str,
        scenario_id: str,
        source_id: str,
        source_type: SourceType,
        commit: bool,
    ) -> tuple[ImportPreview, bool]:
        path = self.store.source_path(project_id, source_id)
        preview = (
            CsvDemandImporter().preview(path)
            if source_type == SourceType.CSV
            else Seaa3842ExcelImporter().preview(path)
        )
        if commit:
            current = self.store.read_demand(project_id, scenario_id)
            self.store.write_demand(
                project_id,
                scenario_id,
                current.model_copy(
                    update={
                        "rows": list(preview.rows),
                        "source_references": [source_id],
                        "warnings": list(preview.warnings),
                    }
                ),
            )
        return preview, commit

    def import_stage6(
        self, project_id: str, scenario_id: str, run_id: str
    ) -> DemandDataset:
        directory = self.store.run_directory(project_id, run_id)
        movement_path = directory / "movement_demand.parquet"
        pcu_path = directory / "pcu_demand.parquet"
        if not movement_path.is_file() or not pcu_path.is_file():
            raise FileNotFoundError("Stage 6 movement and PCU artifacts are required.")
        movement_rows = pq.read_table(movement_path).to_pylist()
        pcu_rows = pq.read_table(pcu_path).to_pylist()
        factor_by_key: dict[tuple[int, int, str, str], tuple[float, float]] = {}
        for row in pcu_rows:
            movement_id = row["movement_definition_id"]
            interval_duration = row["interval_duration_s"]
            interval_index = row["interval_index"]
            if (
                row["grouping_type"] != "movement"
                or movement_id is None
                or interval_duration is None
                or interval_index is None
                or row["excluded_from_pcu"]
            ):
                continue
            factor = row["pcu_factor"]
            rate = row["equivalent_flow_rate_pcu_h"]
            if factor is not None and rate is not None:
                factor_by_key[
                    (
                        int(interval_duration),
                        int(interval_index),
                        str(movement_id),
                        str(row["vehicle_class"]),
                    )
                ] = (float(factor), float(rate))
        demand_rows: list[DemandRow] = []
        for row in movement_rows:
            movement_id = row["movement_definition_id"]
            if movement_id is None or row["movement_status_scope"] != "complete":
                continue
            key = (
                int(row["interval_duration_s"]),
                int(row["interval_index"]),
                str(movement_id),
                str(row["vehicle_class"]),
            )
            pcu = factor_by_key.get(key)
            if pcu is None:
                continue
            demand_rows.append(
                DemandRow(
                    row_id=f"d-{uuid4().hex[:12]}",
                    approach=str(row["origin_approach_id"] or row["origin_zone_id"]),
                    movement=str(movement_id),
                    origin=str(row["origin_zone_id"] or row["origin_approach_id"]),
                    destination=str(
                        row["destination_zone_id"] or row["destination_approach_id"]
                    ),
                    vehicle_class=str(row["vehicle_class"]),
                    vehicle_count=float(row["observed_count"]),
                    interval_index=int(row["interval_index"]),
                    interval_start_s=float(row["interval_start_s"]),
                    interval_duration_s=float(row["interval_duration_s"]),
                    vehicles_per_h=float(row["equivalent_flow_rate_veh_h"] or 0),
                    pcu_factor=pcu[0],
                    pcu_per_h=pcu[1],
                    source=DemandSource.VIDEO_STAGE6,
                    provenance=ProvenanceCategory.OBSERVED,
                )
            )
        current = self.store.read_demand(project_id, scenario_id)
        return self.store.write_demand(
            project_id,
            scenario_id,
            current.model_copy(
                update={
                    "rows": demand_rows,
                    "source_references": [run_id],
                    "warnings": (
                        []
                        if demand_rows
                        else ["Stage 6 contained no importable complete movement demand."]
                    ),
                }
            ),
        )

    def assess(self, project_id: str, scenario_id: str) -> tuple[str, str, JunctionAssessment]:
        payload = self.store.read_engineering_optional(project_id, scenario_id)
        if payload is None:
            raise ValueError("Engineering configuration has not been saved.")
        configuration = EngineeringAssessmentConfiguration.model_validate(payload)
        demand = self._junction_demand(
            self.store.read_demand(project_id, scenario_id), configuration
        )
        geometry, signal_plan, assumptions = build_method_inputs(configuration)
        assessment = SEAA3842PreTimedSignalMethod().assess(
            demand, geometry, signal_plan, assumptions
        )
        checksum = engineering_configuration_sha256(configuration)
        run_id = validate_identifier(f"eng-{uuid4().hex[:16]}", "run ID")
        run_dir = self.store.run_directory(project_id, run_id)
        run_dir.mkdir()
        publish_text(
            run_dir / "assessment.json",
            assessment.model_dump_json(indent=2) + "\n",
        )
        publish_text(
            run_dir / "engineering.yaml",
            yaml.safe_dump(configuration.model_dump(mode="json"), sort_keys=False),
        )
        write_timing_diagram(run_dir, assessment.timing_plan)
        manifest = {
            "run_id": run_id,
            "pipeline_stage_reached": "junction_engineering_assessment",
            "created_at_utc": utc_now(),
            "configuration_sha256": checksum,
            "engineering_schema_version": "2.0.0",
            "design_status": "preliminary_not_certified",
            "stage_8a_validation_status": "pending",
            "warning_count": len(assessment.warnings),
        }
        publish_text(
            run_dir / "assessment_manifest.json",
            json.dumps(manifest, indent=2, allow_nan=False) + "\n",
        )
        self.store.record_assessment(
            project_id,
            scenario_id,
            run_id,
            checksum,
            len(assessment.warnings),
        )
        return run_id, checksum, assessment

    def get_assessment(
        self, project_id: str, scenario_id: str
    ) -> tuple[str, str, bool, JunctionAssessment]:
        scenario = self.store.read_scenario(project_id, scenario_id)
        if scenario.assessment_run_id is None:
            raise FileNotFoundError("No assessment has been run for this scenario.")
        run_dir = self.store.run_directory(project_id, scenario.assessment_run_id)
        with (run_dir / "assessment.json").open(encoding="utf-8") as stream:
            assessment = JunctionAssessment.model_validate(json.load(stream))
        return (
            scenario.assessment_run_id,
            scenario.assessment_configuration_sha256 or "",
            scenario.assessment_out_of_date,
            assessment,
        )

    def compare(
        self, project_id: str, scenario_ids: list[str]
    ) -> tuple[list[dict[str, object]], dict[str, dict[str, float | None]]]:
        metrics: list[dict[str, object]] = []
        for scenario_id in scenario_ids:
            scenario = self.store.read_scenario(project_id, scenario_id)
            _, _, _, assessment = self.get_assessment(project_id, scenario_id)
            metrics.append(
                {
                    "scenario_id": scenario_id,
                    "scenario_name": scenario.scenario_name,
                    "vehicle_demand": assessment.demand.total_demand_veh_h,
                    "pcu_demand": assessment.demand.total_demand_pcu_h,
                    "sum_critical_flow_ratios": assessment.sum_critical_flow_ratios,
                    "total_lost_time_s": assessment.lost_time.total_lost_time_s,
                    "reserve_capacity_percent": (
                        assessment.reserve_capacity.reserve_capacity_percent
                    ),
                    "optimum_cycle_s": assessment.cycle_selection.optimum_cycle.value_s,
                    "selected_cycle_s": assessment.cycle_selection.selected_cycle_s,
                    "maximum_degree_of_saturation": (
                        assessment.maximum_degree_of_saturation
                    ),
                    "controlling_lane_group_id": (
                        assessment.controlling_lane_group_id
                    ),
                    "warning_count": len(assessment.warnings),
                    "unresolved_demand_pcu_h": (
                        assessment.demand.unresolved_demand_pcu_h
                    ),
                    "pedestrian_assessment_status": (
                        "assessed"
                        if not any(
                            item.code == "pedestrian_assessment_missing"
                            for item in assessment.warnings
                        )
                        else "not_assessed"
                    ),
                }
            )
        baseline = metrics[0]
        numeric_keys = (
            "vehicle_demand",
            "pcu_demand",
            "sum_critical_flow_ratios",
            "total_lost_time_s",
            "reserve_capacity_percent",
            "optimum_cycle_s",
            "selected_cycle_s",
            "maximum_degree_of_saturation",
            "warning_count",
            "unresolved_demand_pcu_h",
        )
        differences: dict[str, dict[str, float | None]] = {}
        for metric in metrics:
            row: dict[str, float | None] = {}
            for key in numeric_keys:
                current = metric[key]
                base = baseline[key]
                row[key] = (
                    float(current) - float(base)
                    if isinstance(current, (int, float))
                    and isinstance(base, (int, float))
                    else None
                )
            differences[str(metric["scenario_id"])] = row
        return metrics, differences

    def validation(self, project_id: str) -> ValidationSummary:
        detail = self.store.get_project(project_id)
        _, ready, scene_errors, scene_warnings = self.validate_scene(project_id)
        scenario = self.store.read_scenario(
            project_id, detail.project.active_scenario_id
        )
        demand = self.store.read_demand(project_id, scenario.scenario_id)
        warnings = [*scene_errors, *scene_warnings, *demand.warnings]
        if not demand.rows:
            warnings.append("No demand rows are configured.")
        return ValidationSummary(
            scene_status="validated" if ready else "draft",
            demand_status="configured" if demand.rows else "unavailable",
            engineering_status=(
                "preliminary"
                if scenario.assessment_run_id and not scenario.assessment_out_of_date
                else "out_of_date"
                if scenario.assessment_run_id
                else "unavailable"
            ),
            warning_count=len(warnings),
            warnings=warnings,
        )

    def report(
        self,
        project_id: str,
        scenario_id: str,
        formats: list[str],
    ) -> tuple[str, list[Path]]:
        detail = self.store.get_project(project_id)
        scenario = self.store.read_scenario(project_id, scenario_id)
        _, _, _, assessment = self.get_assessment(project_id, scenario_id)
        return EngineeringReportExporter().export(
            self.store.project_directory(project_id) / "exports",
            detail.project,
            scenario,
            assessment,
            formats,
            self.store.read_scene_optional(project_id),
        )

    def run_operation(
        self,
        operation: str,
        project_id: str,
        *,
        source_id: str | None = None,
        run_id: str | None = None,
        max_frames: int | None = None,
    ) -> dict[str, object]:
        project_dir = self.store.project_directory(project_id)
        output_root = project_dir / "runs"
        scenario_id = self.store.get_project(project_id).project.active_scenario_id
        engineering_path = (
            self.store.scenario_directory(project_id, scenario_id)
            / "engineering.yaml"
        )
        scene_path = project_dir / "scenes" / "canonical_scene.yaml"
        if operation == "analyze":
            if source_id is None:
                raise ValueError("Video analysis requires source_id.")
            if not scene_path.is_file():
                raise ValueError(
                    "Video analysis requires an analysis-ready canonical scene. "
                    "Save and validate camera geometry first."
                )
            result = InitializeRunService().analyze(
                video_path=self.store.source_path(project_id, source_id),
                scene_config_path=scene_path,
                cv_config_path=Path("configs/cv/example_cv.yaml"),
                engineering_config_path=Path(
                    "configs/engineering/example_engineering.yaml"
                ),
                aggregation_config_path=Path("configs/aggregation/default.yaml"),
                stage7_engineering_config_path=(
                    engineering_path if engineering_path.is_file() else None
                ),
                output_directory=output_root,
                max_frames=max_frames,
                generate_annotated_video=False,
            )
            return {
                "run_id": result.run_id,
                "stage": result.pipeline_stage_reached,
                "warning": (
                    "Video analysis invoked configured local perception; "
                    "no validation status was promoted automatically."
                ),
            }
        if run_id is None:
            raise ValueError(f"{operation} requires run_id.")
        parent = self.store.run_directory(project_id, run_id)
        if operation == "scene-reprocess":
            if not scene_path.is_file():
                raise ValueError("Scene reprocessing requires canonical scene geometry.")
            result_scene = SceneReprocessService().reprocess(
                parent, scene_path, output_root
            )
            return {
                "run_id": result_scene.derived_run_id,
                "stage": "scene_and_trajectory_processing",
            }
        if operation == "event-reprocess":
            if not scene_path.is_file():
                raise ValueError("Event reprocessing requires canonical scene geometry.")
            result_event = EventReprocessService().reprocess(
                parent, scene_path, output_root
            )
            return {
                "run_id": result_event.derived_run_id,
                "stage": "traffic_event_extraction",
            }
        if operation == "aggregate-reprocess":
            result_aggregation = AggregateReprocessService().reprocess(
                parent,
                Path("configs/aggregation/default.yaml"),
                output_root,
            )
            return {
                "run_id": result_aggregation.derived_run_id,
                "stage": "traffic_aggregation",
            }
        if operation == "engineering-reprocess":
            if not engineering_path.is_file():
                raise ValueError(
                    "Engineering reprocessing requires saved scenario configuration."
                )
            result_engineering = EngineeringReprocessService().reprocess(
                parent,
                engineering_path,
                output_root,
            )
            return {
                "run_id": result_engineering.derived_run_id,
                "stage": "junction_engineering_assessment",
            }
        raise ValueError(f"Unsupported run operation {operation!r}.")

    @staticmethod
    def _junction_demand(
        dataset: DemandDataset,
        configuration: EngineeringAssessmentConfiguration,
    ) -> JunctionDemand:
        if not dataset.rows:
            raise ValueError("At least one demand row is required.")
        interval_keys = sorted(
            {
                (
                    row.interval_index,
                    row.interval_start_s,
                    row.interval_duration_s,
                )
                for row in dataset.rows
            }
        )
        selection = configuration.design_period.selection_method
        if selection == "explicitly_selected_interval":
            expected = configuration.design_period.selected_interval_start_s
            assert expected is not None
            selected_key = next(
                (
                    key
                    for key in interval_keys
                    if math.isclose(key[1], float(expected))
                ),
                None,
            )
            if selected_key is None:
                raise ValueError("Configured explicit interval is absent from demand.")
        elif selection == "peak_complete_interval":
            totals = {
                key: math.fsum(
                    float(row.pcu_per_h or 0)
                    for row in dataset.rows
                    if (
                        row.interval_index,
                        row.interval_start_s,
                        row.interval_duration_s,
                    )
                    == key
                )
                for key in interval_keys
            }
            selected_key = sorted(totals, key=lambda key: (-totals[key], key[1]))[0]
        else:
            selected_key = interval_keys[0]
        selected_rows = [
            row
            for row in dataset.rows
            if (
                row.interval_index,
                row.interval_start_s,
                row.interval_duration_s,
            )
            == selected_key
        ]
        grouped: defaultdict[str, list[DemandRow]] = defaultdict(list)
        for row in selected_rows:
            grouped[row.movement].append(row)
        movements: list[DesignDemand] = []
        for movement_id, rows in sorted(grouped.items()):
            first = rows[0]
            movement_type = next(
                (
                    candidate
                    for candidate in ("left", "through", "right", "u_turn")
                    if candidate in movement_id.lower()
                ),
                first.movement,
            )
            movements.append(
                DesignDemand(
                    source_run_id=f"manual-{dataset.scenario_id}",
                    interval_duration_s=int(selected_key[2]),
                    interval_index=int(selected_key[0]),
                    interval_start_s=selected_key[1],
                    interval_end_s=selected_key[1] + selected_key[2],
                    selection_method=selection,
                    movement_definition_id=movement_id,
                    movement_type=movement_type,
                    vehicle_count=math.fsum(row.vehicle_count for row in rows),
                    demand_veh_h=math.fsum(float(row.vehicles_per_h or 0) for row in rows),
                    pcu_demand=math.fsum(
                        row.vehicle_count * row.pcu_factor for row in rows
                    ),
                    demand_rate_pcu_h=math.fsum(
                        float(row.pcu_per_h or 0) for row in rows
                    ),
                    source_artifact="project_scenario_demand.yaml",
                    source_grouping_keys=[
                        "movement",
                        "vehicle_class",
                        "interval",
                    ],
                    provenance=ProvenanceCategory.MANUALLY_ENTERED,
                )
            )
        return JunctionDemand(
            source_run_id=f"manual-{dataset.scenario_id}",
            interval_duration_s=int(selected_key[2]),
            interval_index=int(selected_key[0]),
            interval_start_s=selected_key[1],
            interval_end_s=selected_key[1] + selected_key[2],
            selection_method=selection,
            selection_rationale="Backend-selected project demand interval.",
            movements=movements,
            total_demand_veh_h=math.fsum(item.demand_veh_h for item in movements),
            total_demand_pcu_h=math.fsum(
                item.demand_rate_pcu_h for item in movements
            ),
        )


__all__ = ["MAX_UPLOAD_BYTES", "WorkbenchService"]
