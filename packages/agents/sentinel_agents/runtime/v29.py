from __future__ import annotations

from collections.abc import Mapping, Sequence

from sentinel_agents.lab import (
    Action,
    MarketFeatures,
    MarketQuote,
    Regime,
    Side,
    StrategyDecision,
)

from .market_data import V29_CRYPTO_SYMBOLS

V29_MAX_POSITIONS = 4


def next_expanded_crypto_decision(
    features: Sequence[MarketFeatures],
    quotes: Mapping[str, MarketQuote],
    *,
    held_symbols: set[str],
    commission_rate: float,
) -> StrategyDecision:
    """Forward-only v2.9 crypto activity challenger.

    The experiment increases opportunity count by widening the 24/7 crypto universe
    while keeping executable-liquidity, spread, commission and portfolio-risk gates.
    It never changes the frozen v2-v2.8 thresholds or their eligible universe.
    """
    if len(held_symbols) >= V29_MAX_POSITIONS:
        return StrategyDecision("v2.9", Action.HOLD, reason="expanded_crypto_max_positions")

    candidates: list[
        tuple[float, float, MarketFeatures, Side, str, float, float, float]
    ] = []
    for feature in features:
        if feature.symbol not in V29_CRYPTO_SYMBOLS or feature.symbol in held_symbols:
            continue
        quote = quotes.get(feature.symbol)
        if quote is None or quote.asset_class.value != "crypto" or feature.atr_pct is None:
            continue
        if not feature.feature_flags.get("reliable", True) or feature.regime is Regime.STRESS:
            continue

        side: Side
        magnitude: float
        reason: str
        stop_distance_pct: float
        risk_fraction: float
        notional_fraction: float

        if feature.regime in {Regime.TREND, Regime.VOL_BREAKOUT}:
            magnitude = abs(feature.trend_score)
            if magnitude < 0.45 or feature.confirmations < 1:
                continue
            if feature.adx is not None and feature.adx < 18:
                continue
            side = Side.LONG if feature.trend_score > 0 else Side.SHORT
            if side is Side.LONG and not feature.absolute_trend_positive:
                continue
            if side is Side.SHORT and not feature.absolute_trend_negative:
                continue
            expected_move_pct = feature.atr_pct * max(0.75, min(1.25, magnitude + 0.25))
            min_cost_multiple = 1.35
            reason = "expanded_crypto_trend"
            stop_distance_pct = max(feature.atr_pct * 1.4, 0.0025)
            risk_fraction = 0.0015
            notional_fraction = 0.12
        elif feature.regime in {Regime.RANGE, Regime.MIXED}:
            if feature.z_score is None or abs(feature.z_score) < 0.65:
                continue
            magnitude = abs(feature.mean_reversion_score)
            if magnitude < 0.35:
                continue
            if feature.adx is not None and feature.adx > 30:
                continue
            side = Side.LONG if feature.z_score < 0 else Side.SHORT
            expected_move_pct = feature.atr_pct * max(0.70, min(1.15, magnitude + 0.20))
            min_cost_multiple = 1.25
            reason = "expanded_crypto_reversion"
            stop_distance_pct = max(feature.atr_pct * 1.25, 0.0025)
            risk_fraction = 0.0012
            notional_fraction = 0.10
        else:
            continue

        round_trip_cost_pct = quote.spread_pct + 2.0 * commission_rate
        if round_trip_cost_pct <= 0:
            continue
        cost_multiple = expected_move_pct / round_trip_cost_pct
        if cost_multiple < min_cost_multiple:
            continue

        ranking_score = magnitude * min(cost_multiple / 2.5, 1.0)
        candidates.append(
            (
                ranking_score,
                cost_multiple,
                feature,
                side,
                reason,
                stop_distance_pct,
                risk_fraction,
                notional_fraction,
            )
        )

    if not candidates:
        return StrategyDecision("v2.9", Action.HOLD, reason="expanded_crypto_no_cost_covered_edge")

    (
        ranking_score,
        cost_multiple,
        feature,
        side,
        reason,
        stop_distance_pct,
        risk_fraction,
        notional_fraction,
    ) = max(candidates, key=lambda item: item[0])
    return StrategyDecision(
        "v2.9",
        Action.OPEN,
        feature.symbol,
        side,
        min(ranking_score, 1.0),
        f"{reason}_{cost_multiple:.2f}x",
        stop_distance_pct,
        risk_fraction,
        notional_fraction,
    )
