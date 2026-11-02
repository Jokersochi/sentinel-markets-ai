from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sentinel_agents.lab import Action, AssetClass, MarketFeatures, MarketQuote, Regime
from sentinel_agents.runtime.models import MarketObservation
from sentinel_agents.runtime.research_strategies import ResearchStrategyRegistry

NOW = datetime(2026, 8, 27, 12, 0, tzinfo=UTC)


def _history(symbol: str, prices: list[float]) -> list[MarketObservation]:
    return [
        MarketObservation(
            captured_at=NOW - timedelta(hours=len(prices) - index),
            symbol=symbol,
            asset_class=AssetClass.CRYPTO,
            bid=price - 0.01,
            ask=price + 0.01,
            source="test",
            change_percent_24h=2.0,
            market_open=True,
            synthetic_spread_bps=2.0,
        )
        for index, price in enumerate(prices)
    ]


def _quote(symbol: str, *, bid: float, ask: float) -> MarketQuote:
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


def test_quantconnect_momentum_picks_clear_positive_leader() -> None:
    features = [
        MarketFeatures(
            symbol="BTC/USD",
            regime=Regime.TREND,
            relative_strength=0.85,
            trend_score=0.8,
            absolute_trend_positive=True,
            atr_pct=0.01,
        ),
        MarketFeatures(
            symbol="ETH/USD",
            regime=Regime.TREND,
            relative_strength=0.65,
            trend_score=0.5,
            absolute_trend_positive=True,
            atr_pct=0.01,
        ),
    ]
    decision = ResearchStrategyRegistry.quantconnect_momentum(features)
    assert decision.action is Action.OPEN
    assert decision.version == "v3.0"
    assert decision.symbol == "BTC/USD"


def test_freqtrade_candidate_requires_ema_cross_and_adx() -> None:
    prices = [100.0] * 21 + [99.0, 98.0, 97.0, 96.0, 110.0]
    feature = MarketFeatures(
        symbol="BTC/USD",
        regime=Regime.TREND,
        trend_score=0.8,
        atr_pct=0.01,
        adx=30,
    )
    decision = ResearchStrategyRegistry.freqtrade_ema_trend(
        {"BTC/USD": feature}, {"BTC/USD": _history("BTC/USD", prices)}
    )
    assert decision.version == "v3.1"
    assert decision.action in {Action.OPEN, Action.HOLD}


def test_jesse_rsi2_candidate_is_long_only_and_fail_closed() -> None:
    prices = [100.0, 101.0, 102.0, 103.0, 104.0, 100.0, 96.0]
    feature = MarketFeatures(
        symbol="BTC/USD",
        regime=Regime.RANGE,
        mean_reversion_score=0.8,
        absolute_trend_positive=True,
        atr_pct=0.01,
    )
    decision = ResearchStrategyRegistry.jesse_rsi2(
        {"BTC/USD": feature}, {"BTC/USD": _history("BTC/USD", prices)}
    )
    assert decision.version == "v3.2"
    if decision.action is Action.OPEN:
        assert decision.side is not None
        assert decision.side.value == "long"


def test_nautilus_candidate_never_opens_without_cross() -> None:
    prices = [100.0 + index for index in range(30)]
    feature = MarketFeatures(
        symbol="BTC/USD",
        regime=Regime.TREND,
        trend_score=0.8,
        atr_pct=0.01,
    )
    decision = ResearchStrategyRegistry.nautilus_ema_atr(
        {"BTC/USD": feature}, {"BTC/USD": _history("BTC/USD", prices)}
    )
    assert decision.version == "v3.3"
    assert decision.action is Action.HOLD


def test_hummingbot_scout_never_fakes_market_maker_fill() -> None:
    quote = MarketQuote(
        symbol="BTC/USD",
        asset_class=AssetClass.CRYPTO,
        timestamp=NOW,
        bid=100.0,
        ask=100.05,
        bid_size=10.0,
        ask_size=10.0,
        market_open=True,
        last_trade_timestamp=NOW,
    )
    decision = ResearchStrategyRegistry.hummingbot_market_making_scout({"BTC/USD": quote})
    assert decision.version == "v3.4"
    assert decision.action is Action.HOLD
    assert decision.reason == "mm_passive_fill_model_required"


def test_cost_aware_variant_rejects_edge_that_does_not_cover_round_trip_cost() -> None:
    feature = MarketFeatures(
        symbol="BTC/USD",
        regime=Regime.TREND,
        score=0.80,
        trend_score=0.80,
        confirmations=3,
        atr_pct=0.003,
        feature_flags={"reliable": True},
    )
    decision = ResearchStrategyRegistry.cost_aware_anti_overtrading(
        {"BTC/USD": feature},
        {"BTC/USD": _quote("BTC/USD", bid=100.0, ask=100.05)},
        commission_rate=0.001,
    )
    assert decision.version == "v3.5"
    assert decision.action is Action.HOLD
    assert decision.reason == "cost_aware_no_edge"


