"""v3.11 is a real-quote PAPER execution benchmark, not an alpha claim."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sentinel_agents.lab import (
    Action,
    AssetClass,
    MarketFeatures,
    MarketQuote,
    PaperAccount,
    PaperTradingEngine,
    Position,
    Regime,
    Side,
    SQLiteLedger,
    StrategyDecision,
)
from sentinel_agents.runtime.exits import should_exit_position
from sentinel_agents.runtime.models import MarketObservation
from sentinel_agents.runtime.v311 import next_liquidity_probe_decision

NOW = datetime(2026, 11, 18, 0, 0, tzinfo=UTC)


def _history(symbol: str = "LINK/USD") -> list[MarketObservation]:
    return [
        MarketObservation(
            captured_at=NOW - timedelta(hours=3 - index),
            symbol=symbol,
            asset_class=AssetClass.CRYPTO,
            bid=100 + index - 0.01,
            ask=100 + index + 0.01,
            source="kraken_public_topbook",
            change_percent_24h=1.0,
            market_open=True,
            synthetic_spread_bps=0.0,
        )
        for index in range(4)
    ]


def _feature(symbol: str = "LINK/USD") -> MarketFeatures:
    return MarketFeatures(
        symbol=symbol,
        regime=Regime.RANGE,
        trend_score=0.3,
        mean_reversion_score=-0.4,
        atr_pct=0.008,
        feature_flags={"reliable": True},
    )


def _quote(
    symbol: str = "LINK/USD",
    *,
    bid: float = 100.0,
    ask: float = 100.02,
    bid_size: float = 100.0,
    ask_size: float = 100.0,
    minute_age: int = 0,
) -> MarketQuote:
    return MarketQuote(
        symbol=symbol,
        asset_class=AssetClass.CRYPTO,
        timestamp=NOW - timedelta(minutes=minute_age),
        bid=bid,
        ask=ask,
        bid_size=bid_size,
        ask_size=ask_size,
        market_open=True,
        last_trade_timestamp=NOW,
    )


def _decision(
    *,
    feature: MarketFeatures | None = None,
    quote: MarketQuote | None = None,
    history: list[MarketObservation] | None = None,
    commission_rate: float = 0.001,
    held_symbols: set[str] | None = None,
) -> StrategyDecision:
    return next_liquidity_probe_decision(
        {"LINK/USD": feature or _feature()},
        {"LINK/USD": history if history is not None else _history()},
        {"LINK/USD": quote or _quote()},
        now=NOW,
        commission_rate=commission_rate,
        held_symbols=held_symbols if held_symbols is not None else set(),
    )


def test_liquid_live_crypto_opens_small_bounded_paper_probe() -> None:
    decision = _decision()
    assert decision.version == "v3.11"
    assert decision.action is Action.OPEN
    assert decision.symbol == "LINK/USD"
    assert decision.side is Side.LONG
    assert decision.notional_fraction == pytest.approx(0.025)
    assert decision.risk_fraction == pytest.approx(0.0005)
    assert decision.reason == "liquidity_probe_not_alpha"


def test_probe_uses_correct_side_of_executable_book_and_scales_down() -> None:
    short_feature = MarketFeatures(
        symbol="LINK/USD",
        regime=Regime.RANGE,
        trend_score=-0.3,
        atr_pct=0.008,
        feature_flags={"reliable": True},
    )
    insufficient_bid = _quote(bid_size=0.2, ask_size=1000.0)
    assert _decision(feature=short_feature, quote=insufficient_bid).action is Action.HOLD
    decision = _decision(feature=short_feature, quote=_quote(bid_size=1.0))
    assert decision.action is Action.OPEN
    assert decision.side is Side.SHORT
    assert decision.notional_fraction == pytest.approx(0.014)


def test_probe_never_uses_missing_or_stale_or_historical_execution_inputs() -> None:
    assert _decision(quote=_quote(minute_age=3)).action is Action.HOLD
    assert _decision(quote=_quote(ask=100.4)).action is Action.HOLD
    assert _decision(quote=_quote(ask_size=0.2)).action is Action.HOLD
    assert _decision(commission_rate=0.005).action is Action.HOLD
    assert _decision(history=_history()[:3]).action is Action.HOLD

    history = _history()
    history[-1] = MarketObservation(
        captured_at=NOW,
        symbol="LINK/USD",
        asset_class=AssetClass.CRYPTO,
        bid=100,
        ask=100.02,
        source="coingecko_history",
        change_percent_24h=1.0,
        market_open=True,
        synthetic_spread_bps=5.0,
    )
    assert _decision(history=history).action is Action.HOLD


def test_probe_has_hard_concentration_cap_and_ignores_held_symbol() -> None:
    assert _decision(held_symbols={"LINK/USD"}).action is Action.HOLD
    full = _decision(held_symbols={"BTC/USD", "ETH/USD", "SOL/USD"})
    assert full.action is Action.HOLD
    assert full.reason == "probe_position_cap"


def test_probe_executes_via_normal_paper_broker_with_immutable_open_record(tmp_path: Path) -> None:
    ledger = SQLiteLedger(tmp_path / "probes.db")
    account = PaperAccount(version="v3.11")
    decision = _decision()
    engine = PaperTradingEngine(ledger)
    engine.execute_open(
        account=account,
        decision=decision,
        quote=_quote(),
        now=NOW,
        entry_regime=Regime.RANGE,
    )
    assert "LINK/USD" in account.positions
    assert account.positions["LINK/USD"].notional <= 25
    latest = ledger.latest_record()
    assert latest is not None
    assert latest.version == "v3.11"
    assert latest.event_type == "OPEN"
    assert ledger.verify_chain()


def test_probe_closes_at_predeclared_three_hour_horizon() -> None:
    account = PaperAccount(version="v3.11")
    account.positions["LINK/USD"] = Position(
        symbol="LINK/USD",
        side=Side.LONG,
        quantity=0.2,
        entry_price=100.02,
        stop_price=99,
        notional=20,
        opened_at=NOW - timedelta(hours=4),
        entry_fee=0.02,
    )
    decision = should_exit_position(
        account=account,
        symbol="LINK/USD",
        feature=_feature(),
        all_features=[_feature()],
        now=NOW,
    )
    assert decision.close
    assert decision.reason == "liquidity_probe_time_stop"
