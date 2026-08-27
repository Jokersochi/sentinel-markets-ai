from __future__ import annotations

from datetime import UTC, datetime

from sentinel_agents.lab import (
    AssetClass,
    DataQualityPolicy,
    MarketQuote,
)


NOW = datetime(2026, 8, 27, 15, 15, tzinfo=UTC)


def _quote(*, bid_size: float | None, ask_size: float | None) -> MarketQuote:
    return MarketQuote(
        symbol="BTC/USD",
        asset_class=AssetClass.CRYPTO,
        timestamp=NOW,
        bid=100.0,
        ask=100.05,
        bid_size=bid_size,
        ask_size=ask_size,
        market_open=True,
        last_trade_timestamp=NOW,
    )


def test_new_long_fails_closed_when_ask_size_missing() -> None:
    result = DataQualityPolicy().check_new_entry(
        _quote(bid_size=10.0, ask_size=None),
        NOW,
        required_quantity=0.1,
        side_is_buy=True,
    )
    assert not result.tradable
    assert result.reason == "missing_top_book_liquidity"


def test_new_short_fails_closed_when_bid_size_missing() -> None:
    result = DataQualityPolicy().check_new_entry(
        _quote(bid_size=None, ask_size=10.0),
        NOW,
        required_quantity=0.1,
        side_is_buy=False,
    )
    assert not result.tradable
    assert result.reason == "missing_top_book_liquidity"


def test_new_entry_still_allows_quantity_within_twenty_percent_of_book() -> None:
    result = DataQualityPolicy().check_new_entry(
        _quote(bid_size=10.0, ask_size=10.0),
        NOW,
        required_quantity=2.0,
        side_is_buy=True,
    )
    assert result.tradable
    assert result.reason == "ok"
