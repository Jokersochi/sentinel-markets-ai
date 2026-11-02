from sentinel_agents.lab import Action, MarketFeatures, Regime
from sentinel_agents.runtime.market_data import DEFAULT_UNIVERSE, FROZEN_V28_UNIVERSE
from sentinel_agents.runtime.v28 import (
    V28_DIVERSIFICATION_BUCKETS,
    V28_FORWARD_DIVERSIFICATION_BUCKETS,
    V28_MAX_POSITIONS,
    next_global_rotation_decision,
)


def _feature(symbol: str, score: float) -> MarketFeatures:
    return MarketFeatures(
        symbol=symbol,
        regime=Regime.TREND,
        score=score,
        absolute_trend_positive=True,
        atr_pct=0.01,
        feature_flags={"reliable": True},
    )


def test_v28_diversification_map_covers_exact_frozen_universe() -> None:
    assert set(V28_DIVERSIFICATION_BUCKETS) == {
        instrument.symbol for instrument in FROZEN_V28_UNIVERSE
    }
    assert V28_MAX_POSITIONS == 3


def test_v28_forward_diversification_covers_active_universe() -> None:
    assert set(V28_FORWARD_DIVERSIFICATION_BUCKETS) == {
        instrument.symbol for instrument in DEFAULT_UNIVERSE
    }


def test_v28_forward_rotation_can_select_new_market() -> None:
    features = [
        _feature("LINK/USD", 0.95),
        _feature("SMH", 0.90),
        _feature("GLD", 0.80),
    ]

    decision = next_global_rotation_decision(features, held_symbols=set())

    assert decision.action is Action.OPEN
    assert decision.symbol == "LINK/USD"


def test_v28_next_slot_excludes_occupied_diversification_bucket() -> None:
    features = [
        _feature("ETH/USD", 0.95),
        _feature("SOL/USD", 0.90),
        _feature("GLD", 0.80),
        _feature("TLT", 0.70),
        _feature("SPY", 0.65),
        _feature("EEM", 0.58),
    ]

    decision = next_global_rotation_decision(features, held_symbols={"BTC/USD"})

    assert decision.action is Action.OPEN
    assert decision.symbol == "GLD"


def test_v28_stops_adding_at_three_positions() -> None:
    decision = next_global_rotation_decision(
        [_feature("SPY", 0.90), _feature("GLD", 0.80), _feature("TLT", 0.70)],
        held_symbols={"BTC/USD", "GLD", "TLT"},
    )

    assert decision.action is Action.HOLD
    assert decision.reason == "max_three_positions"
