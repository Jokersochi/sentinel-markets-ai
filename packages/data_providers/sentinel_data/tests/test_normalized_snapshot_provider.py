import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from sentinel_data.snapshot_provider import SnapshotEquityProvider


@pytest.mark.asyncio
async def test_snapshot_provider_exposes_rich_normalized_observation(tmp_path: Path) -> None:
    observed_at = datetime.now(UTC)
    session_start = observed_at.astimezone(ZoneInfo("America/New_York")).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    path = tmp_path / "market_snapshot.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "generated_at": observed_at.isoformat(),
                "market_open": True,
                "source": "alpaca_iex",
                "quotes": {
                    "SPY": {
                        "asset_class": "etf",
                        "bid": 500.0,
                        "ask": 500.1,
                        "bid_size": 100.0,
                        "ask_size": 120.0,
                        "timestamp": observed_at.isoformat(),
                        "last_trade_timestamp": observed_at.isoformat(),
                        "last_trade_price": 500.05,
                        "change_percent_24h": 1.25,
                        "day_open": 495.0,
                        "day_high": 502.0,
                        "day_low": 494.0,
                        "day_close": 500.05,
                        "day_volume": 1_000_000.0,
                        "day_vwap": 498.5,
                        "previous_close": 490.0,
                        "day_bar_timestamp": session_start.isoformat(),
                        "previous_day_bar_timestamp": (
                            session_start - timedelta(days=1)
                        ).isoformat(),
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    snapshot = await SnapshotEquityProvider(path).get_snapshot("SPY")

    assert snapshot.symbol == "SPY"
    assert snapshot.asset_class == "etf"
    assert snapshot.source == "alpaca_iex"
    assert snapshot.session_state == "open"
    assert snapshot.midpoint == pytest.approx(500.05)
    assert snapshot.bid_size == pytest.approx(100.0)
    assert snapshot.ask_size == pytest.approx(120.0)
    assert snapshot.last_trade_price == pytest.approx(500.05)
    assert snapshot.change_percent_24h == pytest.approx(1.25)
    assert snapshot.day_vwap == pytest.approx(498.5)
    assert snapshot.previous_close == pytest.approx(490.0)
    assert snapshot.quality == "high"
    assert snapshot.quality_issues == ()


@pytest.mark.asyncio
async def test_normalized_snapshot_preserves_unknown_change_instead_of_zero(tmp_path: Path) -> None:
    observed_at = datetime.now(UTC)
    path = tmp_path / "market_snapshot.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "generated_at": observed_at.isoformat(),
                "market_open": True,
                "source": "alpaca_iex",
                "quotes": {
                    "SPY": {
                        "bid": 500.0,
                        "ask": 500.1,
                        "timestamp": observed_at.isoformat(),
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    provider = SnapshotEquityProvider(path)

    snapshot = await provider.get_snapshot("SPY")

    assert snapshot.change_percent_24h is None
    assert snapshot.quality == "low"
    assert "missing_24h_change" in snapshot.quality_issues
    with pytest.raises(ValueError, match="missing 24h change"):
        await provider.get_quote("SPY")


@pytest.mark.asyncio
async def test_normalized_snapshot_rejects_non_finite_numbers(tmp_path: Path) -> None:
    observed_at = datetime.now(UTC)
    path = tmp_path / "market_snapshot.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "generated_at": observed_at.isoformat(),
                "market_open": True,
                "source": "alpaca_iex",
                "quotes": {
                    "SPY": {
                        "bid": "NaN",
                        "ask": 500.1,
                        "timestamp": observed_at.isoformat(),
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="invalid bid"):
        await SnapshotEquityProvider(path).get_snapshot("SPY")
