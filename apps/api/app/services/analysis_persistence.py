"""Persistence boundary for validated analytical contracts.

This service accepts only strict Pydantic outputs from ``sentinel_agents.schemas`` before
writing JSON snapshots. It deliberately contains no execution or broker behavior.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime

from app.models.analysis import AgentOutputRecord, AnalysisJob, Report
from app.models.audit_log import AuditLog
from sentinel_agents.pipeline import AuditEvent, PipelineResult
from sentinel_agents.schemas import AgentOutput, ReportOutput
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession


class AnalysisPersistenceService:
    """Persist validated agent/report snapshots without weakening their contracts."""

    @staticmethod
    async def _load_job(session: AsyncSession, job_id: int) -> AnalysisJob:
        job = await session.get(AnalysisJob, job_id)
        if job is None:
            raise ValueError(f"analysis job {job_id} does not exist")
        return job

    @staticmethod
    async def _load_job_for_update(session: AsyncSession, job_id: int) -> AnalysisJob:
        job = await session.scalar(
            select(AnalysisJob).where(AnalysisJob.id == job_id).with_for_update()
        )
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
        record = cls._agent_record(job, output, cost_usd=cost_usd, latency_ms=latency_ms)
        session.add(record)
        return record

    @staticmethod
    def _agent_record(
        job: AnalysisJob,
        output: AgentOutput,
        *,
        cost_usd: float | None = None,
        latency_ms: int | None = None,
    ) -> AgentOutputRecord:
        return AgentOutputRecord(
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
        report = cls._report_record(job, output)
        session.add(report)
        return report

    @staticmethod
    def _report_record(job: AnalysisJob, output: ReportOutput) -> Report:
        return Report(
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

    @classmethod
    async def persist_pipeline_result(
        cls,
        session: AsyncSession,
        *,
        job_id: int,
        result: PipelineResult,
    ) -> Report | None:
        """Stage one complete pipeline result atomically in the caller's transaction.

        The method flushes but never commits. Callers retain commit/rollback control. Exact
        approved replays and exact blocked replays are idempotent; conflicting replays fail.
        """
        job = await cls._load_job_for_update(session, job_id)
        existing_report = await session.scalar(select(Report).where(Report.job_id == job.id))
        existing_output_count = int(
            await session.scalar(
                select(func.count(AgentOutputRecord.id)).where(AgentOutputRecord.job_id == job.id)
            )
            or 0
        )
        existing_audit_count = int(
            await session.scalar(
                select(func.count(AuditLog.id)).where(
                    AuditLog.object_type == "analysis_job",
                    AuditLog.object_id == str(job.id),
                    AuditLog.action.like("analysis.pipeline.%"),
                )
            )
            or 0
        )

        if existing_report is not None:
            if (
                result.report is not None
                and existing_report.output_json == result.report.model_dump(mode="json")
            ):
                if existing_output_count != len(result.report.agent_outputs) or (
                    existing_audit_count != len(result.audit_events)
                ):
                    raise ValueError("persisted pipeline result is incomplete")
                return existing_report
            raise ValueError("analysis job already has a different persisted report")

        blocked_message = ",".join(result.compliance.violations)
        if job.status == "blocked":
            if result.report is None and job.error_message == blocked_message:
                if existing_output_count or existing_audit_count != len(result.audit_events):
                    raise ValueError("persisted blocked pipeline result is incomplete")
                return None
            raise ValueError("analysis job already has a different blocked result")
        if job.status == "completed" or existing_output_count:
            raise ValueError("analysis job has an incomplete or conflicting persisted result")

        processed_at = datetime.now(UTC)
        job.started_at = job.started_at or processed_at

        if result.report is None:
            job.status = "blocked"
            job.completed_at = processed_at
            job.error_code = "compliance_blocked"
            job.error_message = blocked_message
            cls._append_pipeline_audit_events(session, job=job, events=result.audit_events)
            await session.flush()
            return None

        cls._validate_identity(
            job,
            asset=result.report.asset,
            asset_type=result.report.asset_type,
            timeframe=result.report.timeframe,
        )
        names = [output.agent_name for output in result.report.agent_outputs]
        if len(names) != len(set(names)):
            raise ValueError("pipeline result contains duplicate agent names")
        for output in result.report.agent_outputs:
            cls._validate_identity(
                job,
                asset=output.asset,
                asset_type=output.asset_type,
                timeframe=output.timeframe,
            )

        records = [cls._agent_record(job, output) for output in result.report.agent_outputs]
        report = cls._report_record(job, result.report)
        session.add_all([*records, report])
        cls._append_pipeline_audit_events(session, job=job, events=result.audit_events)
        job.status = "completed"
        job.completed_at = processed_at
        job.error_code = None
        job.error_message = None
        await session.flush()
        return report

    @staticmethod
    def _append_pipeline_audit_events(
        session: AsyncSession,
        *,
        job: AnalysisJob,
        events: list[AuditEvent],
    ) -> None:
        previous_hash: str | None = None
        for event in events:
            payload = event.model_dump(mode="json")
            record_hash = _audit_record_hash(
                job_id=job.id,
                previous_hash=previous_hash,
                payload=payload,
            )
            AuditLogService.append(
                session,
                actor_subject=job.owner_subject,
                action=f"analysis.pipeline.{event.stage}",
                object_type="analysis_job",
                object_id=str(job.id),
                correlation_id=job.correlation_id,
                payload=payload,
                previous_hash=previous_hash,
                record_hash=record_hash,
            )
            previous_hash = record_hash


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
        previous_hash: str | None = None,
        record_hash: str | None = None,
        note: str | None = None,
    ) -> AuditLog:
        event = AuditLog(
            actor_subject=actor_subject,
            action=action,
            object_type=object_type,
            object_id=object_id,
            correlation_id=correlation_id,
            payload_json=payload,
            previous_hash=previous_hash,
            record_hash=record_hash,
            note=note,
        )
        session.add(event)
        return event


def _audit_record_hash(
    *,
    job_id: int,
    previous_hash: str | None,
    payload: dict[str, object],
) -> str:
    canonical = json.dumps(
        {
            "job_id": job_id,
            "previous_hash": previous_hash,
            "payload": payload,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return hashlib.sha256(canonical).hexdigest()
