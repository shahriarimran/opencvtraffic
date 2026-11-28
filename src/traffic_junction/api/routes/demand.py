"""Scenario demand editing, import, and validation routes."""

import math

from fastapi import APIRouter, Depends

from traffic_junction.api.dependencies import get_workbench
from traffic_junction.api.schemas import (
    DemandValidationResponse,
    ImportPreviewResponse,
    ImportRequest,
    Stage6ImportRequest,
)
from traffic_junction.api.services.workbench import WorkbenchService
from traffic_junction.projects.models import DemandDataset, SourceType

router = APIRouter(
    prefix="/projects/{project_id}/scenarios/{scenario_id}/demand",
    tags=["demand"],
)


@router.get("", response_model=DemandDataset)
def get_demand(
    project_id: str,
    scenario_id: str,
    service: WorkbenchService = Depends(get_workbench),
) -> DemandDataset:
    return service.store.read_demand(project_id, scenario_id)


@router.put("", response_model=DemandDataset)
def put_demand(
    project_id: str,
    scenario_id: str,
    dataset: DemandDataset,
    service: WorkbenchService = Depends(get_workbench),
) -> DemandDataset:
    return service.store.write_demand(project_id, scenario_id, dataset)


def _preview_response(
    preview: object, committed: bool
) -> ImportPreviewResponse:
    from traffic_junction.projects.imports import ImportPreview

    typed = preview
    assert isinstance(typed, ImportPreview)
    return ImportPreviewResponse(
        adapter_id=typed.adapter_id,
        source_sha256=typed.source_sha256,
        sheet_name=typed.sheet_name,
        source_range=typed.source_range,
        detected_headers=list(typed.detected_headers),
        mapping=typed.mapping,
        rows=list(typed.rows),
        warnings=list(typed.warnings),
        formula_cells=list(typed.formula_cells),
        committed=committed,
    )


@router.post("/import-stage6", response_model=DemandDataset)
def import_stage6(
    project_id: str,
    scenario_id: str,
    request: Stage6ImportRequest,
    service: WorkbenchService = Depends(get_workbench),
) -> DemandDataset:
    return service.import_stage6(project_id, scenario_id, request.run_id)


@router.post("/import-csv", response_model=ImportPreviewResponse)
def import_csv(
    project_id: str,
    scenario_id: str,
    request: ImportRequest,
    service: WorkbenchService = Depends(get_workbench),
) -> ImportPreviewResponse:
    preview, committed = service.import_preview(
        project_id, scenario_id, request.source_id, SourceType.CSV, request.commit
    )
    return _preview_response(preview, committed)


@router.post("/import-excel", response_model=ImportPreviewResponse)
def import_excel(
    project_id: str,
    scenario_id: str,
    request: ImportRequest,
    service: WorkbenchService = Depends(get_workbench),
) -> ImportPreviewResponse:
    preview, committed = service.import_preview(
        project_id, scenario_id, request.source_id, SourceType.EXCEL, request.commit
    )
    return _preview_response(preview, committed)


@router.post("/validate", response_model=DemandValidationResponse)
def validate_demand(
    project_id: str,
    scenario_id: str,
    service: WorkbenchService = Depends(get_workbench),
) -> DemandValidationResponse:
    dataset = service.store.read_demand(project_id, scenario_id)
    unresolved = sum(1 for row in dataset.rows if not row.movement.strip())
    warnings = list(dataset.warnings)
    if not dataset.rows:
        warnings.append("Demand contains no rows.")
    return DemandValidationResponse(
        valid=bool(dataset.rows) and unresolved == 0,
        row_count=len(dataset.rows),
        total_vehicle_count=math.fsum(row.vehicle_count for row in dataset.rows),
        total_vehicles_per_h=math.fsum(
            float(row.vehicles_per_h or 0) for row in dataset.rows
        ),
        total_pcu_per_h=math.fsum(
            float(row.pcu_per_h or 0) for row in dataset.rows
        ),
        unresolved_movement_rows=unresolved,
        warnings=warnings,
    )


__all__ = ["router"]
