"""FastAPI application factory and production frontend serving."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from traffic_junction import __version__
from traffic_junction.api.errors import ApiError, ErrorDetail, ErrorResponse
from traffic_junction.api.routes import (
    demand,
    engineering,
    files,
    health,
    jobs,
    projects,
    reports,
    runs,
    scenarios,
    scenes,
    validation,
)
from traffic_junction.domain.exceptions import TrafficJunctionError


class SpaStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope: object) -> Response:
        response = await super().get_response(path, scope)  # type: ignore[arg-type]
        if response.status_code == 404:
            return await super().get_response("index.html", scope)  # type: ignore[arg-type]
        return response


def _error_response(
    request: Request,
    *,
    code: str,
    title: str,
    message: str,
    status_code: int,
    field_path: str | None = None,
    remediation: str | None = None,
) -> JSONResponse:
    correlation_id = getattr(request.state, "correlation_id", uuid4().hex)
    payload = ErrorResponse(
        error=ErrorDetail(
            code=code,
            title=title,
            message=message,
            field_path=field_path,
            remediation=remediation,
            correlation_id=correlation_id,
        )
    )
    return JSONResponse(
        status_code=status_code,
        content=payload.model_dump(mode="json"),
        headers={"X-Correlation-ID": correlation_id},
    )


def create_app(frontend_directory: str | Path | None = None) -> FastAPI:
    app = FastAPI(
        title="Traffic Junction Analysis API",
        version=__version__,
        description=(
            "Local API for project management, immutable traffic analysis, "
            "preliminary SEAA3842 engineering assessment, and GUI v1."
        ),
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/v1/docs",
        redoc_url="/api/v1/redoc",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def correlation_id(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        request.state.correlation_id = uuid4().hex
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = request.state.correlation_id
        return response

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError) -> JSONResponse:
        return _error_response(
            request,
            code=exc.code,
            title=exc.title,
            message=exc.message,
            status_code=exc.status_code,
            field_path=exc.field_path,
            remediation=exc.remediation,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        location = first.get("loc", ())
        return _error_response(
            request,
            code="request_validation_error",
            title="Invalid request",
            message=str(first.get("msg", "Request validation failed.")),
            status_code=422,
            field_path=".".join(str(item) for item in location),
            remediation="Correct the indicated field and retry.",
        )

    @app.exception_handler(FileNotFoundError)
    async def not_found(request: Request, exc: FileNotFoundError) -> JSONResponse:
        return _error_response(
            request,
            code="resource_not_found",
            title="Resource not found",
            message=str(exc),
            status_code=404,
            remediation="Refresh the project and select an existing resource.",
        )

    async def domain_error(
        request: Request, exc: Exception
    ) -> JSONResponse:
        return _error_response(
            request,
            code="domain_validation_error",
            title="Configuration is not valid",
            message=str(exc),
            status_code=400,
            remediation="Review the configuration, warnings, and referenced IDs.",
        )

    app.add_exception_handler(ValueError, domain_error)
    app.add_exception_handler(TrafficJunctionError, domain_error)

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        return _error_response(
            request,
            code="internal_error",
            title="Internal application error",
            message="The local operation failed unexpectedly.",
            status_code=500,
            remediation=(
                "Review the correlation ID in local logs and retry. "
                "No uncontrolled stack trace is exposed."
            ),
        )

    prefix = "/api/v1"
    for router in (
        health.router,
        projects.router,
        files.router,
        scenes.router,
        runs.router,
        jobs.router,
        demand.router,
        engineering.router,
        scenarios.router,
        validation.router,
        reports.router,
    ):
        app.include_router(router, prefix=prefix)

    build = (
        Path(frontend_directory)
        if frontend_directory is not None
        else Path.cwd() / "apps" / "web" / "dist"
    )
    if build.is_dir() and (build / "index.html").is_file():
        app.mount("/", SpaStaticFiles(directory=build, html=True), name="frontend")
    return app


app = create_app()

__all__ = ["app", "create_app"]
