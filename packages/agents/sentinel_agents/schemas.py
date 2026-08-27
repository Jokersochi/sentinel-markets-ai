"""Strict contracts for Sentinel analysis-agent and report outputs.

These models are intentionally independent from API response schemas. They define the
canonical internal boundary between analysis agents, synthesis, persistence and later
user-facing formatters.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal, Self
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

AgentSignal = Literal["bullish", "bearish", "neutral", "mixed"]
ReportStance = Literal["constructive", "neutral", "cautious", "mixed"]
AssetType = Literal["crypto", "stock", "etf", "commodity", "forex", "macro", "unknown"]
DataQuality = Literal["high", "medium", "low", "unknown"]
EventRisk = Literal["low", "medium", "high", "unknown"]
DataStatus = Literal["fixture", "current", "stale", "unavailable"]


class StrictModel(BaseModel):
    """Base model for persisted analytical contracts.

    Extra fields are forbidden so prompt/provider drift cannot silently enter persisted
    output. Models are frozen to discourage mutation after an analytical result is emitted.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class EvidenceItem(StrictModel):
    """One traceable evidence item supporting an agent conclusion."""

    kind: str = Field(min_length=1)
    source: str = Field(min_length=1)
    value: str = Field(min_length=1)
    observed_at: datetime | None = None
    stale_after: datetime | None = None
    url: str | None = None

    @model_validator(mode="after")
    def validate_freshness_window(self) -> Self:
        """Reject impossible evidence freshness windows."""
        if (
            self.observed_at is not None
            and self.stale_after is not None
            and self.stale_after <= self.observed_at
        ):
            raise ValueError("stale_after must be later than observed_at")
        return self


class AgentOutput(StrictModel):
    """Canonical structured output produced by one analysis agent."""

    agent_name: str = Field(min_length=1)
    asset: str = Field(min_length=1)
    asset_type: AssetType = "unknown"
    timeframe: str = Field(default="1d", min_length=1)
    signal: AgentSignal
    confidence: float = Field(ge=0.0, le=1.0)
    risk_score: int = Field(ge=0, le=100)
    summary: str = Field(min_length=1)
    bullish_factors: list[str] = Field(default_factory=list)
    bearish_factors: list[str] = Field(default_factory=list)
    neutral_factors: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    data_quality: DataQuality = "unknown"
    limitations: list[str] = Field(default_factory=list)
    model_version: str | None = None
    prompt_version: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class QualityLabel(StrictModel):
    """Explain why a report confidence value is allowed to be as high as it is."""

    data_quality: DataQuality
    agent_agreement: float = Field(ge=0.0, le=1.0)
    historical_sample: int | None = Field(default=None, ge=0)
    event_risk: EventRisk = "unknown"
    confidence_cap: float = Field(ge=0.0, le=1.0)
    reasons: list[str] = Field(default_factory=list)


class ReportOutput(StrictModel):
    """Canonical synthesis result before Telegram/Web/API formatting."""

    report_id: UUID = Field(default_factory=uuid4)
    asset: str = Field(min_length=1)
    asset_type: AssetType = "unknown"
    timeframe: str = Field(default="1d", min_length=1)
    stance: ReportStance
    confidence: float = Field(ge=0.0, le=1.0)
    risk_score: int = Field(ge=0, le=100)
    quality_label: QualityLabel
    summary: str = Field(min_length=1)
    bullish_case: list[str] = Field(default_factory=list)
    bearish_case: list[str] = Field(default_factory=list)
    key_risks: list[str] = Field(default_factory=list)
    what_to_watch: list[str] = Field(default_factory=list)
    agent_outputs: list[AgentOutput] = Field(default_factory=list)
    data_status: DataStatus = "unavailable"
    disclaimer: str = Field(min_length=1)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def enforce_confidence_cap(self) -> Self:
        """Make the quality cap an enforced safety invariant, not display metadata."""
        if self.confidence > self.quality_label.confidence_cap:
            raise ValueError("confidence cannot exceed quality_label.confidence_cap")
        return self
