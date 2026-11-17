from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sentinel_agents.lab import (
    SPECS,
    Action,
    AssetClass,
    DataQualityPolicy,
    MarketFeatures,
    MarketQuote,
    PaperAccount,
    PaperBroker,
    PaperTradingEngine,
    Regime,
    RiskEngine,
    Side,
    SQLiteLedger,
    StrategyRegistry,
)

NOW = datetime(2026, 8, 15, 6, 0, tzinfo=UTC)


def quote(
    symbol: str = "BTC/USD",
    *,
    bid: float = 100.0,
    ask: float = 100.05,
    seconds_old: int = 0,
    trade_seconds_old: int = 0,
    asset_class: AssetClass = AssetClass.CRYPTO,
    market_open: bool = True,
    bid_size: float = 100.0,
    ask_size: float = 100.0,
) -> MarketQuote:
    return MarketQuote(
        symbol=symbol,
        asset_class=asset_class,
        timestamp=NOW - timedelta(seconds=seconds_old),
        bid=bid,
        ask=ask,
        bid_size=bid_size,
        ask_size=ask_size,
        market_open=market_open,
        last_trade_timestamp=NOW - timedelta(seconds=trade_seconds_old),
    )


def test_all_strategy_versions_registered() -> None:
    assert set(SPECS) == {
        "v2",
        "v2.1",
        "v2.2",
        "v2.3",
        "v2.4",
        "v2.5",
        "v2.6",
        "v2.7",
        "v2.8",
        "v2.9",
        "v3.0",
        "v3.1",
        "v3.2",
        "v3.3",
        "v3.4",
        "v3.5",
        "v3.6",
        "v3.7",
        "v3.8",
        "v3.9",
        "v3.10",
        "v3.11",
    }
    frozen_main = {
        "v2",
        "v2.1",
        "v2.2",
        "v2.3",
        "v2.4",
        "v2.5",
        "v2.6",
        "v2.7",
        "v2.8",
    }
    assert all(SPECS[version].group == "main" for version in frozen_main)
    assert SPECS["v2.9"].group == "research"
    assert all(SPECS[version].group == "research" for version in SPECS if version.startswith("v3"))


def test_quality_rejects_stale_crypto_quote() -> None:
    result = DataQualityPolicy().check_new_entry(quote(seconds_old=301), NOW)
    assert not result.tradable
    assert result.reason == "stale_crypto_quote"


def test_quality_rejects_stale_trade_even_with_fresh_quote() -> None:
    result = DataQualityPolicy().check_new_entry(quote(trade_seconds_old=601), NOW)
    assert not result.tradable
    assert result.reason == "stale_crypto_trade"


def test_quality_rejects_closed_etf() -> None:
    result = DataQualityPolicy().check_new_entry(
        quote(asset_class=AssetClass.ETF, market_open=False), NOW
    )
    assert not result.tradable
    assert result.reason == "market_closed"


def test_quality_rejects_wide_spread_and_top_book_overuse() -> None:
    policy = DataQualityPolicy()
    wide = policy.check_new_entry(quote(bid=100.0, ask=100.4), NOW)
    assert wide.reason == "spread_too_wide"
    thin = policy.check_new_entry(
        quote(ask_size=1.0), NOW, required_quantity=0.21, side_is_buy=True
    )
    assert thin.reason == "insufficient_top_book_liquidity"


def test_paper_broker_uses_ask_for_long_and_bid_for_exit() -> None:
    account = PaperAccount(version="v2.1")
    broker = PaperBroker()
    open_fill = broker.open_position(
        account=account,
        quote=quote(bid=99.9, ask=100.0),
        side=Side.LONG,
        notional=100.0,
        stop_distance_pct=0.01,
        now=NOW,
    )
    assert open_fill.price == 100.0
    exit_quote = quote(bid=101.0, ask=101.1)
    close_fill = broker.close_position(account=account, quote=exit_quote, now=NOW)
    assert close_fill.price == 101.0
    assert close_fill.realized_pnl == pytest.approx(0.799, abs=0.001)


def test_stop_gap_exits_at_executable_bid_not_stop_price() -> None:
    account = PaperAccount(version="v2.1")
    broker = PaperBroker()
    broker.open_position(
        account=account,
        quote=quote(bid=99.9, ask=100.0),
        side=Side.LONG,
        notional=100.0,
        stop_distance_pct=0.01,
        now=NOW,
    )
    position = account.positions["BTC/USD"]
    assert position.stop_price == pytest.approx(99.0)
    gap_quote = quote(bid=98.0, ask=98.1)
    assert broker.stop_breached(position, gap_quote)
    fill = broker.close_position(account=account, quote=gap_quote, now=NOW)
    assert fill.price == 98.0


