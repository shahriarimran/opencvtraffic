"""GUI scene document, reference-frame, validation, and preview routes."""

from fastapi import APIRouter, Depends, Query

from traffic_junction.api.dependencies import get_workbench
from traffic_junction.api.schemas import (
    FrameRequest,
    ScenePreviewResponse,
    SceneValidationResponse,
)
from traffic_junction.api.services.workbench import WorkbenchService
from traffic_junction.projects.models import SceneDocument, SourceRecord

router = APIRouter(prefix="/projects/{project_id}/scene", tags=["scenes"])


@router.post("/frame", response_model=SourceRecord)
def extract_frame(
    project_id: str,
    request: FrameRequest,
    service: WorkbenchService = Depends(get_workbench),
) -> SourceRecord:
    return service.extract_reference_frame(
        project_id, request.source_id, request.frame_index
    )


@router.post("/validate", response_model=SceneValidationResponse)
def validate_scene(
    project_id: str,
    promote: bool = Query(default=False),
    service: WorkbenchService = Depends(get_workbench),
) -> SceneValidationResponse:
    schema_valid, ready, errors, warnings = service.validate_scene(project_id)
    if promote and ready:
        service.promote_validated_scene(project_id)
    return SceneValidationResponse(
        schema_valid=schema_valid,
        video_compatible=None,
        analysis_ready=ready,
        errors=errors,
        warnings=warnings,
    )


@router.post("/preview", response_model=ScenePreviewResponse)
def preview_scene(
    project_id: str,
    service: WorkbenchService = Depends(get_workbench),
) -> ScenePreviewResponse:
    scene = service.store.read_scene_optional(project_id)
    if scene is None:
        raise FileNotFoundError("Scene")
    url = (
        f"/api/v1/projects/{project_id}/sources/"
        f"{scene.reference_frame_source_id}/content"
        if scene.reference_frame_source_id
        else None
    )
    return ScenePreviewResponse(
        reference_frame_url=url,
        camera_element_count=len(scene.camera_geometry),
        engineering_approach_count=len(scene.engineering_geometry),
        note="Preview uses saved deterministic geometry; no perception is run.",
    )


@router.get("", response_model=SceneDocument)
def get_scene(
    project_id: str,
    service: WorkbenchService = Depends(get_workbench),
) -> SceneDocument:
    scene = service.store.read_scene_optional(project_id)
    if scene is None:
        raise FileNotFoundError("Scene")
    return scene


@router.put("", response_model=SceneDocument)
def put_scene(
    project_id: str,
    scene: SceneDocument,
    service: WorkbenchService = Depends(get_workbench),
) -> SceneDocument:
    return service.store.write_scene(project_id, scene)


__all__ = ["router"]
