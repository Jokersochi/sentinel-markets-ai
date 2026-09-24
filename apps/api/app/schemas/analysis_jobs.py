"""Request and response schemas for demo analysis jobs."""

from typing import Literal

from pydantic import Field, field_validator
from sentinel_agents.schemas import ReportOutput

from app.schemas.base import BaseSchema

__all__ = ["AnalysisJobCreateRequest", "AnalysisJobResponse"]


class AnalysisJobCreateRequest(BaseSchema):
    """Input for creating one synchronous, fixture-only analysis job."""

    symbol: str = Field(min_length=1, max_length=32)
    timeframe: str = Field(default="1d", pattern=r"^(1h|4h|1d|1w)$")

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        """Normalize ticker casing and whitespace before idempotency checks."""
        return value.strip().upper()


class AnalysisJobResponse(BaseSchema):
    """Terminal result of a persisted mock analysis job."""

    job_id: int
    request_id: str
    correlation_id: str
    status: Literal["completed", "blocked"]
    mode: Literal["demo"]
    report: ReportOutput | None = None
    error_code: str | None = None
