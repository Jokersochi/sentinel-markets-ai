from datetime import UTC, datetime, timedelta
from typing import Any

from app.api.v1.system import _worker_status
from app.core.config import Settings
from app.core.security import create_access_token
from app.main import create_app
from fastapi.testclient import TestClient
from pytest import MonkeyPatch


class FakeRedis:
    async def hgetall(self, _key: str) -> dict[bytes, bytes]:
        return {
            b"state": b"ready",
            b"checked_at": datetime.now(UTC).isoformat().encode(),
            b"last_outcome": b"paper_pilot_completed",
        }

    async def aclose(self) -> None:
        return None


def test_worker_status_rejects_stale_heartbeat() -> None:
    now = datetime(2026, 8, 12, 12, 0, tzinfo=UTC)
    status = _worker_status(
        {"state": "ready", "checked_at": (now - timedelta(seconds=181)).isoformat()},
        now=now,
    )

    assert status.state == "offline"


def test_system_status_is_owner_only() -> None:
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/api/v1/system/status")

    assert response.status_code == 401


def test_system_status_reports_paper_lock(monkeypatch: MonkeyPatch) -> None:
    def fake_from_url(_url: str, *args: Any, **kwargs: Any) -> FakeRedis:
        return FakeRedis()

    monkeypatch.setattr("app.api.v1.system.aioredis.Redis.from_url", fake_from_url)
    client = TestClient(create_app(Settings(environment="test")))
    token = create_access_token({"sub": "owner@localhost", "role": "owner"})

    response = client.get(
        "/api/v1/system/status",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["trading_mode"] == "paper"
    assert body["real_trading_allowed"] is False
    assert body["worker"]["state"] == "ready"
    assert body["limits"] == {
        "profile": "PAPER_AGGRESSIVE_1000",
        "initial_capital_usd": 1000.0,
        "daily_stop_usd": 100.0,
        "max_drawdown_usd": 150.0,
        "max_position_percent": 20.0,
        "max_open_positions": 3,
    }
