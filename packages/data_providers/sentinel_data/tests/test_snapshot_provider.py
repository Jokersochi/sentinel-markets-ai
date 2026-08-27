import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sentinel_data.snapshot_provider import SnapshotEquityProvider


def _write_snapshot(
    path: Path,
    *,
    timestamp: datetime,
    bid: float = 100.0,
    ask: float = 100.02,
    market_open: bool = True,
) -> None:
    payload = {
        "schema_version": 1,
        "generated_at": timestamp.isoformat(),
        "market_open": market_open,
        "source": "alpaca_iex_chatgpt_bridge",
        "quotes": {
            "SPY": {
                "bid": bid,
                "ask": ask,
                "bid_size": 10.0,
                "ask_size": 20.0,
                "timestamp": timestamp.isoformat(),
                "last_trade_timestamp": timestamp.isoformat(),
                "change_percent_24h": 1.25,
            }
        },
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


@pytest.mark.asyncio
async def test_snapshot_provider_returns_fresh_midpoint(tmp_path: Path) -> None:
    path = tmp_path / "market_snapshot.json"
    timestamp = datetime.now(UTC)
    _write_snapshot(path, timestamp=timestamp)
    provider = SnapshotEquityProvider(path)

    quote = await provider.get_quote("SPY")

    assert quote.symbol == "SPY"
    assert quote.price == pytest.approx(100.01)
    assert quote.bid == pytest.approx(100.0)
    assert quote.ask == pytest.approx(100.02)
    assert quote.bid_size == pytest.approx(10.0)
    assert quote.ask_size == pytest.approx(20.0)
    assert quote.timestamp == timestamp
    assert quote.last_trade_timestamp == timestamp
    assert quote.change_percent_24h == pytest.approx(1.25)
    assert quote.source == "alpaca_iex_chatgpt_bridge"


@pytest.mark.asyncio
async def test_snapshot_provider_rejects_stale_or_wide_quotes(tmp_path: Path) -> None:
    path = tmp_path / "market_snapshot.json"
    _write_snapshot(path, timestamp=datetime.now(UTC) - timedelta(hours=1))
    provider = SnapshotEquityProvider(path, max_age_seconds=900)
    with pytest.raises(ValueError, match="stale"):
        await provider.get_quote("SPY")

    _write_snapshot(path, timestamp=datetime.now(UTC), bid=100.0, ask=101.0)
    provider = SnapshotEquityProvider(path, max_source_spread_pct=0.0025)
    with pytest.raises(ValueError, match="spread too wide"):
        await provider.get_quote("SPY")


@pytest.mark.asyncio
async def test_snapshot_provider_rejects_closed_market(tmp_path: Path) -> None:
    path = tmp_path / "market_snapshot.json"
    _write_snapshot(path, timestamp=datetime.now(UTC), market_open=False)
    provider = SnapshotEquityProvider(path)

    with pytest.raises(RuntimeError, match="market is not open"):
        await provider.get_quote("SPY")


@pytest.mark.asyncio
async def test_snapshot_provider_reads_crypto_when_equity_market_is_closed(tmp_path: Path) -> None:
    path = tmp_path / "market_snapshot.json"
    timestamp = datetime.now(UTC)
    payload = {
        "schema_version": 2,
        "generated_at": timestamp.isoformat(),
        "market_open": False,
        "source": "alpaca_chatgpt_executable_bridge",
        "quotes": {
            "BTC/USD": {
                "bid": 80_000.0,
                "ask": 80_010.0,
                "bid_size": 0.5,
                "ask_size": 0.6,
                "timestamp": timestamp.isoformat(),
                "last_trade_timestamp": timestamp.isoformat(),
                "change_percent_24h": 2.0,
                "asset_class": "crypto",
            }
        },
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    provider = SnapshotEquityProvider(path, max_age_seconds=300, require_market_open=False)

    quote = await provider.get_quote("BTC")

    assert quote.symbol == "BTC"
    assert quote.bid == pytest.approx(80_000.0)
    assert quote.ask == pytest.approx(80_010.0)
    assert quote.bid_size == pytest.approx(0.5)
    assert quote.ask_size == pytest.approx(0.6)
    assert quote.last_trade_timestamp == timestamp
