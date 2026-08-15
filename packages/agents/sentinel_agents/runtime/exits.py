from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Mapping, Sequence

from sentinel_agents.lab import MarketFeatures, PaperAccount, Regime, Side


@dataclass(frozen=True, slots=True)
class ExitDecision:
    close: bool
    reason: str = ""


def should_exit_position(
    *,
    account: PaperAccount,
    symbol: str,
    feature: MarketFeatures | None,
    all_features: Sequence[MarketFeatures],
    now: datetime,
    pair_feature: MarketFeatures | None = None,
) -> ExitDecision:
    position = account.positions.get(symbol)
    if position is None:
        return ExitDecision(False)

    age = now - position.opened_at
    version = account.version

    if version == "v2.6":
        if pair_feature is None or pair_feature.correlation is None or pair_feature.pair_z_score is None:
            return ExitDecision(False)
        if pair_feature.correlation < 0.60:
            return ExitDecision(True, "pair_relationship_broken")
        if abs(pair_feature.pair_z_score) <= 0.50:
            return ExitDecision(True, "pair_mean_reverted")
        if age >= timedelta(hours=24):
            return ExitDecision(True, "pair_time_stop")
        return ExitDecision(False)

    if feature is None:
        return ExitDecision(False)

    if feature.regime is Regime.STRESS:
        return ExitDecision(True, "stress_exit")

    if version == "v2.2":
        if feature.regime not in {Regime.TREND, Regime.VOL_BREAKOUT}:
            return ExitDecision(True, "trend_regime_lost")
        if _signal_reversed(position.side, feature.trend_score):
            return ExitDecision(True, "trend_reversal")
        if age >= timedelta(hours=72):
            return ExitDecision(True, "trend_time_stop")
        return ExitDecision(False)

    if version == "v2.3":
        if _range_target_reached(position.side, feature.z_score):
            return ExitDecision(True, "range_mean_reached")
        if feature.regime not in {Regime.RANGE, Regime.MIXED}:
            return ExitDecision(True, "range_regime_lost")
        if age >= timedelta(hours=12):
            return ExitDecision(True, "range_time_stop")
        return ExitDecision(False)

    if version == "v2.4":
        if not feature.absolute_trend_positive or feature.relative_strength < 0.50:
            return ExitDecision(True, "relative_strength_lost")
        strongest = max(all_features, key=lambda item: item.relative_strength, default=None)
        if strongest is not None and strongest.symbol != symbol:
            if strongest.relative_strength - feature.relative_strength >= 0.05:
                return ExitDecision(True, "relative_strength_rotated")
        if age >= timedelta(hours=24):
            return ExitDecision(True, "relative_strength_time_stop")
        return ExitDecision(False)

    if version == "v2.7":
        if age >= timedelta(hours=6):
            return ExitDecision(True, "random_control_time_stop")
        return ExitDecision(False)

    if version == "v2.8":
        if not feature.absolute_trend_positive or feature.regime in {Regime.STRESS, Regime.MIXED}:
            return ExitDecision(True, "rotation_signal_lost")
        strongest = max(all_features, key=lambda item: item.score, default=None)
        if strongest is not None and strongest.symbol != symbol:
            if strongest.score - feature.score >= 0.04:
                return ExitDecision(True, "rotation_winner_changed")
        if age >= timedelta(hours=24):
            return ExitDecision(True, "rotation_time_stop")
        return ExitDecision(False)

    # v2 control, v2.1 balanced and v2.5 volatility-adaptive use the
    # ensemble score direction as their primary lifecycle signal.
    if _signal_reversed(position.side, feature.score):
        return ExitDecision(True, "ensemble_reversal")
    if abs(feature.score) < 0.15 and age >= timedelta(hours=2):
        return ExitDecision(True, "ensemble_edge_gone")
    if age >= timedelta(hours=24):
        return ExitDecision(True, "ensemble_time_stop")
    return ExitDecision(False)


def trailing_stop_candidate(
    *, position_side: Side, entry_price: float, current_stop: float, executable_price: float, atr_pct: float | None
) -> float | None:
    initial_risk = abs(entry_price - current_stop)
    if initial_risk <= 0:
        return None
    direction = 1.0 if position_side is Side.LONG else -1.0
    profit = direction * (executable_price - entry_price)
    r_multiple = profit / initial_risk
    candidate = current_stop
    if r_multiple >= 1.0:
        candidate = max(candidate, entry_price) if position_side is Side.LONG else min(candidate, entry_price)
    if r_multiple >= 1.5 and atr_pct is not None and atr_pct > 0:
        distance = executable_price * atr_pct * 2.0
        trail = executable_price - distance if position_side is Side.LONG else executable_price + distance
        candidate = max(candidate, trail) if position_side is Side.LONG else min(candidate, trail)
    if candidate == current_stop:
        return None
    return candidate


def _signal_reversed(side: Side, signal: float) -> bool:
    if side is Side.LONG:
        return signal <= 0.0
    return signal >= 0.0


def _range_target_reached(side: Side, z_score: float | None) -> bool:
    if z_score is None:
        return False
    if side is Side.LONG:
        return z_score >= 0.0
    return z_score <= 0.0
