"""Shared system API schemas."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from app.schemas.base import BaseSchema

__all__ = [
    "ErrorPayload",
    "ErrorEnvelope",
]


class ErrorPayload(BaseSchema):
    """Structured API error payload."""

    code: str = Field(description="Error code")
    message: str = Field(description="Error message")
    detail: Any | None = Field(default=None, description="Additional details")


class ErrorEnvelope(BaseSchema):
    """Structured API error envelope."""

    error: ErrorPayload = Field(description="Error payload")