def test_risk_engine_respects_notional_cap() -> None:
    account = PaperAccount(version="v2.2")
    sizing = RiskEngine().size_position(
        account=account,
        limits=SPECS["v2.2"].limits,
        stop_distance_pct=0.005,
        requested_risk_fraction=0.005,
    )
    assert sizing.notional == pytest.approx(300.0)
    assert sizing.risk_at_stop == pytest.approx(1.5)


def test_trend_and_range_strategies_are_orthogonal() -> None:
    trend_feature = MarketFeatures(
        symbol="BTC/USD",
        regime=Regime.TREND,
        trend_score=0.70,
        atr_pct=0.01,
        adx=25,
    )
    range_feature = MarketFeatures(
        symbol="BTC/USD",
        regime=Regime.RANGE,
        mean_reversion_score=0.70,
        atr_pct=0.01,
        adx=15,
        confirmations=2,
    )
    assert StrategyRegistry.trend(trend_feature).action is Action.OPEN
    assert StrategyRegistry.range(trend_feature).action is Action.HOLD
    assert StrategyRegistry.range(range_feature).action is Action.OPEN
    assert StrategyRegistry.trend(range_feature).action is Action.HOLD


def test_relative_strength_requires_clear_winner() -> None:
    features = [
        MarketFeatures(
            symbol="BTC/USD",
            regime=Regime.TREND,
            relative_strength=0.70,
            absolute_trend_positive=True,
            atr_pct=0.01,
        ),
        MarketFeatures(
            symbol="ETH/USD",
            regime=Regime.TREND,
            relative_strength=0.60,
            absolute_trend_positive=True,
            atr_pct=0.01,
        ),
    ]
    decision = StrategyRegistry.relative_strength(features)
    assert decision.action is Action.OPEN
    assert decision.symbol == "BTC/USD"


def test_vol_adaptive_reduces_risk_when_volatility_is_high() -> None:
    feature = MarketFeatures(
        symbol="BTC/USD",
        regime=Regime.TREND,
        score=0.60,
        atr_pct=0.01,
        realized_vol=0.90,
    )
    decision = StrategyRegistry.vol_adaptive(feature)
    assert decision.action is Action.OPEN
    assert decision.risk_fraction == pytest.approx(0.00075)


def test_pairs_requires_relationship_and_extreme_spread() -> None:
    first = MarketFeatures(
        symbol="BTC/USD",
        regime=Regime.RANGE,
        correlation=0.90,
        pair_z_score=2.3,
    )
    second = MarketFeatures(symbol="ETH/USD", regime=Regime.RANGE)
    decision = StrategyRegistry.pairs(first, second)
    assert decision.action is Action.OPEN
    assert decision.symbol == "BTC/USD"
    assert decision.pair_symbol == "ETH/USD"


def test_random_control_is_reproducible_and_windowed() -> None:
    quotes = {"BTC/USD": quote(), "ETH/USD": quote("ETH/USD", bid=50.0, ask=50.02)}
    first = StrategyRegistry.random_control(now=NOW, eligible_quotes=quotes)
    second = StrategyRegistry.random_control(now=NOW, eligible_quotes=quotes)
    assert first == second
    outside = StrategyRegistry.random_control(now=NOW + timedelta(hours=1), eligible_quotes=quotes)
    assert outside.action is Action.HOLD
    assert outside.reason == "outside_fixed_window"


def test_global_rotation_requires_three_reliable_candidates() -> None:
    two = [
        MarketFeatures(
            symbol="BTC/USD",
            regime=Regime.TREND,
            score=0.80,
            absolute_trend_positive=True,
            atr_pct=0.01,
        ),
        MarketFeatures(
            symbol="ETH/USD",
            regime=Regime.TREND,
            score=0.70,
            absolute_trend_positive=True,
            atr_pct=0.01,
        ),
    ]
    assert StrategyRegistry.global_rotation(two).action is Action.HOLD
    three = two + [
        MarketFeatures(
            symbol="GLD",
            regime=Regime.TREND,
            score=0.65,
            absolute_trend_positive=True,
            atr_pct=0.005,
        )
    ]
    assert StrategyRegistry.global_rotation(three).action is Action.OPEN


