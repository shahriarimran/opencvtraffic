"""Immutable analysis/replay run submission and inspection."""

import json
from pathlib import Path

from fastapi import APIRouter, Depends, Query

from traffic_junction.api.dependencies import get_job_manager, get_workbench
from traffic_junction.api.jobs import LocalJobManager
from traffic_junction.api.schemas import JobResponse, RunRequest, RunSummary
from traffic_junction.api.services.workbench import WorkbenchService

router = APIRouter(prefix="/projects/{project_id}/runs", tags=["runs"])


def _submit(
    operation: str,
    project_id: str,
    request: RunRequest,
    service: WorkbenchService,
    jobs: LocalJobManager,
) -> JobResponse:
    return jobs.submit(
        operation,
        lambda: service.run_operation(
            operation,
            project_id,
            source_id=request.source_id,
            run_id=request.run_id,
            max_frames=request.max_frames,
        ),
        project_id,
    )


@router.post("/analyze", response_model=JobResponse)
def analyze(
    project_id: str,
    request: RunRequest,
    service: WorkbenchService = Depends(get_workbench),
    jobs: LocalJobManager = Depends(get_job_manager),
) -> JobResponse:
    return _submit("analyze", project_id, request, service, jobs)


@router.post("/scene-reprocess", response_model=JobResponse)
def scene_reprocess(
    project_id: str,
    request: RunRequest,
    service: WorkbenchService = Depends(get_workbench),
    jobs: LocalJobManager = Depends(get_job_manager),
) -> JobResponse:
    return _submit("scene-reprocess", project_id, request, service, jobs)


@router.post("/event-reprocess", response_model=JobResponse)
def event_reprocess(
    project_id: str,
    request: RunRequest,
    service: WorkbenchService = Depends(get_workbench),
    jobs: LocalJobManager = Depends(get_job_manager),
) -> JobResponse:
    return _submit("event-reprocess", project_id, request, service, jobs)


@router.post("/aggregate-reprocess", response_model=JobResponse)
def aggregate_reprocess(
    project_id: str,
    request: RunRequest,
    service: WorkbenchService = Depends(get_workbench),
    jobs: LocalJobManager = Depends(get_job_manager),
) -> JobResponse:
    return _submit("aggregate-reprocess", project_id, request, service, jobs)


@router.post("/engineering-reprocess", response_model=JobResponse)
def engineering_reprocess(
    project_id: str,
    request: RunRequest,
    service: WorkbenchService = Depends(get_workbench),
    jobs: LocalJobManager = Depends(get_job_manager),
) -> JobResponse:
    return _submit("engineering-reprocess", project_id, request, service, jobs)


def _run_summary(path: Path) -> RunSummary:
    manifests = sorted(path.glob("*manifest.json"))
    payload: dict[str, object] = {}
    if manifests:
        with manifests[-1].open(encoding="utf-8") as stream:
            loaded = json.load(stream)
        if isinstance(loaded, dict):
            payload = loaded
    stage = str(
        payload.get("pipeline_stage_reached")
        or (
            "junction_engineering_assessment"
            if (path / "assessment.json").is_file()
            else "unknown"
        )
    )
    warnings_value = payload.get("warnings", [])
    warnings = (
        [str(item) for item in warnings_value]
        if isinstance(warnings_value, list)
        else []
    )
    return RunSummary(
        run_id=path.name,
        stage=stage,
        status=str(payload.get("status") or "complete"),
        created_at_utc=(
            str(payload["created_at_utc"])
            if payload.get("created_at_utc") is not None
            else None
        ),
        warnings=warnings,
    )


@router.get("", response_model=list[RunSummary])
def list_runs(
    project_id: str,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    service: WorkbenchService = Depends(get_workbench),
) -> list[RunSummary]:
    root = service.store.project_directory(project_id) / "runs"
    paths = sorted(
        (item for item in root.iterdir() if item.is_dir()),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    return [_run_summary(path) for path in paths[offset : offset + limit]]


@router.get("/{run_id}", response_model=RunSummary)
def get_run(
    project_id: str,
    run_id: str,
    service: WorkbenchService = Depends(get_workbench),
) -> RunSummary:
    path = service.store.run_directory(project_id, run_id)
    if not path.is_dir():
        raise FileNotFoundError(run_id)
    return _run_summary(path)


@router.get("/{run_id}/statistics", response_model=list[dict[str, object]])
def get_run_statistics(
    project_id: str,
    run_id: str,
    service: WorkbenchService = Depends(get_workbench),
) -> list[dict[str, object]]:
    return service.stage6_statistics(project_id, run_id)


__all__ = ["router"]
