"""Persistence tests for canonical analysis/report/ledger models."""

import pytest
from app.models import AnalysisJob, Asset, Signal
from app.services.analysis_persistence import AnalysisPersistenceService, AuditLogService
from sentinel_agents.schemas import AgentOutput, QualityLabel, ReportOutput
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession


async def create_job(
    session: AsyncSession,
    *,
    request_id: str = "request-1",
    idempotency_key: str = "idem-1",
) -> tuple[Asset, AnalysisJob]:
    asset = Asset(symbol="BTC", asset_type="crypto", display_name="Bitcoin")
    session.add(asset)
    await session.flush()

    job = AnalysisJob(
        request_id=request_id,
        correlation_id="corr-1",
        idempotency_key=idempotency_key,
        owner_subject="user-1",
        asset_id=asset.id,
        symbol=asset.symbol,
        asset_type=asset.asset_type,
    )
    session.add(job)
    await session.flush()
    return asset, job


@pytest.mark.asyncio
async def test_analysis_job_idempotency_key_is_unique(db_session: AsyncSession) -> None:
    asset, _ = await create_job(db_session)
    duplicate = AnalysisJob(
        request_id="request-2",
        correlation_id="corr-2",
        idempotency_key="idem-1",
        owner_subject="user-1",
        asset_id=asset.id,
        symbol=asset.symbol,
        asset_type=asset.asset_type,
    )
    db_session.add(duplicate)

    with pytest.raises(IntegrityError):
        await db_session.flush()


@pytest.mark.asyncio
async def test_validated_agent_and_report_payloads_persist(db_session: AsyncSession) -> None:
    _, job = await create_job(db_session)
    agent_output = AgentOutput(
        agent_name="price_agent",
        asset="BTC",
        asset_type="crypto",
        signal="neutral",
        confidence=0.5,
        risk_score=45,
        summary="No strong directional edge.",
        data_quality="medium",
        model_version="mock-v1",
        prompt_version="price-v1",
    )
    agent_record = await AnalysisPersistenceService.add_agent_output(
        db_session,
        job_id=job.id,
        output=agent_output,
        latency_ms=12,
    )

    quality = QualityLabel(
        data_quality="medium",
        agent_agreement=0.5,
        historical_sample=40,
        event_risk="medium",
        confidence_cap=0.6,
        reasons=["agents partially disagree"],
    )
    report_output = ReportOutput(
        asset="BTC",
        asset_type="crypto",
        stance="mixed",
        confidence=0.5,
        risk_score=50,
        quality_label=quality,
        summary="Mixed evidence; no strong scenario is asserted.",
        agent_outputs=[agent_output],
        data_status="fixture",
        disclaimer="Not individual investment advice.",
    )
    report = await AnalysisPersistenceService.add_report(
        db_session,
        job_id=job.id,
        output=report_output,
    )
    await db_session.flush()

    assert agent_record.id is not None
    assert agent_record.output_json["model_version"] == "mock-v1"
    assert report.id is not None
    assert report.owner_subject == "user-1"
    assert report.asset_id == job.asset_id
    quality_payload = report.output_json["quality_label"]
    assert isinstance(quality_payload, dict)
    assert quality_payload["confidence_cap"] == 0.6
    assert report.disclaimer == "Not individual investment advice."


@pytest.mark.asyncio
async def test_report_identity_must_match_referenced_job(db_session: AsyncSession) -> None:
    _, job = await create_job(db_session)
    mismatched = ReportOutput(
        asset="ETH",
        asset_type="crypto",
        stance="neutral",
        confidence=0.4,
        risk_score=50,
        quality_label=QualityLabel(
            data_quality="medium",
            agent_agreement=0.5,
            event_risk="medium",
            confidence_cap=0.5,
        ),
        summary="This payload must not be attached to a BTC job.",
        data_status="fixture",
        disclaimer="Not individual investment advice.",
    )

    with pytest.raises(ValueError, match="does not match its AnalysisJob"):
        await AnalysisPersistenceService.add_report(
            db_session,
            job_id=job.id,
            output=mismatched,
        )


@pytest.mark.asyncio
async def test_signal_public_hash_is_unique(db_session: AsyncSession) -> None:
    asset, job = await create_job(db_session)
    report_output = ReportOutput(
        asset="BTC",
        asset_type="crypto",
        stance="neutral",
        confidence=0.4,
        risk_score=55,
        quality_label=QualityLabel(
            data_quality="medium",
            agent_agreement=0.5,
            event_risk="medium",
            confidence_cap=0.5,
        ),
        summary="Neutral fixture report.",
        data_status="fixture",
        disclaimer="Not individual investment advice.",
    )
    report = await AnalysisPersistenceService.add_report(
        db_session,
        job_id=job.id,
        output=report_output,
    )
    await db_session.flush()

    first = Signal(
        report_id=report.id,
        asset_id=asset.id,
        symbol="BTC",
        stance="neutral",
        confidence=0.4,
        risk_score=55,
        public_hash="a" * 64,
        is_public=True,
    )
    second = Signal(
        report_id=report.id,
        asset_id=asset.id,
        symbol="BTC",
        stance="neutral",
        confidence=0.4,
        risk_score=55,
        public_hash="a" * 64,
        is_public=True,
    )
    db_session.add_all([first, second])

    with pytest.raises(IntegrityError):
        await db_session.flush()


@pytest.mark.asyncio
async def test_audit_service_exposes_append_only_write_api(db_session: AsyncSession) -> None:
    event = AuditLogService.append(
        db_session,
        actor_subject="user-1",
        action="analysis.report.created",
        object_type="report",
        object_id="report-1",
        correlation_id="corr-1",
        payload={"mode": "demo"},
    )
    await db_session.flush()

    assert event.id is not None
    assert event.payload_json == {"mode": "demo"}
    assert not hasattr(AuditLogService, "update")
    assert not hasattr(AuditLogService, "delete")
