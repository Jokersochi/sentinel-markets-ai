"""Server-authoritative execution, history, and Trust Ledger read services."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from uuid import uuid4

from app.models.analysis import AnalysisJob, Report
from app.models.audit_log import AuditLog
from app.schemas.analysis import (
    AnalysisHistoryItem,
    AnalysisHistoryResponse,
    AnalysisRunResponse,
    TrustLedgerEventResponse,
    TrustLedgerResponse,
)
from app.services.analysis_persistence import (
    ANALYSIS_AUDIT_HASH_VERSION,
    AnalysisPersistenceService,
    analysis_audit_record_hash,
    legacy_analysis_audit_record_hash,
)
from app.services.market_analysis import MarketAnalysisService, asset_type_for_symbol
from sentinel_agents.pipeline import AUDIT_STAGE_ORDER
from sentinel_agents.schemas import ReportOutput
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession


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

        # Validate identity and reserve the unique key before any provider/model pipeline work.
        asset_type = asset_type_for_symbol(normalized_symbol)
        now = datetime.now(UTC)
        request_id = uuid4().hex
        job = AnalysisJob(
            request_id=request_id,
            correlation_id=_safe_correlation_id(correlation_id, fallback=request_id),
            idempotency_key=stored_key,
            owner_subject=owner_subject,
            asset_id=None,
            symbol=normalized_symbol,
            asset_type=asset_type,
            timeframe="1d",
            status="running",
            mode="demo",
            requested_at=now,
            started_at=now,
        )
        session.add(job)
        try:
            await session.flush()
        except IntegrityError:
            # PostgreSQL resolves a conflicting unique insert before reporting the violation,
            # so the winner can be loaded after rolling back this transaction.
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

        run = self._market_analysis.run_symbol_pipeline(normalized_symbol)
        result = run.result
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
        )
        if before_id is not None:
            statement = statement.where(Report.id < before_id)
        statement = statement.order_by(Report.id.desc()).limit(limit)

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
    """Expose only complete, owner-bound, hash-verified analysis audit chains."""

    @staticmethod
    async def list_events(
        session: AsyncSession,
        *,
        owner_subject: str,
        limit: int,
        before_id: int | None,
    ) -> TrustLedgerResponse:
        statement = select(AuditLog).where(
            AuditLog.actor_subject == owner_subject,
            AuditLog.object_type == "analysis_job",
            AuditLog.action.like("analysis.pipeline.%"),
        )
        if before_id is not None:
            statement = statement.where(AuditLog.id < before_id)
        statement = statement.order_by(AuditLog.id.desc()).limit(limit)

        page_records = list((await session.scalars(statement)).all())
        if not page_records:
            return TrustLedgerResponse(items=[], next_before_id=None)

        job_ids = {_job_id_from_object_id(record.object_id) for record in page_records}
        jobs = list(
            (
                await session.scalars(select(AnalysisJob).where(AnalysisJob.id.in_(job_ids)))
            ).all()
        )
        job_by_id = {job.id: job for job in jobs}
        if set(job_by_id) != job_ids:
            raise RuntimeError("Trust Ledger references a missing analysis job")

        all_records = list(
            (
                await session.scalars(
                    select(AuditLog)
                    .where(
                        AuditLog.object_type == "analysis_job",
                        AuditLog.object_id.in_({str(job_id) for job_id in job_ids}),
                        AuditLog.action.like("analysis.pipeline.%"),
                    )
                    .order_by(AuditLog.object_id, AuditLog.id)
                )
            ).all()
        )
        records_by_job: dict[int, list[AuditLog]] = {job_id: [] for job_id in job_ids}
        for record in all_records:
            records_by_job[_job_id_from_object_id(record.object_id)].append(record)

        for job_id, job in job_by_id.items():
            if job.owner_subject != owner_subject:
                raise RuntimeError("Trust Ledger ownership verification failed")
            _verify_job_chain(job, records_by_job[job_id])

        items = [_trust_event(record) for record in page_records]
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


def _job_id_from_object_id(object_id: str) -> int:
    try:
        return int(object_id)
    except ValueError as exc:
        raise RuntimeError("Trust Ledger analysis object id is invalid") from exc


def _verify_job_chain(job: AnalysisJob, records: list[AuditLog]) -> None:
    if len(records) != len(AUDIT_STAGE_ORDER):
        raise RuntimeError("Trust Ledger analysis chain is incomplete")

    previous_hash: str | None = None
    for expected_stage, record in zip(AUDIT_STAGE_ORDER, records, strict=True):
        payload = record.payload_json
        stage = payload.get("stage")
        status = payload.get("status")
        payload_sha256 = payload.get("payload_sha256")
        if record.note == ANALYSIS_AUDIT_HASH_VERSION:
            expected_hash = analysis_audit_record_hash(
                actor_subject=record.actor_subject,
                action=record.action,
                object_type=record.object_type,
                object_id=record.object_id,
                correlation_id=record.correlation_id,
                created_at=record.created_at,
                previous_hash=previous_hash,
                payload=payload,
            )
        else:
            expected_hash = legacy_analysis_audit_record_hash(
                job_id=job.id,
                previous_hash=previous_hash,
                payload=payload,
            )
        if (
            stage != expected_stage
            or not isinstance(status, str)
            or not isinstance(payload_sha256, str)
            or record.actor_subject != job.owner_subject
            or record.action != f"analysis.pipeline.{expected_stage}"
            or record.object_type != "analysis_job"
            or record.object_id != str(job.id)
            or record.correlation_id != job.correlation_id
            or record.previous_hash != previous_hash
            or record.record_hash != expected_hash
            or record.created_at < job.requested_at
        ):
            raise RuntimeError("Trust Ledger analysis chain verification failed")
        previous_hash = expected_hash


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
