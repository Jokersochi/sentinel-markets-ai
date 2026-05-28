from __future__ import annotations

from app.schemas.base import BaseSchema

__all__ = [
    "HealthResponse",
    "HealthDetailResponse",
]


class HealthResponse(BaseSchema):
    service: str
    environment: str
    version: str
    status: str = "ok"


class HealthDetailResponse(BaseSchema):
    status: str
    detail: str
