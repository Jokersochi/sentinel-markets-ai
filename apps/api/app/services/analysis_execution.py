"""Server-authoritative execution, history, and Trust Ledger read services."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.analysis import AnalysisJob, Report
from app.models.audit_log import AuditLog
from app.schemas.analysis import (
    AnalysisHistoryItem,
    AnalysisHistoryResponse,
    AnalysisRunResponse,
    TrustLedgerEventResponse,
    TrustLedgerResponse,
)
from app.services.analysis_persistence import AnalysisPersistenceService
from app.services.market_analysis import MarketAnalysisService
from sentinel_agents.schemas import ReportOutput


class IdempotencyConflictError(ValueError):
    """Raised when a client reuses one idempotency key for a different request."""


class AnalysisInProgressError(RuntimeError):
    """Raised when an existing idempotent request has not reached a terminal state."""


class AnalysisExecutionService:
    """Run the canonical pipeline once and persist its immutable terminal state."""

    def __init__(self, market_analysis: MarketAnalysisService | None = None) -> None:
        self._market_analysis = market_analysis or MarketAnalysisService()

    async def execute(
        self,
        session: AsyncSession,
        *,
        owner_subject: str,
        symbol: str,
        idempotency_key: str,
        correlation_id: str | None,
    ) -> AnalysisRunResponse:
        normalized_symbol = symbol.strip().upper()
        normalized_key = idempotency_key.strip()
        if not normalized_key:
            raise ValueError("Idempotency-Key must not be blank")

        stored_key = _scoped_idempotency_key(owner_subject, normalized_key)
        existing = await session.scalar(
            select(AnalysisJob).where(AnalysisJob.idempotency_key == stored_key)
        )
        if existing is not None:
            return await self._existing_response(
                session,
                job=existing,
                owner_subject=owner_subject,
                symbol=normalized_symbol,
            )

        run = self._market_analysis.run_symbol_pipeline(normalized_symbol)
        result = run.result
        now = datetime.now(UTC)
        request_id = uuid4().hex
        job = AnalysisJob(
            request_id=request_id,
            correlation_id=_safe_correlation_id(correlation_id, fallback=request_id),
            idempotency_key=stored_key,
            owner_subject=owner_subject,
            asset_id=None,
            symbol=result.asset,
            asset_type=result.asset_type,
            timeframe=result.timeframe,
            status="running",
            mode="demo",
            requested_at=now,
            started_at=now,
        )
        session.add(job)
        try:
            await session.flush()
        except IntegrityError:
            # A concurrent request may have inserted the same subject-scoped key first.
            await session.rollback()
            raced = await session.scalar(
                select(AnalysisJob).where(AnalysisJob.idempotency_key == stored_key)
            )
            if raced is None:
                raise
            return await self._existing_response(
                session,
                job=raced,
                owner_subject=owner_subject,
                symbol=normalized_symbol,
            )

        report_record = await AnalysisPersistenceService.persist_pipeline_result(
            session,
            job_id=job.id,
            result=result,
        )
        if report_record is None:
            return AnalysisRunResponse(
                job_id=job.id,
                report_id=None,
                request_id=job.request_id,
                correlation_id=job.correlation_id,
                mode=job.mode,
                status="blocked",
                report=None,
                violations=_violations(job.error_message),
            )

        report = ReportOutput.model_validate(report_record.output_json)
        return AnalysisRunResponse(
            job_id=job.id,
            report_id=report_record.id,
            request_id=job.request_id,
            correlation_id=job.correlation_id,
            mode=job.mode,
            status="completed",
            report=report,
        )

    async def _existing_response(
        self,
        session: AsyncSession,
        *,
        job: AnalysisJob,
        owner_subject: str,
        symbol: str,
    ) -> AnalysisRunResponse:
        if job.owner_subject != owner_subject or job.symbol != symbol or job.timeframe != "1d":
            raise IdempotencyConflictError(
                "Idempotency-Key was already used for a different analysis request"
            )

        if job.status == "completed":
            report_record = await session.scalar(select(Report).where(Report.job_id == job.id))
            if report_record is None:
                raise RuntimeError("completed analysis job has no persisted report")
            return AnalysisRunResponse(
                job_id=job.id,
                report_id=report_record.id,
                request_id=job.request_id,
                correlation_id=job.correlation_id,
                mode=job.mode,
                status="completed",
                report=ReportOutput.model_validate(report_record.output_json),
            )

        if job.status == "blocked":
            return AnalysisRunResponse(
                job_id=job.id,
                report_id=None,
                request_id=job.request_id,
                correlation_id=job.correlation_id,
                mode=job.mode,
                status="blocked",
                report=None,
                violations=_violations(job.error_message),
            )

        raise AnalysisInProgressError("analysis request is already in progress")


class AnalysisHistoryService:
    """Read immutable completed reports owned by one authenticated subject."""

    @staticmethod
    async def list_reports(
        session: AsyncSession,
        *,
        owner_subject: str,
        limit: int,
        before_id: int | None,
    ) -> AnalysisHistoryResponse:
        statement = (
            select(Report, AnalysisJob)
            .join(AnalysisJob, AnalysisJob.id == Report.job_id)
            .where(Report.owner_subject == owner_subject)
            .order_by(Report.id.desc())
            .limit(limit)
        )
        if before_id is not None:
            statement = statement.where(Report.id < before_id)

        rows = list((await session.execute(statement)).all())
        items = [
            AnalysisHistoryItem(
                report_id=report.id,
                job_id=job.id,
                request_id=job.request_id,
                correlation_id=job.correlation_id,
                symbol=report.symbol,
                asset_type=report.asset_type,
                timeframe=report.timeframe,
                mode=job.mode,
                stance=report.stance,
                confidence=report.confidence,
                risk_score=report.risk_score,
                data_status=report.data_status,
                created_at=report.created_at,
                disclaimer=report.disclaimer,
            )
            for report, job in rows
        ]
        next_before_id = items[-1].report_id if len(items) == limit else None
        return AnalysisHistoryResponse(items=items, next_before_id=next_before_id)


class TrustLedgerService:
    """Expose only safe, integrity-checked analysis audit metadata for one subject."""

    @staticmethod
    async def list_events(
        session: AsyncSession,
        *,
        owner_subject: str,
        limit: int,
        before_id: int | None,
    ) -> TrustLedgerResponse:
        statement = (
            select(AuditLog)
            .where(
                AuditLog.actor_subject == owner_subject,
                AuditLog.object_type == "analysis_job",
                AuditLog.action.like("analysis.pipeline.%"),
            )
            .order_by(AuditLog.id.desc())
            .limit(limit)
        )
        if before_id is not None:
            statement = statement.where(AuditLog.id < before_id)

        records = list((await session.scalars(statement)).all())
        items = [_trust_event(record) for record in records]
        next_before_id = items[-1].audit_id if len(items) == limit else None
        return TrustLedgerResponse(items=items, next_before_id=next_before_id)


def _scoped_idempotency_key(owner_subject: str, client_key: str) -> str:
    material = f"{owner_subject}\0{client_key}".encode()
    return hashlib.sha256(material).hexdigest()


def _safe_correlation_id(value: str | None, *, fallback: str) -> str:
    if value is None:
        return fallback
    normalized = value.strip()
    if not normalized or len(normalized) > 64:
        return fallback
    return normalized


def _violations(value: str | None) -> list[str]:
    if not value:
        return []
    return [item for item in value.split(",") if item]


def _trust_event(record: AuditLog) -> TrustLedgerEventResponse:
    payload = record.payload_json
    stage = payload.get("stage")
    status = payload.get("status")
    payload_sha256 = payload.get("payload_sha256")
    if (
        not isinstance(stage, str)
        or not isinstance(status, str)
        or not isinstance(payload_sha256, str)
        or record.record_hash is None
    ):
        raise RuntimeError("Trust Ledger record has invalid integrity metadata")

    expected_hash = _audit_record_hash(
        object_id=record.object_id,
        previous_hash=record.previous_hash,
        payload=payload,
    )
    if expected_hash != record.record_hash:
        raise RuntimeError("Trust Ledger record hash verification failed")

    return TrustLedgerEventResponse(
        audit_id=record.id,
        created_at=record.created_at,
        stage=stage,
        status=status,
        payload_sha256=payload_sha256,
        object_id=record.object_id,
        correlation_id=record.correlation_id,
        previous_hash=record.previous_hash,
        record_hash=record.record_hash,
    )


def _audit_record_hash(
    *,
    object_id: str,
    previous_hash: str | None,
    payload: dict[str, object],
) -> str:
    try:
        job_id = int(object_id)
    except ValueError as exc:
        raise RuntimeError("Trust Ledger analysis object id is invalid") from exc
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
