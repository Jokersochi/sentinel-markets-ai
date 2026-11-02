from datetime import UTC, datetime, timedelta
from pathlib import Path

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

NOW = datetime(2026, 8, 15, 18, 7, tzinfo=UTC)


def _account(
    version: str,
    *,
    side: Side = Side.SHORT,
    age_hours: float = 1.0,
    symbol: str = "BTC/USD",
) -> PaperAccount:
    position = Position(
        symbol=symbol,
        side=side,
        quantity=1.0,
        entry_price=100.0,
        stop_price=101.0 if side is Side.SHORT else 99.0,
        notional=100.0,
        opened_at=NOW - timedelta(hours=age_hours),
        entry_fee=0.1,
    )
    return PaperAccount(version=version, cash=899.9, positions={symbol: position})


def _quote(symbol: str, bid: float, ask: float) -> MarketQuote:
    return MarketQuote(
        symbol=symbol,
        asset_class=AssetClass.CRYPTO,
        timestamp=NOW,
        bid=bid,
        ask=ask,
        bid_size=100.0,
        ask_size=100.0,
        market_open=True,
        last_trade_timestamp=NOW,
    )


def test_ensemble_position_closes_on_signal_reversal() -> None:
    account = _account("v2.1", side=Side.SHORT)
    feature = MarketFeatures(symbol="BTC/USD", regime=Regime.RANGE, score=0.20)

    decision = should_exit_position(
        account=account,
        symbol="BTC/USD",
        feature=feature,
        all_features=[feature],
        now=NOW,
    )

    assert decision.close
    assert decision.reason == "ensemble_reversal"


def test_range_position_closes_when_mean_is_reached() -> None:
    account = _account("v2.3", side=Side.SHORT)
    feature = MarketFeatures(symbol="BTC/USD", regime=Regime.RANGE, z_score=-0.05)

    decision = should_exit_position(
        account=account,
        symbol="BTC/USD",
        feature=feature,
        all_features=[feature],
        now=NOW,
    )

    assert decision.close
    assert decision.reason == "range_mean_reached"


def test_trend_position_closes_when_trend_regime_is_lost() -> None:
    account = _account("v2.2", side=Side.LONG)
    feature = MarketFeatures(symbol="BTC/USD", regime=Regime.RANGE, trend_score=0.30)

    decision = should_exit_position(
        account=account,
        symbol="BTC/USD",
        feature=feature,
        all_features=[feature],
        now=NOW,
    )

    assert decision.close
    assert decision.reason == "trend_regime_lost"


def test_random_control_has_fixed_six_hour_holding_period() -> None:
    account = _account("v2.7", side=Side.LONG, age_hours=6.0)
    feature = MarketFeatures(symbol="BTC/USD", regime=Regime.MIXED)

    decision = should_exit_position(
        account=account,
        symbol="BTC/USD",
        feature=feature,
        all_features=[feature],
        now=NOW,
    )

    assert decision.close
    assert decision.reason == "random_control_time_stop"


def test_pair_closes_after_spread_mean_reversion() -> None:
    account = _account("v2.6", side=Side.SHORT)
    account.positions["BTC/USD"].pair_id = "pair-1"
    account.positions["ETH/USD"] = Position(
        symbol="ETH/USD",
        side=Side.LONG,
        quantity=2.0,
        entry_price=50.0,
        stop_price=49.5,
        notional=100.0,
        opened_at=NOW - timedelta(hours=1),
        entry_fee=0.1,
        pair_id="pair-1",
    )
    feature = MarketFeatures(symbol="BTC/USD", regime=Regime.RANGE)
    pair_feature = MarketFeatures(
        symbol="BTC/USD",
        regime=Regime.RANGE,
        correlation=0.90,
        pair_z_score=0.40,
    )

    decision = should_exit_position(
        account=account,
        symbol="BTC/USD",
        feature=feature,
        all_features=[feature],
        now=NOW,
        pair_feature=pair_feature,
    )

    assert decision.close
    assert decision.reason == "pair_mean_reverted"


def test_pair_stop_closes_both_legs_atomically(tmp_path: Path) -> None:
    ledger = SQLiteLedger(tmp_path / "pair-stop.sqlite3")
    engine = PaperTradingEngine(ledger)
    account = PaperAccount(version="v2.6")
    decision = StrategyDecision(
        version="v2.6",
        action=Action.OPEN,
        symbol="BTC/USD",
        side=Side.SHORT,
        score=2.2,
        reason="pair_divergence",
        stop_distance_pct=0.01,
        risk_fraction=0.003,
        notional_fraction=0.20,
        pair_symbol="ETH/USD",
        pair_side=Side.LONG,
    )
    engine.execute_pair_open(
        account=account,
        decision=decision,
        first_quote=_quote("BTC/USD", 100.0, 100.05),
        second_quote=_quote("ETH/USD", 50.0, 50.02),
        now=NOW,
    )
    assert set(account.positions) == {"BTC/USD", "ETH/USD"}

    closed = engine.process_stops(
        account=account,
        quotes={
            "BTC/USD": _quote("BTC/USD", 101.1, 101.2),
            "ETH/USD": _quote("ETH/USD", 50.0, 50.02),
        },
        now=NOW,
    )

    assert set(closed) == {"BTC/USD", "ETH/USD"}
    assert account.positions == {}
    latest = ledger.latest_record()
    assert latest is not None
    assert latest.event_type == "PAIR_STOP_CLOSE"


def test_activity_trend_uses_short_time_stop() -> None:
    account = _account("v3.7", side=Side.LONG, age_hours=8.0)
    feature = MarketFeatures(
        symbol="BTC/USD",
        regime=Regime.TREND,
        trend_score=0.60,
    )
    decision = should_exit_position(
        account=account,
        symbol="BTC/USD",
        feature=feature,
        all_features=[feature],
        now=NOW,
    )
    assert decision.close
    assert decision.reason == "activity_trend_time_stop"


def test_activity_reversion_closes_at_mean() -> None:
    account = _account("v3.8", side=Side.LONG, age_hours=2.0)
    feature = MarketFeatures(
        symbol="BTC/USD",
        regime=Regime.RANGE,
        z_score=0.05,
    )
    decision = should_exit_position(
        account=account,
        symbol="BTC/USD",
        feature=feature,
        all_features=[feature],
        now=NOW,
    )
    assert decision.close
    assert decision.reason == "activity_reversion_mean_reached"


def test_activity_rotation_closes_when_leader_changes() -> None:
    account = _account("v3.9", side=Side.LONG, age_hours=2.0)
    held = MarketFeatures(
        symbol="BTC/USD",
        regime=Regime.TREND,
        trend_score=0.40,
    )
    stronger = MarketFeatures(
        symbol="SOL/USD",
        regime=Regime.TREND,
        trend_score=0.70,
    )
    decision = should_exit_position(
        account=account,
        symbol="BTC/USD",
        feature=held,
        all_features=[held, stronger],
        now=NOW,
    )
    assert decision.close
    assert decision.reason == "activity_rotation_changed"
