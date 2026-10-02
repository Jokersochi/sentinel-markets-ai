"""Authenticated persistent-analysis and Trust Ledger API regressions."""

from datetime import timedelta
from typing import Any

import pytest
from app.core.security import create_access_token
from app.models.analysis import AgentOutputRecord, AnalysisJob, Report
from app.models.audit_log import AuditLog
from app.services.analysis_execution import TrustLedgerService
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession


def auth_headers(subject: str, *, idempotency_key: str | None = None) -> dict[str, str]:
    token = create_access_token(
        {"sub": subject, "role": "subscriber"},
        timedelta(minutes=5),
    )
    headers = {"Authorization": f"Bearer {token}"}
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
    return headers


async def count_rows(session: AsyncSession, model: Any) -> int:
    value = await session.scalar(select(func.count()).select_from(model))
    return int(value or 0)


async def test_persistent_analysis_requires_authentication(async_client: AsyncClient) -> None:
    response = await async_client.post(
        "/api/v1/analysis/BTC",
        headers={"Idempotency-Key": "analysis-key-0001"},
    )

    assert response.status_code == 401


async def test_persistent_analysis_requires_idempotency_key(async_client: AsyncClient) -> None:
    response = await async_client.post(
        "/api/v1/analysis/BTC",
        headers=auth_headers("user-alpha"),
    )

    assert response.status_code == 422


