"""Transactional persistence tests for deterministic pipeline results."""

from datetime import UTC, datetime
from typing import Any

import pytest
from app.models import AnalysisJob, Asset
from app.models.analysis import AgentOutputRecord, Report
from app.models.audit_log import AuditLog
from app.services.analysis_persistence import AnalysisPersistenceService
from sentinel_agents.compliance import ComplianceDecision
from sentinel_agents.pipeline import (
    DeterministicMockPipeline,
    MockAnalysisInput,
    PipelineResult,
)
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession


async def create_job(session: AsyncSession) -> AnalysisJob:
    asset = Asset(symbol="BTC", asset_type="crypto", display_name="Bitcoin")
    session.add(asset)
    await session.flush()
    job = AnalysisJob(
        request_id="pipeline-request-1",
        correlation_id="pipeline-corr-1",
        idempotency_key="pipeline-idem-1",
        owner_subject="user-1",
        asset_id=asset.id,
        symbol="BTC",
        asset_type="crypto",
        timeframe="1d",
    )
    session.add(job)
    await session.flush()
    return job


def pipeline_result() -> PipelineResult:
    request = MockAnalysisInput(
        asset="BTC",
        asset_type="crypto",
        timeframe="1d",
        as_of=datetime(2026, 9, 20, 12, 0, tzinfo=UTC),
        price_change_pct=2.4,
        volatility_pct=3.0,
        news_sentiment=0.4,
        macro_pressure=0.1,
        data_quality="medium",
        data_status="fixture",
        event_risk="medium",
        historical_sample=50,
    )
    return DeterministicMockPipeline().run(request)


def blocked_result() -> PipelineResult:
    approved = pipeline_result()
    decision = ComplianceDecision(approved=False, violations=["personal_allocation"])
    events = [
        event.model_copy(update={"status": "blocked"})
        if event.stage == "compliance_reviewed"
        else event
        for event in approved.audit_events
    ]
    return PipelineResult(
        asset=approved.asset,
        asset_type=approved.asset_type,
        timeframe=approved.timeframe,
        report=None,
        compliance=decision,
        audit_events=events,
    )


async def count_rows(session: AsyncSession, model: Any) -> int:
    value = await session.scalar(select(func.count()).select_from(model))
    return int(value or 0)


@pytest.mark.asyncio
async def test_approved_pipeline_result_persists_atomically(db_session: AsyncSession) -> None:
    job = await create_job(db_session)
    result = pipeline_result()

    report = await AnalysisPersistenceService.persist_pipeline_result(
        db_session,
        job_id=job.id,
        result=result,
    )

    assert report is not None
    assert report.id is not None
    assert job.status == "completed"
    assert job.completed_at is not None
    assert await count_rows(db_session, AgentOutputRecord) == 4
    assert await count_rows(db_session, Report) == 1
    assert await count_rows(db_session, AuditLog) == 4

    audit_events = list(
        (
            await db_session.scalars(
                select(AuditLog).where(AuditLog.object_id == str(job.id)).order_by(AuditLog.id)
            )
        ).all()
    )
    assert audit_events[0].previous_hash is None
    for previous, current in zip(audit_events[:-1], audit_events[1:], strict=True):
        assert current.previous_hash == previous.record_hash
    assert all(
        event.record_hash is not None and len(event.record_hash) == 64 for event in audit_events
    )


@pytest.mark.asyncio
async def test_exact_approved_replay_is_idempotent(db_session: AsyncSession) -> None:
    job = await create_job(db_session)
    result = pipeline_result()
    first = await AnalysisPersistenceService.persist_pipeline_result(
        db_session,
        job_id=job.id,
        result=result,
    )
    second = await AnalysisPersistenceService.persist_pipeline_result(
        db_session,
        job_id=job.id,
        result=result,
    )

    assert first is not None and second is not None
    assert first.id == second.id
    assert await count_rows(db_session, AgentOutputRecord) == 4
    assert await count_rows(db_session, Report) == 1
    assert await count_rows(db_session, AuditLog) == 4


