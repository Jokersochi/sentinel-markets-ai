"""Read-only paper Trust Ledger API tests."""

from app.core.security import create_access_token
from app.models.paper_ledger import paper_ledger_events
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


async def seed_ledger(db_session: AsyncSession) -> None:
    first_hash = "a" * 64
    second_hash = "b" * 64
    third_hash = "c" * 64
    await db_session.execute(
        paper_ledger_events.insert(),
        [
            {
                "timestamp": "2026-08-17T06:00:00+00:00",
                "version": "v2.8",
                "event_type": "OPEN",
                "payload_json": '{"price":100.0,"symbol":"BTC"}',
                "previous_hash": "GENESIS",
                "record_hash": first_hash,
            },
            {
                "timestamp": "2026-08-17T06:10:00+00:00",
                "version": "v2.8",
                "event_type": "STOP_TIGHTENED",
                "payload_json": '{"new_stop":99.0,"symbol":"BTC"}',
                "previous_hash": first_hash,
                "record_hash": second_hash,
            },
            {
                "timestamp": "2026-08-17T06:20:00+00:00",
                "version": "v2.8",
                "event_type": "STOP_CLOSE",
                "payload_json": '{"realized_pnl":1.5,"symbol":"BTC"}',
                "previous_hash": second_hash,
                "record_hash": third_hash,
            },
        ],
    )
    await db_session.flush()


def owner_headers() -> dict[str, str]:
    token = create_access_token({"sub": "owner@localhost", "role": "owner"})
    return {"Authorization": f"Bearer {token}"}


async def test_paper_runtime_routes_require_owner(async_client: AsyncClient) -> None:
    for route in ("/paper/status", "/paper/ledger", "/paper/account/ledger"):
        assert (await async_client.get(f"/api/v1{route}")).status_code == 401
        token = create_access_token({"sub": "other", "role": "subscriber"})
        response = await async_client.get(
            f"/api/v1{route}", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 403


async def test_empty_paper_ledger_is_honest_empty_state(async_client: AsyncClient) -> None:
    response = await async_client.get("/api/v1/paper/ledger", headers=owner_headers())

    assert response.status_code == 200
    assert response.json() == {
        "mode": "paper",
        "real_orders_enabled": False,
        "events": [],
        "has_more": False,
        "next_before_sequence": None,
    }


async def test_paper_ledger_returns_exact_persisted_evidence_newest_first(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    await seed_ledger(db_session)

    response = await async_client.get("/api/v1/paper/ledger?limit=2", headers=owner_headers())

    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "paper"
    assert body["real_orders_enabled"] is False
    assert [item["event_type"] for item in body["events"]] == ["STOP_CLOSE", "STOP_TIGHTENED"]
    assert body["events"][0]["payload_json"] == '{"realized_pnl":1.5,"symbol":"BTC"}'
    assert body["events"][0]["previous_hash"] == "b" * 64
    assert body["events"][0]["record_hash"] == "c" * 64
    assert body["has_more"] is True
    assert body["next_before_sequence"] == 2


async def test_paper_ledger_pagination_preserves_sequence_boundary(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    await seed_ledger(db_session)

    response = await async_client.get(
        "/api/v1/paper/ledger?limit=2&before_sequence=2", headers=owner_headers()
    )

    assert response.status_code == 200
    body = response.json()
    assert [item["sequence"] for item in body["events"]] == [1]
    assert body["events"][0]["previous_hash"] == "GENESIS"
    assert body["has_more"] is False
    assert body["next_before_sequence"] is None


async def test_paper_ledger_enforces_bounded_page_size(async_client: AsyncClient) -> None:
    response = await async_client.get("/api/v1/paper/ledger?limit=101", headers=owner_headers())

    assert response.status_code == 422
