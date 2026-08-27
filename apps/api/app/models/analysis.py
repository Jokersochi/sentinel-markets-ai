"""Persistence models for analysis jobs, agent outputs, reports and signal outcomes."""

from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AnalysisJob(Base):
    """Idempotent server-side request to produce one analytical report."""

    __tablename__ = "analysis_jobs"

    request_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    correlation_id: Mapped[str] = mapped_column(String(64), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True)
    owner_subject: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    asset_id: Mapped[int | None] = mapped_column(ForeignKey("assets.id"), nullable=True, index=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    asset_type: Mapped[str] = mapped_column(String(32))
    timeframe: Mapped[str] = mapped_column(String(32), default="1d")
    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)
    mode: Mapped[str] = mapped_column(String(16), default="demo")
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class AgentOutputRecord(Base):
    """Persisted snapshot of one validated strict agent output."""

    __tablename__ = "agent_outputs"
    __table_args__ = (
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_agent_outputs_confidence"),
        CheckConstraint("risk_score >= 0 AND risk_score <= 100", name="ck_agent_outputs_risk"),
    )

    job_id: Mapped[int] = mapped_column(ForeignKey("analysis_jobs.id"), index=True)
    agent_name: Mapped[str] = mapped_column(String(64), index=True)
    output_json: Mapped[dict[str, object]] = mapped_column(JSON)
    confidence: Mapped[float] = mapped_column(Float)
    risk_score: Mapped[int] = mapped_column(Integer)
    data_quality: Mapped[str] = mapped_column(String(16), index=True)
    model_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True
    )


class Report(Base):
    """Canonical immutable analytical report snapshot for a completed job."""

    __tablename__ = "reports"
    __table_args__ = (
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_reports_confidence"),
        CheckConstraint("risk_score >= 0 AND risk_score <= 100", name="ck_reports_risk"),
    )

    job_id: Mapped[int] = mapped_column(ForeignKey("analysis_jobs.id"), unique=True, index=True)
    owner_subject: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    asset_id: Mapped[int | None] = mapped_column(ForeignKey("assets.id"), nullable=True, index=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    asset_type: Mapped[str] = mapped_column(String(32))
    timeframe: Mapped[str] = mapped_column(String(32), default="1d")
    stance: Mapped[str] = mapped_column(String(32), index=True)
    confidence: Mapped[float] = mapped_column(Float)
    risk_score: Mapped[int] = mapped_column(Integer)
    data_status: Mapped[str] = mapped_column(String(16), index=True)
    output_json: Mapped[dict[str, object]] = mapped_column(JSON)
    disclaimer: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Signal(Base):
    """Public/private analytical stance derived from a report, never an execution order."""

    __tablename__ = "signals"
    __table_args__ = (
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_signals_confidence"),
        CheckConstraint("risk_score >= 0 AND risk_score <= 100", name="ck_signals_risk"),
    )

    report_id: Mapped[int] = mapped_column(ForeignKey("reports.id"), index=True)
    asset_id: Mapped[int | None] = mapped_column(ForeignKey("assets.id"), nullable=True, index=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    stance: Mapped[str] = mapped_column(String(32), index=True)
    timeframe: Mapped[str] = mapped_column(String(32), default="1d")
    confidence: Mapped[float] = mapped_column(Float)
    risk_score: Mapped[int] = mapped_column(Integer)
    public_hash: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True
    )


class SignalOutcome(Base):
    """Observed server-side outcome for one analytical signal and time horizon."""

    __tablename__ = "signal_outcomes"
    __table_args__ = (
        UniqueConstraint("signal_id", "horizon", name="uq_signal_outcomes_signal_horizon"),
    )

    signal_id: Mapped[int] = mapped_column(ForeignKey("signals.id"), index=True)
    horizon: Mapped[str] = mapped_column(String(16))
    price_at_horizon: Mapped[float | None] = mapped_column(Float, nullable=True)
    return_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    outcome_status: Mapped[str] = mapped_column(String(32), index=True)
    source: Mapped[str | None] = mapped_column(String(128), nullable=True)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True
    )
