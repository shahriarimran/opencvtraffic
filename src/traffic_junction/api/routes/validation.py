"""Project and run validation summaries."""

from fastapi import APIRouter, Depends

from traffic_junction.api.dependencies import get_workbench
from traffic_junction.api.schemas import ValidationResponse
from traffic_junction.api.services.workbench import WorkbenchService

router = APIRouter(prefix="/projects/{project_id}", tags=["validation"])


@router.get("/validation", response_model=ValidationResponse)
def project_validation(
    project_id: str,
    service: WorkbenchService = Depends(get_workbench),
) -> ValidationResponse:
    return ValidationResponse.model_validate(service.validation(project_id))


@router.get("/runs/{run_id}/validation", response_model=ValidationResponse)
def run_validation(
    project_id: str,
    run_id: str,
    service: WorkbenchService = Depends(get_workbench),
) -> ValidationResponse:
    service.store.run_directory(project_id, run_id)
    summary = service.validation(project_id)
    return ValidationResponse.model_validate(summary)


__all__ = ["router"]