async def test_persistent_analysis_is_idempotent_and_persists_full_pipeline(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    raw_key = "analysis-key-0002"
    headers = auth_headers("user-alpha", idempotency_key=raw_key)

    first = await async_client.post("/api/v1/analysis/BTC", headers=headers)
    second = await async_client.post("/api/v1/analysis/btc", headers=headers)

    assert first.status_code == 200
    assert second.status_code == 200
    first_body = first.json()
    second_body = second.json()
    assert first_body["status"] == "completed"
    assert first_body["mode"] == "demo"
    assert first_body["report"]["data_status"] == "fixture"
    assert first_body["job_id"] == second_body["job_id"]
    assert first_body["report_id"] == second_body["report_id"]
    assert first_body["request_id"] == second_body["request_id"]
    assert await count_rows(db_session, AnalysisJob) == 1
    assert await count_rows(db_session, AgentOutputRecord) == 4
    assert await count_rows(db_session, Report) == 1
    assert await count_rows(db_session, AuditLog) == 4

    job = await db_session.scalar(select(AnalysisJob))
    assert job is not None
    assert job.owner_subject == "user-alpha"
    assert job.idempotency_key != raw_key
    assert len(job.idempotency_key) == 64


async def test_persistent_analysis_accepts_slash_containing_symbols(
    async_client: AsyncClient,
) -> None:
    response = await async_client.post(
        "/api/v1/analysis/XAU/USD",
        headers=auth_headers("user-alpha", idempotency_key="slash-symbol-key"),
    )

    assert response.status_code == 200
    assert response.json()["report"]["asset"] == "XAU/USD"


async def test_reusing_idempotency_key_for_different_symbol_conflicts(
    async_client: AsyncClient,
) -> None:
    headers = auth_headers("user-alpha", idempotency_key="analysis-key-0003")

    first = await async_client.post("/api/v1/analysis/BTC", headers=headers)
    conflict = await async_client.post("/api/v1/analysis/ETH", headers=headers)

    assert first.status_code == 200
    assert conflict.status_code == 409
    assert "different analysis request" in conflict.json()["error"]["message"]


async def test_same_client_idempotency_key_is_isolated_by_subject(
    async_client: AsyncClient,
) -> None:
    key = "shared-client-key"

    alpha = await async_client.post(
        "/api/v1/analysis/BTC",
        headers=auth_headers("user-alpha", idempotency_key=key),
    )
    beta = await async_client.post(
        "/api/v1/analysis/BTC",
        headers=auth_headers("user-beta", idempotency_key=key),
    )

    assert alpha.status_code == 200
    assert beta.status_code == 200
    assert alpha.json()["job_id"] != beta.json()["job_id"]
    assert alpha.json()["report_id"] != beta.json()["report_id"]


async def test_analysis_history_is_isolated_by_authenticated_subject(
    async_client: AsyncClient,
) -> None:
    await async_client.post(
        "/api/v1/analysis/BTC",
        headers=auth_headers("user-alpha", idempotency_key="history-alpha-key"),
    )
    await async_client.post(
        "/api/v1/analysis/ETH",
        headers=auth_headers("user-beta", idempotency_key="history-beta-key"),
    )

    alpha = await async_client.get(
        "/api/v1/analysis/history",
        headers=auth_headers("user-alpha"),
    )
    beta = await async_client.get(
        "/api/v1/analysis/history",
        headers=auth_headers("user-beta"),
    )

    assert alpha.status_code == 200
    assert beta.status_code == 200
    assert [item["symbol"] for item in alpha.json()["items"]] == ["BTC"]
    assert [item["symbol"] for item in beta.json()["items"]] == ["ETH"]
    assert alpha.json()["items"][0]["mode"] == "demo"
    assert alpha.json()["items"][0]["data_status"] == "fixture"


async def test_trust_ledger_is_subject_scoped_and_preserves_hash_chain(
    async_client: AsyncClient,
) -> None:
    alpha_run = await async_client.post(
        "/api/v1/analysis/BTC",
        headers=auth_headers("user-alpha", idempotency_key="ledger-alpha-key"),
    )
    await async_client.post(
        "/api/v1/analysis/ETH",
        headers=auth_headers("user-beta", idempotency_key="ledger-beta-key"),
    )

    response = await async_client.get(
        "/api/v1/audit/events",
        headers=auth_headers("user-alpha"),
    )

    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 4
    assert {item["object_id"] for item in items} == {str(alpha_run.json()["job_id"])}
    assert {item["stage"] for item in items} == {
        "input_validated",
        "agents_completed",
        "report_synthesized",
        "compliance_reviewed",
    }
    assert all(len(item["record_hash"]) == 64 for item in items)
    assert all(len(item["payload_sha256"]) == 64 for item in items)

    # Feed is newest-first, so each newer event points at the next older record hash.
    for newer, older in zip(items[:-1], items[1:], strict=True):
        assert newer["previous_hash"] == older["record_hash"]
    assert items[-1]["previous_hash"] is None


async def test_trust_ledger_rejects_reassigned_owner_metadata(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    await async_client.post(
        "/api/v1/analysis/BTC",
        headers=auth_headers("user-alpha", idempotency_key="owner-tamper-key"),
    )
    event = await db_session.scalar(select(AuditLog).order_by(AuditLog.id))
    assert event is not None
    event.actor_subject = "user-beta"
    await db_session.flush()

    with pytest.raises(RuntimeError, match="ownership verification failed"):
        await TrustLedgerService.list_events(
            db_session,
            owner_subject="user-beta",
            limit=50,
            before_id=None,
        )


async def test_trust_ledger_rejects_deleted_middle_event(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    await async_client.post(
        "/api/v1/analysis/BTC",
        headers=auth_headers("user-alpha", idempotency_key="chain-gap-key"),
    )
    events = list((await db_session.scalars(select(AuditLog).order_by(AuditLog.id))).all())
    assert len(events) == 4
    await db_session.delete(events[1])
    await db_session.flush()

    with pytest.raises(RuntimeError, match="chain is incomplete"):
        await TrustLedgerService.list_events(
            db_session,
            owner_subject="user-alpha",
            limit=50,
            before_id=None,
        )


async def test_unknown_symbol_creates_no_analysis_records(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    response = await async_client.post(
        "/api/v1/analysis/UNKNOWN",
        headers=auth_headers("user-alpha", idempotency_key="unknown-symbol-key"),
    )

    assert response.status_code == 404
    assert await count_rows(db_session, AnalysisJob) == 0
    assert await count_rows(db_session, Report) == 0
    assert await count_rows(db_session, AuditLog) == 0
