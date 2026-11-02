"""Read-only snapshot endpoint never substitutes fixture or stale data."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from app.core.security import create_access_token
from app.schemas.snapshot import from_market_snapshot
from fastapi import FastAPI
from httpx import AsyncClient
from sentinel_data.snapshot_provider import SnapshotEquityProvider


def _headers() -> dict[str, str]:
    token = create_access_token({"sub": "snapshot-test", "role": "user"})
    return {"Authorization": f"Bearer {token}"}


def _write_snapshot(
    path: Path,
    *,
    observed_at: datetime,
    market_open: bool = True,
    symbol: str = "SPY",
    asset_class: str = "stock",
    bid: float = 500.0,
    ask: float = 500.1,
) -> None:
    payload = {
        "schema_version": 2,
        "generated_at": observed_at.isoformat(),
        "market_open": market_open,
        "source": "alpaca_iex_test",
        "quotes": {
            symbol: {
                "asset_class": asset_class,
                "bid": bid,
                "ask": ask,
                "bid_size": 20.0,
                "ask_size": 30.0,
                "timestamp": observed_at.isoformat(),
                "last_trade_price": (bid + ask) / 2.0,
                "last_trade_timestamp": observed_at.isoformat(),
            }
        },
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


@pytest.mark.asyncio
async def test_snapshot_requires_authentication(async_client: AsyncClient) -> None:
    result = await async_client.get("/api/v1/snapshot/SPY")
    assert result.status_code == 401


@pytest.mark.asyncio
async def test_snapshot_unconfigured_is_explicit_503(
    async_client: AsyncClient, test_app: FastAPI
) -> None:
    test_app.state.settings.paper_equity_snapshot_path = None
    result = await async_client.get("/api/v1/snapshot/SPY", headers=_headers())
    assert result.status_code == 503
    assert "fixture" not in result.text.lower()


@pytest.mark.asyncio
async def test_snapshot_returns_only_validated_current_observation(
    async_client: AsyncClient, test_app: FastAPI, tmp_path: Path
) -> None:
    path = tmp_path / "validated.json"
    _write_snapshot(path, observed_at=datetime.now(UTC))
    test_app.state.settings.paper_equity_snapshot_path = str(path)
    direct = await SnapshotEquityProvider(path).get_snapshot("SPY")
    assert direct.symbol == "SPY"
    projected = from_market_snapshot(direct)
    assert projected.symbol == "SPY"

    result = await async_client.get("/api/v1/snapshot/SPY", headers=_headers())
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["mode"] == "paper_snapshot"
    assert body["data_status"] == "current"
    assert body["symbol"] == "SPY"
    assert body["source"] == "alpaca_iex_test"
    assert body["midpoint"] == pytest.approx(500.05)
    assert body["spread_bps"] == pytest.approx((0.1 / 500.05) * 10_000)
    assert body["change_percent_24h"] is None
    assert "missing_24h_change" in body["quality_issues"]
    assert "owner_subject" not in body


@pytest.mark.asyncio
async def test_snapshot_fails_closed_for_stale_or_crossed_book(
    async_client: AsyncClient, test_app: FastAPI, tmp_path: Path
) -> None:
    path = tmp_path / "invalid.json"
    test_app.state.settings.paper_equity_snapshot_path = str(path)
    _write_snapshot(path, observed_at=datetime.now(UTC) - timedelta(hours=1))
    stale = await async_client.get("/api/v1/snapshot/SPY", headers=_headers())
    assert stale.status_code == 503
    _write_snapshot(path, observed_at=datetime.now(UTC), bid=501.0, ask=500.0)
    crossed = await async_client.get("/api/v1/snapshot/SPY", headers=_headers())
    assert crossed.status_code == 503


@pytest.mark.asyncio
async def test_snapshot_equity_requires_open_market_and_crypto_is_continuous(
    async_client: AsyncClient, test_app: FastAPI, tmp_path: Path
) -> None:
    path = tmp_path / "closed.json"
    test_app.state.settings.paper_equity_snapshot_path = str(path)
    _write_snapshot(path, observed_at=datetime.now(UTC), market_open=False)
    closed_equity = await async_client.get("/api/v1/snapshot/SPY", headers=_headers())
    assert closed_equity.status_code == 503

    _write_snapshot(
        path,
        observed_at=datetime.now(UTC),
        market_open=False,
        symbol="BTC/USD",
        asset_class="crypto",
    )
    crypto = await async_client.get("/api/v1/snapshot/BTC", headers=_headers())
    assert crypto.status_code == 200, crypto.text
    assert crypto.json()["session_state"] == "continuous"


@pytest.mark.asyncio
async def test_snapshot_rejects_mismatched_asset_class(
    async_client: AsyncClient, test_app: FastAPI, tmp_path: Path
) -> None:
    path = tmp_path / "wrong-asset.json"
    _write_snapshot(path, observed_at=datetime.now(UTC), symbol="BTC/USD", asset_class="stock")
    test_app.state.settings.paper_equity_snapshot_path = str(path)
    result = await async_client.get("/api/v1/snapshot/BTC", headers=_headers())
    assert result.status_code == 503


@pytest.mark.asyncio
async def test_snapshot_rejects_unknown_symbol_without_accessing_data(
    async_client: AsyncClient, test_app: FastAPI
) -> None:
    test_app.state.settings.paper_equity_snapshot_path = "/does/not/exist"
    result = await async_client.get("/api/v1/snapshot/NOTREAL", headers=_headers())
    assert result.status_code == 404