@pytest.mark.asyncio
async def test_blocked_pipeline_result_persists_only_audit_trail(db_session: AsyncSession) -> None:
    job = await create_job(db_session)
    result = blocked_result()

    report = await AnalysisPersistenceService.persist_pipeline_result(
        db_session,
        job_id=job.id,
        result=result,
    )

    assert report is None
    assert job.status == "blocked"
    assert job.error_code == "compliance_blocked"
    assert job.error_message == "personal_allocation"
    assert await count_rows(db_session, AgentOutputRecord) == 0
    assert await count_rows(db_session, Report) == 0
    assert await count_rows(db_session, AuditLog) == 4

    replay = await AnalysisPersistenceService.persist_pipeline_result(
        db_session,
        job_id=job.id,
        result=result,
    )
    assert replay is None
    assert await count_rows(db_session, AuditLog) == 4


@pytest.mark.asyncio
async def test_pipeline_identity_mismatch_stages_nothing(db_session: AsyncSession) -> None:
    job = await create_job(db_session)
    result = pipeline_result()
    assert result.report is not None
    mismatched_report = result.report.model_copy(update={"asset": "ETH"})
    mismatched_decision = result.compliance.model_copy(
        update={"sanitized_report": mismatched_report}
    )
    mismatched = PipelineResult(
        asset="ETH",
        asset_type=result.asset_type,
        timeframe=result.timeframe,
        report=mismatched_report,
        compliance=mismatched_decision,
        audit_events=result.audit_events,
    )

    with pytest.raises(ValueError, match="does not match its AnalysisJob"):
        await AnalysisPersistenceService.persist_pipeline_result(
            db_session,
            job_id=job.id,
            result=mismatched,
        )

    assert job.status == "queued"
    assert job.started_at is None
    assert await count_rows(db_session, AgentOutputRecord) == 0
    assert await count_rows(db_session, Report) == 0
    assert await count_rows(db_session, AuditLog) == 0


@pytest.mark.asyncio
async def test_replay_rejects_incomplete_persisted_audit_trail(db_session: AsyncSession) -> None:
    job = await create_job(db_session)
    result = pipeline_result()
    await AnalysisPersistenceService.persist_pipeline_result(
        db_session,
        job_id=job.id,
        result=result,
    )
    last_audit = await db_session.scalar(
        select(AuditLog).where(AuditLog.object_id == str(job.id)).order_by(AuditLog.id.desc())
    )
    assert last_audit is not None
    await db_session.delete(last_audit)
    await db_session.flush()

    with pytest.raises(ValueError, match="persisted pipeline result is incomplete"):
        await AnalysisPersistenceService.persist_pipeline_result(
            db_session,
            job_id=job.id,
            result=result,
        )


@pytest.mark.asyncio
async def test_blocked_pipeline_identity_mismatch_stages_nothing(
    db_session: AsyncSession,
) -> None:
    job = await create_job(db_session)
    result = blocked_result().model_copy(update={"asset": "ETH"})

    with pytest.raises(ValueError, match="does not match its AnalysisJob"):
        await AnalysisPersistenceService.persist_pipeline_result(
            db_session,
            job_id=job.id,
            result=result,
        )

    assert job.status == "queued"
    assert job.started_at is None
    assert await count_rows(db_session, AgentOutputRecord) == 0
    assert await count_rows(db_session, Report) == 0
    assert await count_rows(db_session, AuditLog) == 0


@pytest.mark.asyncio
async def test_matching_standalone_report_is_not_accepted_as_complete_replay(
    db_session: AsyncSession,
) -> None:
    job = await create_job(db_session)
    result = pipeline_result()
    assert result.report is not None
    await AnalysisPersistenceService.add_report(
        db_session,
        job_id=job.id,
        output=result.report,
    )
    await db_session.flush()

    with pytest.raises(ValueError, match="persisted pipeline result is incomplete"):
        await AnalysisPersistenceService.persist_pipeline_result(
            db_session,
            job_id=job.id,
            result=result,
        )

    assert job.status == "queued"
    assert job.started_at is None
    assert await count_rows(db_session, AgentOutputRecord) == 0
    assert await count_rows(db_session, AuditLog) == 0
