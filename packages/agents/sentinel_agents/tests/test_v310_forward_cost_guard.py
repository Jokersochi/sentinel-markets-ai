"""Pre-registered guardrail tests for the forward-only v3.10 PAPER experiment."""

from datetime import UTC, datetime, timedelta

from sentinel_agents.lab import (
    Action,
    AssetClass,
    MarketFeatures,
    MarketQuote,
    PaperAccount,
    Position,
    Regime,
    Side,
    StrategyDecision,
)
from sentinel_agents.runtime.exits import should_exit_position
from sentinel_agents.runtime.models import MarketObservation
from sentinel_agents.runtime.v310 import next_forward_cost_guard_decision

NOW = datetime(2026, 11, 16, 0, 0, tzinfo=UTC)


def _history(symbol: str = "LINK/USD") -> list[MarketObservation]:
    result: list[MarketObservation] = []
    for index in range(26):
        price = 100.0 + index * 0.7
        result.append(
            MarketObservation(
                captured_at=NOW - timedelta(hours=25 - index),
                symbol=symbol,
                asset_class=AssetClass.CRYPTO,
                bid=price - 0.01,
                ask=price + 0.01,
                source="kraken_public_topbook",
                change_percent_24h=4.0,
                market_open=True,
                synthetic_spread_bps=0.0,
            )
        )
    return result


def _feature(symbol: str = "LINK/USD", *, atr_pct: float = 0.02) -> MarketFeatures:
    return MarketFeatures(
        symbol=symbol,
        regime=Regime.TREND,
        trend_score=0.80,
        atr_pct=atr_pct,
        adx=30.0,
        confirmations=3,
        absolute_trend_positive=True,
        z_score=0.8,
        feature_flags={"reliable": True},
    )


def _quote(
    symbol: str = "LINK/USD",
    *,
    bid: float = 117.49,
    ask: float = 117.51,
    bid_size: float = 200.0,
    ask_size: float = 200.0,
    age_minutes: int = 0,
) -> MarketQuote:
    return MarketQuote(
        symbol=symbol,
        asset_class=AssetClass.CRYPTO,
        timestamp=NOW - timedelta(minutes=age_minutes),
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
    return next_forward_cost_guard_decision(
        {"LINK/USD": feature or _feature()},
        {"LINK/USD": history if history is not None else _history()},
        {"LINK/USD": quote or _quote()},
        now=NOW,
        commission_rate=commission_rate,
        held_symbols=held_symbols or set(),
    )


def test_clean_live_trend_can_open_independent_v310_paper_position() -> None:
    decision = _decision()
    assert decision.version == "v3.10"
    assert decision.action is Action.OPEN
    assert decision.symbol == "LINK/USD"
    assert decision.side is Side.LONG
    assert decision.risk_fraction == 0.001
    assert decision.notional_fraction == 0.10
    assert decision.reason.startswith("forward_cost_guard_")


def test_costx2_and_extra_spread_budget_rejects_marginal_opportunity() -> None:
    # Normal 2-side commission/spread would fit 0.8% ATR, but doubled
    # commissions + an additional spread buffer do not.
    decision = _decision(feature=_feature(atr_pct=0.008))
    assert decision.action is Action.HOLD
    assert decision.reason == "forward_cost_quality_gate"
    assert _decision(commission_rate=0.008).action is Action.HOLD


def test_no_future_samples_and_no_reconstructed_history() -> None:
    past = _history()
    future = MarketObservation(
        captured_at=NOW + timedelta(hours=1),
        symbol="LINK/USD",
        asset_class=AssetClass.CRYPTO,
        bid=120.0,
        ask=120.02,
        source="kraken_public_topbook",
        change_percent_24h=10.0,
        market_open=True,
        synthetic_spread_bps=0.0,
    )
    assert _decision(history=past + [future]).action is Action.HOLD
    assert _decision(history=past[:25]).action is Action.HOLD
    warm_start = list(past)
    warm_start[-1] = MarketObservation(
        captured_at=NOW,
        symbol="LINK/USD",
        asset_class=AssetClass.CRYPTO,
        bid=117.49,
        ask=117.51,
        source="coingecko_history",
        change_percent_24h=4.0,
        market_open=True,
        synthetic_spread_bps=5.0,
    )
    assert _decision(history=warm_start).action is Action.HOLD


def test_stale_quote_wide_spread_and_shallow_book_fail_closed() -> None:
    assert _decision(quote=_quote(age_minutes=3)).action is Action.HOLD
    future_quote = MarketQuote(
        symbol="LINK/USD",
        asset_class=AssetClass.CRYPTO,
        timestamp=NOW + timedelta(minutes=3),
        bid=117.49,
        ask=117.51,
        bid_size=200.0,
        ask_size=200.0,
        market_open=True,
        last_trade_timestamp=NOW,
    )
    assert _decision(quote=future_quote).action is Action.HOLD
    assert _decision(quote=_quote(ask=118.0)).action is Action.HOLD
    assert _decision(quote=_quote(bid_size=0.01)).action is Action.HOLD
    assert _decision(quote=_quote(ask_size=0.01)).action is Action.HOLD


def test_crypto_concentration_cap_blocks_second_position() -> None:
    decision = _decision(held_symbols={"BTC/USD"})
    assert decision.action is Action.HOLD
    assert decision.reason == "one_crypto_position_only"


def test_paper_exit_is_explicit_and_does_not_override_risk_stops() -> None:
    account = PaperAccount(version="v3.10")
    account.positions["LINK/USD"] = Position(
        symbol="LINK/USD",
        side=Side.LONG,
        quantity=1.0,
        entry_price=110.0,
        stop_price=108.0,
        notional=110.0,
        opened_at=NOW - timedelta(hours=37),
        entry_fee=0.11,
    )
    exit_decision = should_exit_position(
        account=account,
        symbol="LINK/USD",
        feature=_feature(),
        all_features=[_feature()],
        now=NOW,
    )
    assert exit_decision.close
    assert exit_decision.reason == "forward_trend_time_stop"


def test_diagnostic_trace_does_not_change_cost_stressed_entry_policy() -> None:
    outcomes: dict[str, str] = {}
    passing = next_forward_cost_guard_decision(
        {"LINK/USD": _feature()},
        {"LINK/USD": _history()},
        {"LINK/USD": _quote()},
        now=NOW,
        commission_rate=0.001,
        held_symbols=set(),
        gate_outcomes=outcomes,
    )
    assert passing.action is Action.OPEN
    assert outcomes["LINK/USD"] == "eligible"

    outcomes.clear()
    failing = next_forward_cost_guard_decision(
        {"LINK/USD": _feature(atr_pct=0.008)},
        {"LINK/USD": _history()},
        {"LINK/USD": _quote()},
        now=NOW,
        commission_rate=0.001,
        held_symbols=set(),
        gate_outcomes=outcomes,
    )
    assert failing.action is Action.HOLD
    assert failing.reason == "forward_cost_quality_gate"
    assert outcomes["LINK/USD"] == "costx2_delay_budget_not_covered"


def test_diagnostic_trace_exposes_missing_markets_without_synthetic_history() -> None:
    outcomes: dict[str, str] = {}
    decision = next_forward_cost_guard_decision(
        {},
        {},
        {},
        now=NOW,
        commission_rate=0.001,
        held_symbols=set(),
        gate_outcomes=outcomes,
    )
    assert decision.action is Action.HOLD
    assert len(outcomes) == 11
    assert set(outcomes.values()) == {"missing_eligible_market_inputs"}
