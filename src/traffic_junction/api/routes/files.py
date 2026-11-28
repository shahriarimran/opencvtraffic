"""Contained source upload, listing, and download routes."""

from pathlib import Path

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import FileResponse

from traffic_junction.api.dependencies import get_workbench
from traffic_junction.api.services.workbench import WorkbenchService
from traffic_junction.projects.models import SourceRecord, SourceType

router = APIRouter(prefix="/projects/{project_id}", tags=["sources"])


def _upload(
    project_id: str,
    upload: UploadFile,
    source_type: SourceType,
    service: WorkbenchService,
) -> SourceRecord:
    filename = Path(upload.filename or "").name
    if not filename:
        raise ValueError("Uploaded file requires a filename.")
    return service.store_upload(
        project_id,
        source_type,
        filename,
        upload.content_type or "application/octet-stream",
        upload.file,
    )


@router.post("/videos", response_model=SourceRecord)
def upload_video(
    project_id: str,
    file: UploadFile = File(...),
    service: WorkbenchService = Depends(get_workbench),
) -> SourceRecord:
    return _upload(project_id, file, SourceType.VIDEO, service)


@router.post("/spreadsheets", response_model=SourceRecord)
def upload_spreadsheet(
    project_id: str,
    file: UploadFile = File(...),
    service: WorkbenchService = Depends(get_workbench),
) -> SourceRecord:
    return _upload(project_id, file, SourceType.EXCEL, service)


@router.post("/csv", response_model=SourceRecord)
def upload_csv(
    project_id: str,
    file: UploadFile = File(...),
    service: WorkbenchService = Depends(get_workbench),
) -> SourceRecord:
    return _upload(project_id, file, SourceType.CSV, service)


@router.get("/sources", response_model=list[SourceRecord])
def list_sources(
    project_id: str,
    service: WorkbenchService = Depends(get_workbench),
) -> list[SourceRecord]:
    return service.store.list_sources(project_id)


@router.get("/sources/{source_id}/content")
def source_content(
    project_id: str,
    source_id: str,
    service: WorkbenchService = Depends(get_workbench),
) -> FileResponse:
    source = next(
        (
            item
            for item in service.store.list_sources(project_id)
            if item.source_id == source_id
        ),
        None,
    )
    if source is None:
        raise FileNotFoundError(source_id)
    if source.media_type == "image/png":
        path = (
            service.store.project_directory(project_id)
            / "sources"
            / "frames"
            / source.stored_filename
        )
    else:
        path = service.store.source_path(project_id, source_id)
    return FileResponse(path, media_type=source.media_type, filename=source.original_filename)


__all__ = ["router"]
