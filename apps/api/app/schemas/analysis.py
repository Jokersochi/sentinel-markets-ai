"""Server-authoritative analysis history and Trust Ledger schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Self

from pydantic import Field, model_validator
from sentinel_agents.schemas import ReportOutput

from app.schemas.base import BaseSchema

__all__ = [
    "AnalysisHistoryItem",
    "AnalysisHistoryResponse",
    "AnalysisRunResponse",
    "TrustLedgerEventResponse",
    "TrustLedgerResponse",
]


class AnalysisRunResponse(BaseSchema):
    """Result of one idempotent server-side analytical run."""

    job_id: int
    report_id: int | None = None
    request_id: str
    correlation_id: str
    mode: str
    status: Literal["completed", "blocked"]
    report: ReportOutput | None = None
    violations: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_terminal_state(self) -> Self:
        if self.status == "completed":
            if self.report_id is None or self.report is None:
                raise ValueError("completed analysis must include report_id and report")
            if self.violations:
                raise ValueError("completed analysis cannot expose blocking violations")
        else:
            if self.report_id is not None or self.report is not None:
                raise ValueError("blocked analysis cannot expose a report")
        return self


class AnalysisHistoryItem(BaseSchema):
    """Immutable summary of one completed report owned by the current subject."""

    report_id: int
    job_id: int
    request_id: str
    correlation_id: str
    symbol: str
    asset_type: str
    timeframe: str
    mode: str
    stance: str
    confidence: float
    risk_score: int
    data_status: str
    created_at: datetime
    disclaimer: str


class AnalysisHistoryResponse(BaseSchema):
    """Cursor-paginated analysis history."""

    items: list[AnalysisHistoryItem]
    next_before_id: int | None = None


class TrustLedgerEventResponse(BaseSchema):
    """Safe public projection of one hash-chained analysis audit event."""

    audit_id: int
    created_at: datetime
    stage: str
    status: str
    payload_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    object_id: str
    correlation_id: str | None = None
    previous_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    record_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class TrustLedgerResponse(BaseSchema):
    """Cursor-paginated Trust Ledger feed for the authenticated subject."""

    items: list[TrustLedgerEventResponse]
    next_before_id: int | None = None
