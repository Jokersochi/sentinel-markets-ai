"""Persistence boundary for validated analytical contracts.

This service accepts only strict Pydantic outputs from ``sentinel_agents.schemas`` before
writing JSON snapshots. It deliberately contains no execution or broker behavior.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession
from sentinel_agents.schemas import AgentOutput, ReportOutput

from app.models.analysis import AnalysisJob, AgentOutputRecord, Report
from app.models.audit_log import AuditLog


class AnalysisPersistenceService:
    """Persist validated agent/report snapshots without weakening their contracts."""

    @staticmethod
    async def _load_job(session: AsyncSession, job_id: int) -> AnalysisJob:
        job = await session.get(AnalysisJob, job_id)
        if job is None:
            raise ValueError(f"analysis job {job_id} does not exist")
        return job

    @staticmethod
    def _validate_identity(
        job: AnalysisJob,
        *,
        asset: str,
        asset_type: str,
        timeframe: str,
    ) -> None:
        expected = (job.symbol, job.asset_type, job.timeframe)
        actual = (asset, asset_type, timeframe)
        if actual != expected:
            raise ValueError(
                "analytical output identity does not match its AnalysisJob: "
                f"expected {expected!r}, got {actual!r}"
            )

    @classmethod
    async def add_agent_output(
        cls,
        session: AsyncSession,
        *,
        job_id: int,
        output: AgentOutput,
        cost_usd: float | None = None,
        latency_ms: int | None = None,
    ) -> AgentOutputRecord:
        job = await cls._load_job(session, job_id)
        cls._validate_identity(
            job,
            asset=output.asset,
            asset_type=output.asset_type,
            timeframe=output.timeframe,
        )
        record = AgentOutputRecord(
            job_id=job.id,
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

    @classmethod
    async def add_report(
        cls,
        session: AsyncSession,
        *,
        job_id: int,
        output: ReportOutput,
    ) -> Report:
        job = await cls._load_job(session, job_id)
        cls._validate_identity(
            job,
            asset=output.asset,
            asset_type=output.asset_type,
            timeframe=output.timeframe,
        )
        report = Report(
            job_id=job.id,
            owner_subject=job.owner_subject,
            asset_id=job.asset_id,
            symbol=job.symbol,
            asset_type=job.asset_type,
            timeframe=job.timeframe,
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
