"""FastAPI dependency construction."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from traffic_junction.api.jobs import LocalJobManager
from traffic_junction.api.services.workbench import WorkbenchService
from traffic_junction.projects.storage import ProjectStore


def projects_root() -> Path:
    configured = os.environ.get("TRAFFIC_JUNCTION_PROJECTS_ROOT")
    return Path(configured) if configured else Path.cwd() / "projects"


@lru_cache(maxsize=1)
def get_project_store() -> ProjectStore:
    return ProjectStore(projects_root())


@lru_cache(maxsize=1)
def get_job_manager() -> LocalJobManager:
    return LocalJobManager(projects_root() / ".jobs")


def get_workbench() -> WorkbenchService:
    return WorkbenchService(get_project_store())


def reset_dependencies() -> None:
    if get_job_manager.cache_info().currsize:
        get_job_manager().shutdown()
    get_job_manager.cache_clear()
    get_project_store.cache_clear()


__all__ = [
    "get_job_manager",
    "get_project_store",
    "get_workbench",
    "projects_root",
    "reset_dependencies",
]
