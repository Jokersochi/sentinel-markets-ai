"""Regression coverage for market data provenance and non-fabricated prices."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from sentinel_data import market_snapshot
from sentinel_data.alpaca_snapshot import collect_alpaca_snapshot
from sentinel_data.snapshot_provider import SnapshotEquityProvider

NOW = datetime(2026, 10, 2, 15, 0, tzinfo=UTC)
DAY_START = datetime(2026, 10, 2, 4, 0, tzinfo=UTC)
PREVIOUS_START = datetime(2026, 10, 1, 4, 0, tzinfo=UTC)


def test_provider_neutral_snapshot_forbids_zero_optional_prices() -> None:
    valid = market_snapshot.MarketSnapshot(
        symbol="SPY",
        asset_class="unknown",
        source="alpaca_iex",
        observed_at=NOW,
        stale_after=NOW + timedelta(minutes=1),
        session_state="open",
        bid=500.0,
        ask=500.1,
    )
    with pytest.raises(ValueError, match="must be finite and positive"):
        replace(valid, last_trade_price=0.0)
    with pytest.raises(ValueError, match="must be finite and positive"):
        replace(valid, day_open=0.0)
    with pytest.raises(ValueError, match="must be finite and positive"):
        replace(valid, day_high=0.0)
    with pytest.raises(ValueError, match="must be finite and positive"):
        replace(valid, day_low=0.0)
    with pytest.raises(ValueError, match="must be finite and positive"):
        replace(valid, day_close=0.0)
    with pytest.raises(ValueError, match="must be finite and positive"):
        replace(valid, day_vwap=0.0)
    with pytest.raises(ValueError, match="must be finite and positive"):
        replace(valid, previous_close=0.0)
    assert replace(valid, bid_size=0.0, ask_size=0.0, day_volume=0.0).bid_size == 0.0


def test_equity_bar_session_dates_are_verified_or_degraded() -> None:
    status = market_snapshot.equity_bar_session_status
    assert (
        status(observed_at=NOW, day_bar_at=DAY_START, previous_day_bar_at=PREVIOUS_START)
        == "verified"
    )
    assert (
        status(observed_at=NOW, day_bar_at=None, previous_day_bar_at=PREVIOUS_START) == "unverified"
    )
    assert (
        status(
            observed_at=NOW,
            day_bar_at=DAY_START - timedelta(days=1),
            previous_day_bar_at=PREVIOUS_START - timedelta(days=1),
        )
        == "invalid"
    )


def _mock_collector_response(
    *,
    last_trade_at: datetime,
    day_bar_at: datetime | None,
    previous_day_bar_at: datetime | None,
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v2/clock":
            return httpx.Response(200, json={"is_open": True})
        return httpx.Response(
            200,
            json={
                "snapshots": {
                    "SPY": {
                        "latestQuote": {
                            "bp": 500.0,
                            "ap": 500.1,
                            "bs": 100,
                            "as": 100,
                            "t": NOW.isoformat(),
                        },
                        "latestTrade": {"p": 500.05, "t": last_trade_at.isoformat()},
                        "dailyBar": {
                            "o": 498.0,
                            "h": 501.0,
                            "l": 497.0,
                            "c": 500.05,
                            "v": 1000,
                            "vw": 499.0,
                            **({"t": day_bar_at.isoformat()} if day_bar_at is not None else {}),
                        },
                        "prevDailyBar": {
                            "c": 490.0,
                            **(
                                {"t": previous_day_bar_at.isoformat()}
                                if previous_day_bar_at is not None
                                else {}
                            ),
                        },
                    }
                }
            },
        )

    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_alpaca_collector_rejects_future_trade_timestamp() -> None:
    async with httpx.AsyncClient(
        transport=_mock_collector_response(
            last_trade_at=NOW + timedelta(minutes=10),
            day_bar_at=DAY_START,
            previous_day_bar_at=PREVIOUS_START,
        )
    ) as client:
        result = await collect_alpaca_snapshot(
            api_key="fake", secret_key="fake", symbols=["SPY"], client=client, now=NOW
        )
    assert result["quotes"] == {}
    assert result["observability"]["rejected_symbols"]["SPY"] == "future_last_trade_timestamp"


@pytest.mark.asyncio
async def test_alpaca_collector_never_derives_change_from_stale_daily_bar() -> None:
    async with httpx.AsyncClient(
        transport=_mock_collector_response(
            last_trade_at=NOW,
            day_bar_at=DAY_START - timedelta(days=1),
            previous_day_bar_at=PREVIOUS_START - timedelta(days=1),
        )
    ) as client:
        result = await collect_alpaca_snapshot(
            api_key="fake", secret_key="fake", symbols=["SPY"], client=client, now=NOW
        )
    quote = result["quotes"]["SPY"]
    assert quote["bid"] == 500.0
    assert quote["change_percent_24h"] is None
    assert quote["day_close"] is None
    assert quote["previous_close"] is None
    assert quote["day_bar_timestamp"] == (DAY_START - timedelta(days=1)).isoformat()


@pytest.mark.asyncio
async def test_handoff_rejects_invalid_daily_bar_change_but_keeps_book(tmp_path: Path) -> None:
    path = tmp_path / "snapshot.json"
    observed_at = datetime.now(UTC)
    stale_day = observed_at - timedelta(days=3)
    payload = {
        "schema_version": 1,
        "market_open": True,
        "source": "alpaca_iex",
        "quotes": {
            "SPY": {
                "bid": 500.0,
                "ask": 500.1,
                "timestamp": observed_at.isoformat(),
                "change_percent_24h": 2.0,
                "day_open": 495.0,
                "day_high": 502.0,
                "day_low": 494.0,
                "day_close": 500.05,
                "day_volume": 1000.0,
                "previous_close": 490.0,
                "day_bar_timestamp": stale_day.isoformat(),
                "previous_day_bar_timestamp": (stale_day - timedelta(days=1)).isoformat(),
            }
        },
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    provider = SnapshotEquityProvider(path)
    snapshot = await provider.get_snapshot("SPY")
    assert snapshot.bid == 500.0
    assert snapshot.change_percent_24h is None
    assert snapshot.quality == "low"
    assert "invalid_daily_bar_sessions" in snapshot.quality_issues
    assert snapshot.day_bar_at == stale_day
    with pytest.raises(ValueError, match="missing 24h change"):
        await provider.get_quote("SPY")


@pytest.mark.asyncio
async def test_handoff_missing_bar_timestamps_cannot_be_high_quality(tmp_path: Path) -> None:
    path = tmp_path / "snapshot.json"
    now = datetime.now(UTC)
    payload = {
        "schema_version": 1,
        "market_open": True,
        "source": "alpaca_iex",
        "quotes": {
            "SPY": {
                "bid": 500.0,
                "ask": 500.1,
                "bid_size": 100.0,
                "ask_size": 100.0,
                "timestamp": now.isoformat(),
                "last_trade_timestamp": now.isoformat(),
                "last_trade_price": 500.05,
                "change_percent_24h": 2.0,
                "day_open": 495.0,
                "day_high": 502.0,
                "day_low": 494.0,
                "day_close": 500.05,
                "day_volume": 1000.0,
                "previous_close": 490.0,
            }
        },
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    snapshot = await SnapshotEquityProvider(path).get_snapshot("SPY")
    assert snapshot.quality == "medium"
    assert "unverified_daily_bar_sessions" in snapshot.quality_issues
