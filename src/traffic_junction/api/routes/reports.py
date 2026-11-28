"""Structured report generation and contained export serving."""

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse

from traffic_junction.api.dependencies import get_workbench
from traffic_junction.api.schemas import ReportRequest, ReportResponse
from traffic_junction.api.services.workbench import WorkbenchService

router = APIRouter(prefix="/projects/{project_id}", tags=["reports"])


@router.post(
    "/scenarios/{scenario_id}/reports",
    response_model=ReportResponse,
)
def generate_report(
    project_id: str,
    scenario_id: str,
    request: ReportRequest,
    service: WorkbenchService = Depends(get_workbench),
) -> ReportResponse:
    export_id, paths = service.report(project_id, scenario_id, list(request.formats))
    return ReportResponse(
        export_id=export_id,
        files=[
            f"/api/v1/projects/{project_id}/exports/{export_id}/{path.name}"
            for path in paths
        ],
        design_status="preliminary_not_certified",
    )


@router.get("/exports", response_model=list[str])
def list_exports(
    project_id: str,
    service: WorkbenchService = Depends(get_workbench),
) -> list[str]:
    root = service.store.project_directory(project_id) / "exports"
    return sorted(
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file()
    )


@router.get("/exports/{export_id}/{filename}")
def download_export(
    project_id: str,
    export_id: str,
    filename: str,
    service: WorkbenchService = Depends(get_workbench),
) -> FileResponse:
    if "/" in filename or "\\" in filename:
        raise ValueError("Invalid export filename.")
    root = service.store.project_directory(project_id) / "exports"
    path = (root / export_id / filename).resolve()
    if root.resolve() not in path.parents or not path.is_file():
        raise FileNotFoundError(filename)
    return FileResponse(path, filename=filename)


__all__ = ["router"]
