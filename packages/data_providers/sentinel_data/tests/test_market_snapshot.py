from datetime import UTC, datetime, timedelta

import pytest
from sentinel_data import market_snapshot


NOW = datetime(2026, 10, 3, 0, 0, tzinfo=UTC)


def test_market_snapshot_derives_midpoint_spread_and_freshness() -> None:
    snapshot = market_snapshot.MarketSnapshot(
        symbol="SPY",
        asset_class="etf",
        source="alpaca_iex",
        observed_at=NOW,
        stale_after=NOW + timedelta(minutes=2),
        session_state="open",
        bid=500.0,
        ask=500.1,
        quality="high",
    )

    assert snapshot.midpoint == pytest.approx(500.05)
    assert snapshot.spread_bps == pytest.approx((0.1 / 500.05) * 10_000)
    assert snapshot.age_seconds(NOW + timedelta(seconds=30)) == pytest.approx(30.0)
    assert snapshot.is_stale(NOW + timedelta(minutes=1)) is False
    assert snapshot.is_stale(NOW + timedelta(minutes=3)) is True


def test_market_snapshot_rejects_crossed_book_and_naive_timestamps() -> None:
    with pytest.raises(ValueError, match="positive and non-crossed"):
        market_snapshot.MarketSnapshot(
            symbol="SPY",
            asset_class="etf",
            source="alpaca_iex",
            observed_at=NOW,
            stale_after=NOW + timedelta(minutes=1),
            session_state="open",
            bid=501.0,
            ask=500.0,
        )

    with pytest.raises(ValueError, match="observed_at must include timezone"):
        market_snapshot.MarketSnapshot(
            symbol="SPY",
            asset_class="etf",
            source="alpaca_iex",
            observed_at=datetime(2026, 10, 3),
            stale_after=NOW + timedelta(minutes=1),
            session_state="open",
            bid=500.0,
            ask=500.1,
        )


def test_market_snapshot_rejects_non_finite_values_and_impossible_ohlc() -> None:
    with pytest.raises(ValueError, match="finite"):
        market_snapshot.MarketSnapshot(
            symbol="SPY",
            asset_class="etf",
            source="alpaca_iex",
            observed_at=NOW,
            stale_after=NOW + timedelta(minutes=1),
            session_state="open",
            bid=float("nan"),
            ask=500.1,
        )

    with pytest.raises(ValueError, match="day_open must be within"):
        market_snapshot.MarketSnapshot(
            symbol="SPY",
            asset_class="etf",
            source="alpaca_iex",
            observed_at=NOW,
            stale_after=NOW + timedelta(minutes=1),
            session_state="open",
            bid=500.0,
            ask=500.1,
            day_low=495.0,
            day_high=505.0,
            day_open=510.0,
            day_close=500.0,
        )


def test_structural_quality_is_completeness_not_forecast_confidence() -> None:
    high = market_snapshot.structural_quality(
        bid_size=100.0,
        ask_size=120.0,
        last_trade_at=NOW,
        last_trade_price=500.05,
        change_percent_24h=1.2,
        daily_bar_complete=True,
    )
    medium = market_snapshot.structural_quality(
        bid_size=None,
        ask_size=None,
        last_trade_at=NOW,
        last_trade_price=500.05,
        change_percent_24h=1.2,
        daily_bar_complete=False,
    )
    low = market_snapshot.structural_quality(
        bid_size=None,
        ask_size=None,
        last_trade_at=None,
        last_trade_price=None,
        change_percent_24h=None,
        daily_bar_complete=False,
    )

    assert high == ("high", ())
    assert medium == ("medium", ("missing_top_book_size", "incomplete_daily_bar"))
    assert low[0] == "low"
    assert set(low[1]) == {
        "missing_top_book_size",
        "missing_last_trade_timestamp",
        "missing_last_trade_price",
        "missing_24h_change",
        "incomplete_daily_bar",
    }
