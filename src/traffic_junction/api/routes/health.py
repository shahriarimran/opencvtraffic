"""Health and version routes."""

from fastapi import APIRouter

from traffic_junction import __version__
from traffic_junction.api.schemas import HealthResponse, VersionResponse
from traffic_junction.engineering.models import ENGINEERING_SCHEMA_VERSION

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/version", response_model=VersionResponse)
def version() -> VersionResponse:
    return VersionResponse(
        software_version=__version__,
        engineering_schema_version=ENGINEERING_SCHEMA_VERSION,
        frontend_build_version=__version__,
    )


__all__ = ["router"]
