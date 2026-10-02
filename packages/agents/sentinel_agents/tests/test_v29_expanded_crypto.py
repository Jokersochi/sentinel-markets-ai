from datetime import UTC, datetime

from sentinel_agents.lab import Action, AssetClass, MarketFeatures, MarketQuote, Regime
from sentinel_agents.runtime.market_data import (
    DEFAULT_UNIVERSE,
    V29_ADDITIONAL_CRYPTO,
    V29_CRYPTO_SYMBOLS,
    V29_UNIVERSE,
)
from sentinel_agents.runtime.v29 import V29_MAX_POSITIONS, next_expanded_crypto_decision

NOW = datetime(2026, 10, 2, 8, 0, tzinfo=UTC)


def _quote(symbol: str, *, bid: float = 100.0, ask: float = 100.02) -> MarketQuote:
    return MarketQuote(
        symbol=symbol,
        asset_class=AssetClass.CRYPTO,
        timestamp=NOW,
        bid=bid,
        ask=ask,
        bid_size=1000.0,
        ask_size=1000.0,
        market_open=True,
        last_trade_timestamp=NOW,
    )


def test_v29_expands_crypto_without_mutating_frozen_v28_universe() -> None:
    assert len(DEFAULT_UNIVERSE) == 19
    assert len(V29_ADDITIONAL_CRYPTO) == 8
    assert len(V29_UNIVERSE) == 27
    assert {
        "LINK/USD",
        "AVAX/USD",
        "XRP/USD",
        "ADA/USD",
        "DOGE/USD",
        "LTC/USD",
        "BCH/USD",
        "DOT/USD",
    }.issubset(V29_CRYPTO_SYMBOLS)
    assert tuple(V29_UNIVERSE[: len(DEFAULT_UNIVERSE)]) == DEFAULT_UNIVERSE


def test_v29_opens_cost_covered_expanded_crypto_candidate() -> None:
    feature = MarketFeatures(
        symbol="LINK/USD",
        regime=Regime.TREND,
        trend_score=0.70,
        atr_pct=0.02,
        adx=30.0,
        confirmations=2,
        absolute_trend_positive=True,
        feature_flags={"reliable": True},
    )
    decision = next_expanded_crypto_decision(
        [feature],
        {"LINK/USD": _quote("LINK/USD")},
        held_symbols=set(),
        commission_rate=0.001,
    )
    assert decision.action is Action.OPEN
    assert decision.version == "v2.9"
    assert decision.symbol == "LINK/USD"
    assert decision.reason.startswith("expanded_crypto_trend_")


def test_v29_skips_held_symbols_and_respects_position_cap() -> None:
    feature = MarketFeatures(
        symbol="AVAX/USD",
        regime=Regime.RANGE,
        mean_reversion_score=0.70,
        z_score=1.2,
        atr_pct=0.02,
        adx=18.0,
        feature_flags={"reliable": True},
    )
    held = {"AVAX/USD"}
    decision = next_expanded_crypto_decision(
        [feature],
        {"AVAX/USD": _quote("AVAX/USD")},
        held_symbols=held,
        commission_rate=0.001,
    )
    assert decision.action is Action.HOLD

    at_capacity = {f"asset-{index}" for index in range(V29_MAX_POSITIONS)}
    decision = next_expanded_crypto_decision(
        [feature],
        {"AVAX/USD": _quote("AVAX/USD")},
        held_symbols=at_capacity,
        commission_rate=0.001,
    )
    assert decision.action is Action.HOLD
    assert decision.reason == "expanded_crypto_max_positions"