def test_sqlite_ledger_persists_state_and_verifies_hash_chain(tmp_path: Path) -> None:
    path = tmp_path / "sentinel_lab.sqlite3"
    ledger = SQLiteLedger(path)
    account = PaperAccount(version="v2.1", cash=900.0)
    ledger.append(timestamp=NOW, version="v2.1", event_type="TEST", payload={"ok": True})
    ledger.save_account(account, NOW)
    reopened = SQLiteLedger(path)
    restored = reopened.load_account("v2.1")
    assert restored is not None
    assert restored.cash == 900.0
    assert reopened.verify_chain()


def test_engine_round_trip_and_checkpoint(tmp_path: Path) -> None:
    ledger = SQLiteLedger(tmp_path / "lab.sqlite3")
    engine = PaperTradingEngine(ledger)
    account = engine.load_or_create_account("v2.1")
    decision = StrategyRegistry.balanced(
        MarketFeatures(symbol="BTC/USD", regime=Regime.TREND, score=0.60, atr_pct=0.01)
    )
    engine.execute_open(account=account, decision=decision, quote=quote(), now=NOW)
    assert "BTC/USD" in account.positions
    engine.checkpoint({"v2.1": account}, NOW)
    restored = SQLiteLedger(tmp_path / "lab.sqlite3").load_account("v2.1")
    assert restored is not None
    assert "BTC/USD" in restored.positions
    assert ledger.verify_chain()


def test_engine_marks_stale_position_data_and_does_not_close(tmp_path: Path) -> None:
    ledger = SQLiteLedger(tmp_path / "lab.sqlite3")
    engine = PaperTradingEngine(ledger)
    account = PaperAccount(version="v2.1")
    broker = PaperBroker()
    broker.open_position(
        account=account,
        quote=quote(bid=99.9, ask=100.0),
        side=Side.LONG,
        notional=100.0,
        stop_distance_pct=0.01,
        now=NOW,
    )
    stale_below_stop = quote(bid=98.0, ask=98.1, seconds_old=301)
    closed = engine.process_stops(account=account, quotes={"BTC/USD": stale_below_stop}, now=NOW)
    assert closed == []
    assert "BTC/USD" in account.positions
    latest = ledger.latest_record()
    assert latest is not None
    assert latest.event_type == "DATA_DEGRADED"


def test_pair_execution_is_atomic_when_second_leg_is_bad(tmp_path: Path) -> None:
    ledger = SQLiteLedger(tmp_path / "pair.sqlite3")
    engine = PaperTradingEngine(ledger)
    account = PaperAccount(version="v2.6")
    decision = StrategyRegistry.pairs(
        MarketFeatures(symbol="BTC/USD", regime=Regime.RANGE, correlation=0.9, pair_z_score=2.2),
        MarketFeatures(symbol="ETH/USD", regime=Regime.RANGE),
    )
    first = quote("BTC/USD", bid=100.0, ask=100.05)
    second = quote("ETH/USD", bid=50.0, ask=50.4)
    with pytest.raises(ValueError, match="atomically tradable"):
        engine.execute_pair_open(
            account=account,
            decision=decision,
            first_quote=first,
            second_quote=second,
            now=NOW,
        )
    assert account.positions == {}
    assert account.cash == pytest.approx(1000.0)


def test_pair_execution_opens_both_legs(tmp_path: Path) -> None:
    ledger = SQLiteLedger(tmp_path / "pair.sqlite3")
    engine = PaperTradingEngine(ledger)
    account = PaperAccount(version="v2.6")
    decision = StrategyRegistry.pairs(
        MarketFeatures(symbol="BTC/USD", regime=Regime.RANGE, correlation=0.9, pair_z_score=2.2),
        MarketFeatures(symbol="ETH/USD", regime=Regime.RANGE),
    )
    engine.execute_pair_open(
        account=account,
        decision=decision,
        first_quote=quote("BTC/USD", bid=100.0, ask=100.05),
        second_quote=quote("ETH/USD", bid=50.0, ask=50.02),
        now=NOW,
    )
    assert set(account.positions) == {"BTC/USD", "ETH/USD"}
    pair_ids = {position.pair_id for position in account.positions.values()}
    assert len(pair_ids) == 1
    assert None not in pair_ids
    latest = ledger.latest_record()
    assert latest is not None
    assert latest.event_type == "PAIR_OPEN"
