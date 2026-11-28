"""Project persistence, import, jobs, and corrected timing contracts."""

from __future__ import annotations

import csv
import time
from pathlib import Path

import pytest
from openpyxl import Workbook

from traffic_junction.api.jobs import LocalJobManager
from traffic_junction.engineering.models import PhaseTimingResult
from traffic_junction.projects.imports import CsvDemandImporter, Seaa3842ExcelImporter
from traffic_junction.projects.models import (
    DrivingSide,
    ProjectCreate,
    RoadwayContext,
)
from traffic_junction.projects.storage import ProjectStore, validate_identifier


def project_request() -> ProjectCreate:
    return ProjectCreate(
        project_name="Manual four leg",
        junction_name="Test Junction",
        driving_side=DrivingSide.LEFT,
        roadway_context=RoadwayContext.URBAN,
    )


def test_project_crud_duplication_atomicity_and_safe_identifiers(
    tmp_path: Path,
) -> None:
    store = ProjectStore(tmp_path / "projects")
    created = store.create_project(project_request())
    project_id = created.project.project_id
    scenario_id = created.project.active_scenario_id
    assert store.get_project(project_id).project.project_name == "Manual four leg"
    duplicate = store.duplicate_scenario(project_id, scenario_id, "Alternative")
    assert duplicate.parent_scenario_id == scenario_id
    assert len(store.list_scenarios(project_id)) == 2
    duplicated_project = store.duplicate_project(project_id)
    assert duplicated_project.project.project_id != project_id
    assert not list((tmp_path / "projects").rglob("*.tmp"))
    with pytest.raises(ValueError, match="Invalid project ID"):
        store.get_project("../escape")
    with pytest.raises(ValueError):
        validate_identifier("UPPER")
    trashed = store.delete_project(duplicated_project.project.project_id)
    assert trashed.is_dir()
    assert ".trash" in trashed.parts


def _write_csv(path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=[
                "approach",
                "movement",
                "origin",
                "destination",
                "vehicle_class",
                "vehicle_count",
                "interval_duration_s",
                "pcu_factor",
            ],
        )
        writer.writeheader()
        writer.writerow(
            {
                "approach": "north",
                "movement": "north_through",
                "origin": "north",
                "destination": "south",
                "vehicle_class": "car",
                "vehicle_count": 100,
                "interval_duration_s": 900,
                "pcu_factor": 1,
            }
        )


def test_versioned_csv_and_excel_preview(tmp_path: Path) -> None:
    csv_path = tmp_path / "demand.csv"
    _write_csv(csv_path)
    csv_preview = CsvDemandImporter().preview(csv_path)
    assert csv_preview.adapter_id == "canonical_csv_headers_v1"
    assert csv_preview.rows[0].vehicles_per_h == 400
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "Demand"
    sheet.append(
        [
            "approach",
            "movement",
            "origin",
            "destination",
            "vehicle_class",
            "vehicle_count",
            "interval_duration_s",
            "pcu_factor",
        ]
    )
    sheet.append(["east", "east_through", "east", "west", "bus", 10, 900, 2.5])
    excel_path = tmp_path / "demand.xlsx"
    workbook.save(excel_path)
    workbook.close()
    excel_preview = Seaa3842ExcelImporter().preview(excel_path)
    assert excel_preview.adapter_id == "seaa3842_header_mapping_v1"
    assert excel_preview.sheet_name == "Demand"
    assert excel_preview.rows[0].pcu_per_h == 100


def test_job_lifecycle_and_cancellation(tmp_path: Path) -> None:
    manager = LocalJobManager(tmp_path / "jobs", max_workers=1)
    try:
        succeeded = manager.submit("test", lambda: {"value": 42})
        for _ in range(100):
            state = manager.get(succeeded.job_id)
            if state.status == "succeeded":
                break
            time.sleep(0.01)
        assert state.status == "succeeded"
        assert state.result == {"value": 42}
        gate = manager.submit("queued", lambda: {"late": True})
        cancelled = manager.cancel(gate.job_id)
        assert cancelled.status in {"cancelled", "succeeded"}
    finally:
        manager.shutdown()


def test_old_actual_green_deserializes_to_corrected_field() -> None:
    timing = PhaseTimingResult.model_validate(
        {
            "scenario_id": "scenario",
            "phase_id": "phase_1",
            "phase_order": 1,
            "effective_green_s": 10,
            "actual_green_s": 14,
            "displayed_green_s": 9,
            "amber_s": 3,
            "all_red_s": 2,
            "intergreen_s": 5,
            "startup_lost_time_s": 2,
            "effective_red_s": 20,
            "conversion_policy": "legacy_read_only",
        }
    )
    assert timing.actual_phase_allocation_s == 14
    assert "actual_green_s" not in timing.model_dump()
