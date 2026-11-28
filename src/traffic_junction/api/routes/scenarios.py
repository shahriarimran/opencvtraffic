"""Immutable-alternative scenario routes."""

from fastapi import APIRouter, Depends, Response, status

from traffic_junction.api.dependencies import get_workbench
from traffic_junction.api.schemas import (
    ScenarioCompareRequest,
    ScenarioComparisonResponse,
    ScenarioCreateRequest,
    ScenarioDuplicateRequest,
    ScenarioListResponse,
    ScenarioMetric,
)
from traffic_junction.api.services.workbench import WorkbenchService
from traffic_junction.projects.models import ScenarioMetadata

router = APIRouter(prefix="/projects/{project_id}/scenarios", tags=["scenarios"])


@router.get("", response_model=ScenarioListResponse)
def list_scenarios(
    project_id: str,
    service: WorkbenchService = Depends(get_workbench),
) -> ScenarioListResponse:
    return ScenarioListResponse(items=service.store.list_scenarios(project_id))


@router.post("", response_model=ScenarioMetadata)
def create_scenario(
    project_id: str,
    request: ScenarioCreateRequest,
    service: WorkbenchService = Depends(get_workbench),
) -> ScenarioMetadata:
    return service.store.create_scenario(
        project_id, request.scenario_name, request.description
    )


@router.post("/{scenario_id}/duplicate", response_model=ScenarioMetadata)
def duplicate_scenario(
    project_id: str,
    scenario_id: str,
    request: ScenarioDuplicateRequest,
    service: WorkbenchService = Depends(get_workbench),
) -> ScenarioMetadata:
    return service.store.duplicate_scenario(
        project_id, scenario_id, request.scenario_name
    )


@router.delete("/{scenario_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_scenario(
    project_id: str,
    scenario_id: str,
    service: WorkbenchService = Depends(get_workbench),
) -> Response:
    service.store.delete_scenario(project_id, scenario_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/compare", response_model=ScenarioComparisonResponse)
def compare_scenarios(
    project_id: str,
    request: ScenarioCompareRequest,
    service: WorkbenchService = Depends(get_workbench),
) -> ScenarioComparisonResponse:
    metrics, differences = service.compare(project_id, request.scenario_ids)
    return ScenarioComparisonResponse(
        baseline_scenario_id=request.scenario_ids[0],
        scenarios=[ScenarioMetric.model_validate(item) for item in metrics],
        differences_from_baseline=differences,
    )


__all__ = ["router"]
