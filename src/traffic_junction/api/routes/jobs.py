"""Background job status and cancellation."""

from fastapi import APIRouter, Depends

from traffic_junction.api.dependencies import get_job_manager
from traffic_junction.api.jobs import LocalJobManager
from traffic_junction.api.schemas import JobResponse

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/{job_id}", response_model=JobResponse)
def get_job(
    job_id: str, manager: LocalJobManager = Depends(get_job_manager)
) -> JobResponse:
    return manager.get(job_id)


@router.post("/{job_id}/cancel", response_model=JobResponse)
def cancel_job(
    job_id: str, manager: LocalJobManager = Depends(get_job_manager)
) -> JobResponse:
    return manager.cancel(job_id)


__all__ = ["router"]
