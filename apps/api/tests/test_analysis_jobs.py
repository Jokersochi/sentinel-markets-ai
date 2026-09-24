"""API integration tests for persisted deterministic analysis jobs."""

from typing import Any

import pytest
from app.api.v1.auth import get_current_subject
from app.models import AnalysisJob, Asset
from app.models.analysis import AgentOutputRecord, Report
from app.models.audit_log import AuditLog
from app.services.analysis_job_handler import AnalysisJobHandler
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession


async def _count_rows(session: AsyncSession, model: type[Any]) -> int:
    count = await session.scalar(select(func.count()).select_from(model))
    return int(count or 0)


@pytest.mark.asyncio
async def test_analysis_job_endpoint_persists_and_replays_the_same_report(
    async_client: AsyncClient,
    db_session: AsyncSession,
    test_app: FastAPI,
) -> None:
    test_app.state.settings.demo_mode = True
    test_app.dependency_overrides[get_current_subject] = lambda: "user-1"
    headers = {
        "Idempotency-Key": "demo-analysis-btc-001",
        "X-Correlation-ID": "trace-demo-btc-001",
    }
    payload = {"symbol": " btc ", "timeframe": "1d"}

    first = await async_client.post("/api/v1/analysis/jobs", json=payload, headers=headers)

    assert first.status_code == 200
    body = first.json()
    assert body["status"] == "completed"
    assert body["mode"] == "demo"
    assert body["correlation_id"] == "trace-demo-btc-001"
    assert first.headers["x-correlation-id"] == "trace-demo-btc-001"
    assert body["report"]["asset"] == "BTC"
    assert body["report"]["data_status"] == "fixture"
    assert body["report"]["quality_label"]["data_quality"] == "medium"
    assert body["report"]["confidence"] <= body["report"]["quality_label"]["confidence_cap"]
    assert body["report"]["disclaimer"]
    public_demo = await async_client.get("/api/v1/analyze/BTC")
    assert public_demo.status_code == 200
    assert body["report"]["stance"] == public_demo.json()["stance"]
    assert body["report"]["risk_score"] == public_demo.json()["risk_score"]
    assert body["report"]["confidence"] == public_demo.json()["confidence"]
    assert await _count_rows(db_session, AnalysisJob) == 1
    assert await _count_rows(db_session, Asset) == 1
    assert await _count_rows(db_session, AgentOutputRecord) == 4
    assert await _count_rows(db_session, Report) == 1
    assert await _count_rows(db_session, AuditLog) == 4

    replay = await async_client.post(
        "/api/v1/analysis/jobs",
        json={"symbol": "BTC", "timeframe": "1d"},
        headers=headers,
    )

    assert replay.status_code == 200
    assert replay.json()["job_id"] == body["job_id"]
    assert replay.json()["report"]["report_id"] == body["report"]["report_id"]
    assert await _count_rows(db_session, AnalysisJob) == 1
    assert await _count_rows(db_session, AgentOutputRecord) == 4
    assert await _count_rows(db_session, Report) == 1
    assert await _count_rows(db_session, AuditLog) == 4


@pytest.mark.asyncio
async def test_analysis_job_idempotency_key_cannot_change_asset(
    async_client: AsyncClient,
    test_app: FastAPI,
) -> None:
    test_app.state.settings.demo_mode = True
    test_app.dependency_overrides[get_current_subject] = lambda: "user-1"
    headers = {"Idempotency-Key": "demo-analysis-reused-key"}

    first = await async_client.post(
        "/api/v1/analysis/jobs",
        json={"symbol": "BTC"},
        headers=headers,
    )
    conflict = await async_client.post(
        "/api/v1/analysis/jobs",
        json={"symbol": "ETH"},
        headers=headers,
    )

    assert first.status_code == 200
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "http_error"


@pytest.mark.asyncio
async def test_analysis_job_endpoint_is_disabled_outside_demo_mode(
    async_client: AsyncClient,
    db_session: AsyncSession,
    test_app: FastAPI,
) -> None:
    test_app.dependency_overrides[get_current_subject] = lambda: "user-1"

    response = await async_client.post(
        "/api/v1/analysis/jobs",
        json={"symbol": "BTC"},
        headers={"Idempotency-Key": "demo-analysis-disabled"},
    )

    assert response.status_code == 503
    assert await _count_rows(db_session, AnalysisJob) == 0


@pytest.mark.asyncio
async def test_analysis_job_rejects_symbols_outside_mock_universe(
    async_client: AsyncClient,
    test_app: FastAPI,
) -> None:
    test_app.state.settings.demo_mode = True
    test_app.dependency_overrides[get_current_subject] = lambda: "user-1"

    response = await async_client.post(
        "/api/v1/analysis/jobs",
        json={"symbol": "UNKNOWN"},
        headers={"Idempotency-Key": "demo-analysis-unknown"},
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_analysis_job_rejects_unavailable_timeframes(
    async_client: AsyncClient,
    test_app: FastAPI,
) -> None:
    test_app.state.settings.demo_mode = True
    test_app.dependency_overrides[get_current_subject] = lambda: "user-1"

    response = await async_client.post(
        "/api/v1/analysis/jobs",
        json={"symbol": "BTC", "timeframe": "4h"},
        headers={"Idempotency-Key": "demo-analysis-bad-timeframe"},
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_analysis_handler_does_not_commit_the_callers_transaction(
    db_session: AsyncSession,
) -> None:
    execution = await AnalysisJobHandler().submit(
        db_session,
        owner_subject="user-1",
        correlation_id="trace-handler-no-commit",
        symbol="BTC",
        timeframe="1d",
        idempotency_key="handler-no-commit-test",
    )

    assert execution.job.status == "completed"
    assert db_session.in_transaction()
