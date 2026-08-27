"""Persistence boundary for validated analytical contracts.

This service accepts only strict Pydantic outputs from ``sentinel_agents.schemas`` before
writing JSON snapshots. It deliberately contains no execution or broker behavior.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession
from sentinel_agents.schemas import AgentOutput, ReportOutput

from app.models.analysis import AgentOutputRecord, Report
from app.models.audit_log import AuditLog


class AnalysisPersistenceService:
    """Persist validated agent/report snapshots without weakening their contracts."""

    @staticmethod
    def add_agent_output(
        session: AsyncSession,
        *,
        job_id: int,
        output: AgentOutput,
        cost_usd: float | None = None,
        latency_ms: int | None = None,
    ) -> AgentOutputRecord:
        record = AgentOutputRecord(
            job_id=job_id,
            agent_name=output.agent_name,
            output_json=output.model_dump(mode="json"),
            confidence=output.confidence,
            risk_score=output.risk_score,
            data_quality=output.data_quality,
            model_version=output.model_version,
            prompt_version=output.prompt_version,
            cost_usd=cost_usd,
            latency_ms=latency_ms,
        )
        session.add(record)
        return record

    @staticmethod
    def add_report(
        session: AsyncSession,
        *,
        job_id: int,
        owner_subject: str | None,
        asset_id: int | None,
        output: ReportOutput,
    ) -> Report:
        report = Report(
            job_id=job_id,
            owner_subject=owner_subject,
            asset_id=asset_id,
            symbol=output.asset,
            asset_type=output.asset_type,
            timeframe=output.timeframe,
            stance=output.stance,
            confidence=output.confidence,
            risk_score=output.risk_score,
            data_status=output.data_status,
            output_json=output.model_dump(mode="json"),
            disclaimer=output.disclaimer,
        )
        session.add(report)
        return report


class AuditLogService:
    """Append-only application-layer API for general audit events."""

    @staticmethod
    def append(
        session: AsyncSession,
        *,
        actor_subject: str | None,
        action: str,
        object_type: str,
        object_id: str,
        correlation_id: str | None,
        payload: dict[str, object],
        note: str | None = None,
    ) -> AuditLog:
        event = AuditLog(
            actor_subject=actor_subject,
            action=action,
            object_type=object_type,
            object_id=object_id,
            correlation_id=correlation_id,
            payload_json=payload,
            note=note,
        )
        session.add(event)
        return event
