from datetime import UTC, datetime

from sentinel_agents.lab import AssetClass, MarketQuote, PaperAccount, Side
from sentinel_agents.lab.broker import MAX_PAPER_ORDER_NOTIONAL_USD, PaperBroker


NOW = datetime(2026, 10, 4, 16, 0, tzinfo=UTC)


def _quote() -> MarketQuote:
    return MarketQuote(
        symbol="BTC/USD",
        asset_class=AssetClass.CRYPTO,
        timestamp=NOW,
        bid=99.99,
        ask=100.0,
        bid_size=100.0,
        ask_size=100.0,
        market_open=True,
        last_trade_timestamp=NOW,
    )


def test_paper_broker_caps_single_order_at_300_usd() -> None:
    account = PaperAccount(version="v2")
    fill = PaperBroker().open_position(
        account=account,
        quote=_quote(),
        side=Side.LONG,
        notional=500.0,
        stop_distance_pct=0.01,
        now=NOW,
    )

    assert MAX_PAPER_ORDER_NOTIONAL_USD == 300.0
    assert fill.notional == 300.0
    assert account.positions["BTC/USD"].notional == 300.0


def test_paper_broker_keeps_smaller_strategy_size() -> None:
    account = PaperAccount(version="v2.7")
    fill = PaperBroker().open_position(
        account=account,
        quote=_quote(),
        side=Side.LONG,
        notional=98.0,
        stop_distance_pct=0.01,
        now=NOW,
    )

    assert fill.notional == 98.0
