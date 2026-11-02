import datetime as dt

import sentinel_agents.lab as lab

NOW = dt.datetime(2026, 8, 27, 15, 15, tzinfo=dt.UTC)


def _quote(*, bid_size: float | None, ask_size: float | None) -> lab.MarketQuote:
    return lab.MarketQuote(
        symbol="BTC/USD",
        asset_class=lab.AssetClass.CRYPTO,
        timestamp=NOW,
        bid=100.0,
        ask=100.05,
        bid_size=bid_size,
        ask_size=ask_size,
        market_open=True,
        last_trade_timestamp=NOW,
    )


def test_new_long_fails_closed_when_ask_size_missing() -> None:
    result = lab.DataQualityPolicy().check_new_entry(
        _quote(bid_size=10.0, ask_size=None),
        NOW,
        required_quantity=0.1,
        side_is_buy=True,
    )
    assert not result.tradable
    assert result.reason == "missing_top_book_liquidity"


def test_new_short_fails_closed_when_bid_size_missing() -> None:
    result = lab.DataQualityPolicy().check_new_entry(
        _quote(bid_size=None, ask_size=10.0),
        NOW,
        required_quantity=0.1,
        side_is_buy=False,
    )
    assert not result.tradable
    assert result.reason == "missing_top_book_liquidity"


def test_new_entry_allows_exactly_twenty_percent_of_book() -> None:
    result = lab.DataQualityPolicy().check_new_entry(
        _quote(bid_size=10.0, ask_size=10.0),
        NOW,
        required_quantity=2.0,
        side_is_buy=True,
    )
    assert result.tradable
    assert result.reason == "ok"
