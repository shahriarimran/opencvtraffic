"""Operational API, project workflow, imports, reports, and static GUI tests."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from pathlib import Path

import cv2
import numpy as np
import pytest
import yaml
from fastapi.testclient import TestClient

from traffic_junction.api.app import create_app
from traffic_junction.api.dependencies import (
    get_job_manager,
    get_project_store,
    get_workbench,
)
from traffic_junction.api.jobs import LocalJobManager
from traffic_junction.api.services.workbench import WorkbenchService
from traffic_junction.projects.storage import ProjectStore

ROOT = Path(__file__).parents[2]


@pytest.fixture
def api_client(tmp_path: Path) -> Iterator[TestClient]:
    store = ProjectStore(tmp_path / "projects")
    manager = LocalJobManager(tmp_path / "jobs", max_workers=1)
    app = create_app(frontend_directory=tmp_path / "missing")
    app.dependency_overrides[get_project_store] = lambda: store
    app.dependency_overrides[get_workbench] = lambda: WorkbenchService(store)
    app.dependency_overrides[get_job_manager] = lambda: manager
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    manager.shutdown()


def _create_project(client: TestClient) -> tuple[str, str]:
    response = client.post(
        "/api/v1/projects",
        json={
            "project_name": "Four-leg API demo",
            "junction_name": "API Junction",
            "description": "Operational manual workflow",
            "analyst": "Test analyst",
            "driving_side": "left",
            "roadway_context": "urban",
            "methodology": "seaa3842_pretimed",
            "source_type": "manual",
            "junction_type": "four_leg_signalized",
            "initial_scenario_name": "Base",
        },
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    return payload["project"]["project_id"], payload["project"]["active_scenario_id"]


def _demand(scenario_id: str) -> dict[str, object]:
    movements = (
        ("north_approach", "north_to_south", "north", "south", 100),
        ("south_approach", "south_to_north", "south", "north", 90),
        ("east_approach", "east_to_west", "east", "west", 80),
        ("west_approach", "west_to_east", "west", "east", 70),
    )
    return {
        "demand_schema_version": "1.0.0",
        "scenario_id": scenario_id,
        "revision": 1,
        "updated_at_utc": "2026-07-26T00:00:00Z",
        "source_references": [],
        "warnings": [],
        "rows": [
            {
                "row_id": f"row-{index}",
                "approach": approach,
                "lane_group": None,
                "movement": movement,
                "origin": origin,
                "destination": destination,
                "vehicle_class": "car",
                "vehicle_count": count,
                "interval_index": 0,
                "interval_start_s": 0,
                "interval_duration_s": 900,
                "vehicles_per_h": None,
                "pcu_factor": 1,
                "pcu_per_h": None,
                "source": "manual",
                "confidence": None,
                "correction_note": "",
                "provenance": "manually_entered",
            }
            for index, (approach, movement, origin, destination, count) in enumerate(
                movements
            )
        ],
    }


def _engineering(scenario_id: str) -> dict[str, object]:
    loaded = yaml.safe_load(
        (ROOT / "configs" / "engineering" / "seaa3842_pretimed.yaml").read_text(
            encoding="utf-8"
        )
    )
    assert isinstance(loaded, dict)
    loaded["scenario"]["scenario_id"] = scenario_id
    loaded["scenario"]["description"] = "API four-leg manual demonstration"
    return loaded


def test_health_version_openapi_and_structured_errors(api_client: TestClient) -> None:
    assert api_client.get("/api/v1/health").json() == {
        "status": "ok",
        "api_version": "v1",
    }
    version = api_client.get("/api/v1/version").json()
    assert version["software_version"] == "0.2.0a2"
    assert version["engineering_schema_version"] == "2.0.0"
    openapi = api_client.get("/api/v1/openapi.json")
    assert openapi.status_code == 200
    assert "/api/v1/projects" in openapi.json()["paths"]
    error = api_client.get("/api/v1/projects/../escape")
    assert error.status_code in {404, 400}
    missing = api_client.get("/api/v1/projects/missing")
    assert missing.status_code == 404
    detail = missing.json()["error"]
    assert set(detail) == {
        "code",
        "title",
        "message",
        "field_path",
        "severity",
        "remediation",
        "correlation_id",
    }


def test_manual_project_assessment_comparison_and_reports(
    api_client: TestClient,
) -> None:
    project_id, scenario_id = _create_project(api_client)
    listed = api_client.get("/api/v1/projects").json()
    assert listed["items"][0]["project_id"] == project_id
    updated = api_client.patch(
        f"/api/v1/projects/{project_id}",
        json={"description": "Updated atomically"},
    )
    assert updated.status_code == 200
    saved_demand = api_client.put(
        f"/api/v1/projects/{project_id}/scenarios/{scenario_id}/demand",
        json=_demand(scenario_id),
    )
    assert saved_demand.status_code == 200, saved_demand.text
    assert saved_demand.json()["rows"][0]["vehicles_per_h"] == 400
    validation = api_client.post(
        f"/api/v1/projects/{project_id}/scenarios/{scenario_id}/demand/validate"
    )
    assert validation.json()["valid"] is True
    engineering = api_client.put(
        f"/api/v1/projects/{project_id}/scenarios/{scenario_id}/engineering",
        json=_engineering(scenario_id),
    )
    assert engineering.status_code == 200, engineering.text
    assessment = api_client.post(
        f"/api/v1/projects/{project_id}/scenarios/{scenario_id}/assess"
    )
    assert assessment.status_code == 200, assessment.text
    body = assessment.json()
    assert body["mathematical_validation_status"] == "pending_stage_8a"
    plan = body["assessment"]["timing_plan"]
    assert plan["effective_green_reconciled"] is True
    assert plan["controller_cycle_reconciled"] is True
    assert all(
        "actual_phase_allocation_s" in item
        and "effective_green_s" in item
        and "displayed_green_s" in item
        for item in body["assessment"]["phase_timings"]
    )
    duplicated = api_client.post(
        f"/api/v1/projects/{project_id}/scenarios/{scenario_id}/duplicate",
        json={"scenario_name": "Growth alternative"},
    )
    assert duplicated.status_code == 200
    duplicate_id = duplicated.json()["scenario_id"]
    duplicate_assessment = api_client.post(
        f"/api/v1/projects/{project_id}/scenarios/{duplicate_id}/assess"
    )
    assert duplicate_assessment.status_code == 200
    comparison = api_client.post(
        f"/api/v1/projects/{project_id}/scenarios/compare",
        json={"scenario_ids": [scenario_id, duplicate_id]},
    )
    assert comparison.status_code == 200
    assert comparison.json()["decision"] is None
    report = api_client.post(
        f"/api/v1/projects/{project_id}/scenarios/{scenario_id}/reports",
        json={"formats": ["html", "json", "yaml", "csv", "xlsx", "png"]},
    )
    assert report.status_code == 200, report.text
    assert len(report.json()["files"]) == 6
    html_url = next(
        path for path in report.json()["files"] if path.endswith(".html")
    )
    exported = api_client.get(html_url)
    assert exported.status_code == 200
    assert "Preliminary" in exported.text
    assert "GN actual allocation" in exported.text


def test_csv_upload_preview_commit_and_path_safety(
    api_client: TestClient,
) -> None:
    project_id, scenario_id = _create_project(api_client)
    content = (
        b"approach,movement,origin,destination,vehicle_class,vehicle_count,"
        b"interval_duration_s,pcu_factor\n"
        b"north,north_to_south,north,south,car,25,900,1\n"
    )
    uploaded = api_client.post(
        f"/api/v1/projects/{project_id}/csv",
        files={"file": ("../../demand.csv", content, "text/csv")},
    )
    assert uploaded.status_code == 200, uploaded.text
    source_id = uploaded.json()["source_id"]
    assert uploaded.json()["original_filename"] == "demand.csv"
    preview = api_client.post(
        f"/api/v1/projects/{project_id}/scenarios/{scenario_id}/demand/import-csv",
        json={"source_id": source_id, "commit": False},
    )
    assert preview.status_code == 200
    assert preview.json()["committed"] is False
    committed = api_client.post(
        f"/api/v1/projects/{project_id}/scenarios/{scenario_id}/demand/import-csv",
        json={"source_id": source_id, "commit": True},
    )
    assert committed.json()["committed"] is True
    assert (
        api_client.get(
            f"/api/v1/projects/{project_id}/scenarios/{scenario_id}/demand"
        ).json()["rows"][0]["vehicle_count"]
        == 25
    )
    rejected = api_client.post(
        f"/api/v1/projects/{project_id}/videos",
        files={"file": ("payload.exe", b"MZ", "application/octet-stream")},
    )
    assert rejected.status_code == 400


def _write_video(path: Path) -> None:
    writer = cv2.VideoWriter(
        str(path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        5.0,
        (64, 48),
    )
    assert writer.isOpened()
    for index in range(3):
        frame = np.full((48, 64, 3), 30 + index * 20, dtype=np.uint8)
        writer.write(frame)
    writer.release()


def test_video_upload_and_reference_frame_without_inference(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id, _ = _create_project(api_client)
    video = tmp_path / "tiny.mp4"
    _write_video(video)
    with video.open("rb") as stream:
        uploaded = api_client.post(
            f"/api/v1/projects/{project_id}/videos",
            files={"file": ("tiny.mp4", stream, "video/mp4")},
        )
    assert uploaded.status_code == 200
    frame = api_client.post(
        f"/api/v1/projects/{project_id}/scene/frame",
        json={"source_id": uploaded.json()["source_id"], "frame_index": 1},
    )
    assert frame.status_code == 200, frame.text
    assert frame.json()["media_type"] == "image/png"
    approach_id = "north-approach"
    geometry = [
        ("approach_polygon", [[4, 4], [60, 4], [60, 44], [4, 44]], {}),
        (
            "lane_polygon",
            [[10, 5], [30, 5], [30, 43], [10, 43]],
            {"approach_id": approach_id},
        ),
        (
            "entry_zone",
            [[10, 5], [30, 5], [30, 15], [10, 15]],
            {"approach_id": approach_id},
        ),
        ("junction_zone", [[10, 16], [50, 16], [50, 32], [10, 32]], {}),
        (
            "exit_zone",
            [[10, 33], [30, 33], [30, 43], [10, 43]],
            {"approach_id": approach_id},
        ),
        ("gate", [[10, 15], [30, 15]], {"approach_id": approach_id}),
    ]
    scene = api_client.put(
        f"/api/v1/projects/{project_id}/scene",
        json={
            "scene_document_schema_version": "1.0.0",
            "scene_id": "video-scene",
            "revision": 1,
            "status": "draft",
            "reference_frame_source_id": frame.json()["source_id"],
            "reference_frame_filename": frame.json()["original_filename"],
            "camera_geometry": [
                {
                    "element_id": (
                        approach_id if kind == "approach_polygon" else f"north-{kind}"
                    ),
                    "kind": kind,
                    "label": kind,
                    "coordinate_system": "pixel",
                    "coordinates": coordinates,
                    "properties": properties,
                }
                for kind, coordinates, properties in geometry
            ],
            "engineering_geometry": [
                {
                    "approach_id": approach_id,
                    "road_width_m": 7,
                    "lane_width_m": 3.5,
                    "inbound_lanes": 1,
                    "outbound_lanes": 1,
                }
            ],
            "validation_warnings": [],
            "updated_at_utc": "2026-07-26T00:00:00Z",
        },
    )
    assert scene.status_code == 200, scene.text
    validated = api_client.post(
        f"/api/v1/projects/{project_id}/scene/validate?promote=true"
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["analysis_ready"] is True
    assert api_client.get(f"/api/v1/projects/{project_id}/scene").json()["status"] == (
        "validated"
    )


def test_background_job_status(api_client: TestClient) -> None:
    project_id, _ = _create_project(api_client)
    submitted = api_client.post(
        f"/api/v1/projects/{project_id}/runs/analyze",
        json={},
    )
    assert submitted.status_code == 200
    job_id = submitted.json()["job_id"]
    for _ in range(100):
        job = api_client.get(f"/api/v1/jobs/{job_id}").json()
        if job["status"] in {"failed", "succeeded"}:
            break
        time.sleep(0.01)
    assert job["status"] == "failed"
    assert "source_id" in job["error"]


def test_static_frontend_serving_and_openapi_contract(tmp_path: Path) -> None:
    frontend = tmp_path / "dist"
    frontend.mkdir()
    (frontend / "index.html").write_text("<h1>GUI v1</h1>", encoding="utf-8")
    app = create_app(frontend)
    with TestClient(app) as client:
        assert "GUI v1" in client.get("/").text
    checked_in = json.loads(
        (ROOT / "apps" / "web" / "src" / "api" / "openapi.json").read_text(
            encoding="utf-8"
        )
    )
    assert checked_in == create_app(frontend_directory=tmp_path / "none").openapi()