def test_cost_aware_variant_opens_only_high_conviction_cost_covered_trade() -> None:
    feature = MarketFeatures(
        symbol="SOL/USD",
        regime=Regime.TREND,
        score=0.90,
        trend_score=0.90,
        confirmations=3,
        atr_pct=0.010,
        feature_flags={"reliable": True},
    )
    decision = ResearchStrategyRegistry.cost_aware_anti_overtrading(
        {"SOL/USD": feature},
        {"SOL/USD": _quote("SOL/USD", bid=100.0, ask=100.02)},
        commission_rate=0.001,
    )
    assert decision.version == "v3.5"
    assert decision.action is Action.OPEN
    assert decision.symbol == "SOL/USD"
    assert decision.notional_fraction == 0.18
    assert decision.risk_fraction == 0.0020


def test_persistent_cost_trend_opens_small_aligned_cost_covered_short() -> None:
    prices = [130.0 - index for index in range(30)]
    feature = MarketFeatures(
        symbol="SOL/USD",
        regime=Regime.TREND,
        score=-0.90,
        trend_score=-0.90,
        relative_strength=0.20,
        confirmations=3,
        atr_pct=0.010,
        adx=35,
        z_score=-1.50,
        absolute_trend_negative=True,
        feature_flags={"reliable": True},
    )
    decision = ResearchStrategyRegistry.persistent_cost_aware_trend(
        {"SOL/USD": feature},
        {"SOL/USD": _history("SOL/USD", prices)},
        {"SOL/USD": _quote("SOL/USD", bid=100.0, ask=100.02)},
        commission_rate=0.001,
    )
    assert decision.version == "v3.6"
    assert decision.action is Action.OPEN
    assert decision.symbol == "SOL/USD"
    assert decision.side is not None and decision.side.value == "short"
    assert decision.notional_fraction == 0.015
    assert decision.risk_fraction == 0.0015


def test_persistent_cost_trend_rejects_overextended_chase() -> None:
    prices = [130.0 - index for index in range(30)]
    feature = MarketFeatures(
        symbol="BTC/USD",
        regime=Regime.TREND,
        score=-0.95,
        trend_score=-0.95,
        relative_strength=0.20,
        confirmations=3,
        atr_pct=0.010,
        adx=40,
        z_score=-2.80,
        absolute_trend_negative=True,
        feature_flags={"reliable": True},
    )
    decision = ResearchStrategyRegistry.persistent_cost_aware_trend(
        {"BTC/USD": feature},
        {"BTC/USD": _history("BTC/USD", prices)},
        {"BTC/USD": _quote("BTC/USD", bid=100.0, ask=100.02)},
        commission_rate=0.001,
    )
    assert decision.version == "v3.6"
    assert decision.action is Action.HOLD
    assert decision.reason == "persistent_cost_trend_no_edge"


def test_activity_trend_opens_cost_covered_crypto_trend() -> None:
    feature = MarketFeatures(
        symbol="BTC/USD",
        regime=Regime.TREND,
        score=0.75,
        trend_score=0.75,
        confirmations=2,
        atr_pct=0.010,
        adx=30,
        absolute_trend_positive=True,
        feature_flags={"reliable": True},
    )
    decision = ResearchStrategyRegistry.crypto_activity_trend(
        {"BTC/USD": feature},
        {"BTC/USD": _quote("BTC/USD", bid=100.0, ask=100.02)},
        commission_rate=0.001,
    )
    assert decision.version == "v3.7"
    assert decision.action is Action.OPEN
    assert decision.symbol == "BTC/USD"
    assert decision.notional_fraction == 0.18
    assert decision.risk_fraction == 0.0015


def test_activity_reversion_opens_range_dislocation() -> None:
    feature = MarketFeatures(
        symbol="ETH/USD",
        regime=Regime.RANGE,
        score=-0.40,
        mean_reversion_score=0.70,
        z_score=-1.10,
        confirmations=2,
        atr_pct=0.008,
        adx=15,
        feature_flags={"reliable": True},
    )
    decision = ResearchStrategyRegistry.crypto_activity_reversion(
        {"ETH/USD": feature},
        {"ETH/USD": _quote("ETH/USD", bid=100.0, ask=100.02)},
        commission_rate=0.001,
    )
    assert decision.version == "v3.8"
    assert decision.action is Action.OPEN
    assert decision.symbol == "ETH/USD"
    assert decision.side is not None and decision.side.value == "long"
    assert decision.notional_fraction == 0.15


def test_activity_rotation_picks_separated_crypto_direction() -> None:
    btc = MarketFeatures(
        symbol="BTC/USD",
        regime=Regime.TREND,
        trend_score=0.85,
        relative_strength=0.80,
        atr_pct=0.010,
        absolute_trend_positive=True,
        feature_flags={"reliable": True},
    )
    eth = MarketFeatures(
        symbol="ETH/USD",
        regime=Regime.TREND,
        trend_score=0.45,
        relative_strength=0.55,
        atr_pct=0.008,
        absolute_trend_positive=True,
        feature_flags={"reliable": True},
    )
    decision = ResearchStrategyRegistry.crypto_activity_rotation(
        {"BTC/USD": btc, "ETH/USD": eth},
        {
            "BTC/USD": _quote("BTC/USD", bid=100.0, ask=100.02),
            "ETH/USD": _quote("ETH/USD", bid=50.0, ask=50.01),
        },
        commission_rate=0.001,
    )
    assert decision.version == "v3.9"
    assert decision.action is Action.OPEN
    assert decision.symbol == "BTC/USD"
    assert decision.notional_fraction == 0.20
