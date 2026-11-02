from __future__ import annotations

from app.schemas.base import BaseSchema

__all__ = [
    "HealthResponse",
    "HealthDetailResponse",
    "HealthReadinessResponse",
]


class HealthResponse(BaseSchema):
    service: str
    environment: str
    version: str
    status: str = "ok"


class HealthDetailResponse(BaseSchema):
    status: str
    detail: str


class HealthReadinessResponse(BaseSchema):
    status: str
    database: str
    redis: str
    worker: str
    trading_mode: str = "paper"
    real_trading_allowed: bool = False
