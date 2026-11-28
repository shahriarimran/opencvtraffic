"""Structured API errors with user remediation and correlation IDs."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict


class ErrorDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    title: str
    message: str
    field_path: str | None = None
    severity: str = "error"
    remediation: str | None = None
    correlation_id: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


@dataclass
class ApiError(Exception):
    code: str
    title: str
    message: str
    status_code: int = 400
    field_path: str | None = None
    severity: str = "error"
    remediation: str | None = None

    def __str__(self) -> str:
        return self.message


__all__ = ["ApiError", "ErrorDetail", "ErrorResponse"]
