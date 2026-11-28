"""API-only request and response contracts."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from traffic_junction.engineering.models import JunctionAssessment
from traffic_junction.projects.models import (
    DemandRow,
    ProjectMetadata,
    ScenarioMetadata,
)

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HealthResponse(ApiModel):
    status: Literal["ok"]
    api_version: Literal["v1"] = "v1"


class VersionResponse(ApiModel):
    software_version: NonEmptyStr
    api_version: Literal["v1"] = "v1"
    engineering_schema_version: NonEmptyStr
    frontend_build_version: NonEmptyStr


class ProjectPage(ApiModel):
    items: list[ProjectMetadata]
    offset: int
    limit: int


class DuplicateProjectRequest(ApiModel):
    pass


class ScenarioCreateRequest(ApiModel):
    scenario_name: NonEmptyStr
    description: str = ""


class ScenarioDuplicateRequest(ApiModel):
    scenario_name: NonEmptyStr


class ScenarioCompareRequest(ApiModel):
    scenario_ids: list[str] = Field(min_length=2, max_length=8)


class ImportRequest(ApiModel):
    source_id: NonEmptyStr
    commit: bool = False


class Stage6ImportRequest(ApiModel):
    run_id: NonEmptyStr


class ImportPreviewResponse(ApiModel):
    adapter_id: NonEmptyStr
    source_sha256: NonEmptyStr
    sheet_name: str | None
    source_range: NonEmptyStr
    detected_headers: list[str]
    mapping: dict[str, str]
    rows: list[DemandRow]
    warnings: list[str]
    formula_cells: list[str] = Field(default_factory=list)
    committed: bool = False


class DemandValidationResponse(ApiModel):
    valid: bool
    row_count: int
    total_vehicle_count: float
    total_vehicles_per_h: float
    total_pcu_per_h: float
    unresolved_movement_rows: int
    warnings: list[str]


class AssessmentResponse(ApiModel):
    run_id: NonEmptyStr
    configuration_sha256: NonEmptyStr
    out_of_date: bool
    design_status: NonEmptyStr
    mathematical_validation_status: Literal["pending_stage_8a"]
    assessment: JunctionAssessment


class ScenarioMetric(ApiModel):
    scenario_id: NonEmptyStr
    scenario_name: NonEmptyStr
    vehicle_demand: float
    pcu_demand: float
    sum_critical_flow_ratios: float
    total_lost_time_s: float
    reserve_capacity_percent: float | None
    optimum_cycle_s: float | None
    selected_cycle_s: float
    maximum_degree_of_saturation: float
    controlling_lane_group_id: NonEmptyStr
    warning_count: int
    unresolved_demand_pcu_h: float
    pedestrian_assessment_status: NonEmptyStr


class ScenarioComparisonResponse(ApiModel):
    baseline_scenario_id: NonEmptyStr
    scenarios: list[ScenarioMetric]
    differences_from_baseline: dict[str, dict[str, float | None]]
    decision: None = None


class SceneValidationResponse(ApiModel):
    schema_valid: bool
    video_compatible: bool | None
    analysis_ready: bool
    errors: list[str]
    warnings: list[str]


class ScenePreviewResponse(ApiModel):
    reference_frame_url: str | None
    camera_element_count: int
    engineering_approach_count: int
    note: NonEmptyStr


class FrameRequest(ApiModel):
    source_id: NonEmptyStr
    frame_index: int = Field(default=0, ge=0)


class ReportRequest(ApiModel):
    formats: list[
        Literal["html", "json", "yaml", "csv", "xlsx", "png"]
    ] = ["html", "json", "csv", "png"]


class ReportResponse(ApiModel):
    export_id: NonEmptyStr
    files: list[str]
    design_status: Literal["preliminary_not_certified"]


class RunRequest(ApiModel):
    source_id: str | None = None
    scene_id: str | None = None
    run_id: str | None = None
    max_frames: int | None = Field(default=None, gt=0)


class JobResponse(ApiModel):
    job_id: NonEmptyStr
    operation: NonEmptyStr
    status: Literal["queued", "running", "succeeded", "failed", "cancelled"]
    project_id: str | None
    created_at_utc: NonEmptyStr
    updated_at_utc: NonEmptyStr
    progress: float = Field(ge=0, le=1)
    message: str
    result: dict[str, object] | None = None
    error: str | None = None


class RunSummary(ApiModel):
    run_id: NonEmptyStr
    stage: NonEmptyStr
    status: NonEmptyStr
    created_at_utc: str | None
    warnings: list[str]


class ValidationResponse(ApiModel):
    scene_status: NonEmptyStr
    demand_status: NonEmptyStr
    engineering_status: NonEmptyStr
    mathematical_validation_status: NonEmptyStr
    manual_validation_status: NonEmptyStr
    warning_count: int
    warnings: list[str]


class ScenarioListResponse(ApiModel):
    items: list[ScenarioMetadata]


__all__ = [
    "AssessmentResponse",
    "DemandValidationResponse",
    "DuplicateProjectRequest",
    "FrameRequest",
    "HealthResponse",
    "ImportPreviewResponse",
    "ImportRequest",
    "JobResponse",
    "ProjectPage",
    "ReportRequest",
    "ReportResponse",
    "RunRequest",
    "RunSummary",
    "ScenarioCompareRequest",
    "ScenarioComparisonResponse",
    "ScenarioCreateRequest",
    "ScenarioDuplicateRequest",
    "ScenarioListResponse",
    "ScenePreviewResponse",
    "SceneValidationResponse",
    "Stage6ImportRequest",
    "ValidationResponse",
    "VersionResponse",
]
