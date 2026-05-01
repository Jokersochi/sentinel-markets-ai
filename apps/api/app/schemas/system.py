"""Shared system API schemas."""

from typing import Any, Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Healthcheck response body."""

    status: Literal["ok"] = "ok"
    service: str
    environment: str
    version: str


class ErrorPayload(BaseModel):
    """Structured API error payload."""

    code: str
    message: str
    detail: Any | None = None


class ErrorEnvelope(BaseModel):
    """Structured API error envelope."""

    error: ErrorPayload
