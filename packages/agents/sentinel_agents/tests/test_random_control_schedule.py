from datetime import UTC, datetime

from sentinel_agents.lab import Action, AssetClass, MarketQuote, StrategyRegistry


def _quote(symbol: str, price: float) -> MarketQuote:
    now = datetime(2026, 8, 15, 6, 7, tzinfo=UTC)
    return MarketQuote(
        symbol=symbol,
        asset_class=AssetClass.CRYPTO,
        timestamp=now,
        bid=price,
        ask=price * 1.0005,
        bid_size=100.0,
        ask_size=100.0,
        market_open=True,
        last_trade_timestamp=now,
    )


def test_random_control_uses_hour_bucket_not_exact_minute() -> None:
    quotes = {"BTC/USD": _quote("BTC/USD", 100.0), "ETH/USD": _quote("ETH/USD", 50.0)}
    exact_hour = StrategyRegistry.random_control(
        now=datetime(2026, 8, 15, 6, 0, tzinfo=UTC), eligible_quotes=quotes
    )
    delayed_run = StrategyRegistry.random_control(
        now=datetime(2026, 8, 15, 6, 7, tzinfo=UTC), eligible_quotes=quotes
    )
    assert delayed_run == exact_hour

    outside = StrategyRegistry.random_control(
        now=datetime(2026, 8, 15, 7, 7, tzinfo=UTC), eligible_quotes=quotes
    )
    assert outside.action is Action.HOLD
    assert outside.reason == "outside_fixed_window"
