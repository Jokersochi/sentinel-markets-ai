"""Shared system API schemas."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from app.schemas.base import BaseSchema

__all__ = [
    "HealthResponse",
    "HealthDetailResponse",
    "ErrorPayload",
    "ErrorEnvelope",
]


class HealthResponse(BaseSchema):
    """Healthcheck response body."""

    status: Literal["ok"] = "ok"
    service: str = Field(description="Service name")
    environment: str = Field(description="Runtime environment")
    version: str = Field(description="Application version")


class HealthDetailResponse(BaseSchema):
    """Detailed health check response."""

    status: Literal["ok", "error"] = Field(description="Health status")
    detail: str = Field(description="Status details")


class ErrorPayload(BaseSchema):
    """Structured API error payload."""

    code: str = Field(description="Error code")
    message: str = Field(description="Error message")
    detail: Any | None = Field(default=None, description="Additional details")


class ErrorEnvelope(BaseSchema):
    """Structured API error envelope."""

    error: ErrorPayload = Field(description="Error payload")
