"""Project CRUD routes."""

from fastapi import APIRouter, Depends, Query, Response, status

from traffic_junction.api.dependencies import get_project_store
from traffic_junction.api.schemas import ProjectPage
from traffic_junction.projects.models import (
    ProjectCreate,
    ProjectDetail,
    ProjectMetadata,
    ProjectUpdate,
)
from traffic_junction.projects.storage import ProjectStore

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("", response_model=ProjectPage)
def list_projects(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    store: ProjectStore = Depends(get_project_store),
) -> ProjectPage:
    return ProjectPage(items=store.list_projects(offset, limit), offset=offset, limit=limit)


@router.post("", response_model=ProjectDetail, status_code=status.HTTP_201_CREATED)
def create_project(
    request: ProjectCreate,
    store: ProjectStore = Depends(get_project_store),
) -> ProjectDetail:
    return store.create_project(request)


@router.get("/{project_id}", response_model=ProjectDetail)
def get_project(
    project_id: str, store: ProjectStore = Depends(get_project_store)
) -> ProjectDetail:
    return store.get_project(project_id)


@router.patch("/{project_id}", response_model=ProjectMetadata)
def update_project(
    project_id: str,
    request: ProjectUpdate,
    store: ProjectStore = Depends(get_project_store),
) -> ProjectMetadata:
    return store.update_project(project_id, request)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: str, store: ProjectStore = Depends(get_project_store)
) -> Response:
    store.delete_project(project_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{project_id}/duplicate", response_model=ProjectDetail)
def duplicate_project(
    project_id: str, store: ProjectStore = Depends(get_project_store)
) -> ProjectDetail:
    return store.duplicate_project(project_id)


__all__ = ["router"]
