"""Engineering configuration and assessment routes."""

from fastapi import APIRouter, Depends

from traffic_junction.api.dependencies import get_workbench
from traffic_junction.api.schemas import AssessmentResponse
from traffic_junction.api.services.workbench import WorkbenchService
from traffic_junction.engineering.configuration import (
    EngineeringAssessmentConfiguration,
)

router = APIRouter(
    prefix="/projects/{project_id}/scenarios/{scenario_id}",
    tags=["engineering"],
)


@router.get("/engineering", response_model=dict[str, object])
def get_engineering(
    project_id: str,
    scenario_id: str,
    service: WorkbenchService = Depends(get_workbench),
) -> dict[str, object]:
    payload = service.store.read_engineering_optional(project_id, scenario_id)
    if payload is None:
        raise FileNotFoundError("Engineering configuration")
    return payload


@router.put("/engineering", response_model=dict[str, object])
def put_engineering(
    project_id: str,
    scenario_id: str,
    configuration: EngineeringAssessmentConfiguration,
    service: WorkbenchService = Depends(get_workbench),
) -> dict[str, object]:
    payload = configuration.model_dump(mode="json")
    return service.store.write_engineering(project_id, scenario_id, payload)


@router.post("/assess", response_model=AssessmentResponse)
def assess(
    project_id: str,
    scenario_id: str,
    service: WorkbenchService = Depends(get_workbench),
) -> AssessmentResponse:
    run_id, checksum, result = service.assess(project_id, scenario_id)
    return AssessmentResponse(
        run_id=run_id,
        configuration_sha256=checksum,
        out_of_date=False,
        design_status=result.design_status,
        mathematical_validation_status="pending_stage_8a",
        assessment=result,
    )


@router.get("/assessment", response_model=AssessmentResponse)
def get_assessment(
    project_id: str,
    scenario_id: str,
    service: WorkbenchService = Depends(get_workbench),
) -> AssessmentResponse:
    run_id, checksum, out_of_date, result = service.get_assessment(
        project_id, scenario_id
    )
    return AssessmentResponse(
        run_id=run_id,
        configuration_sha256=checksum,
        out_of_date=out_of_date,
        design_status=result.design_status,
        mathematical_validation_status="pending_stage_8a",
        assessment=result,
    )


__all__ = ["router"]
