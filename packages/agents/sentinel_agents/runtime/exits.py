from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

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
        if (
            pair_feature is None
            or pair_feature.correlation is None
            or pair_feature.pair_z_score is None
        ):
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
        if (
            strongest is not None
            and strongest.symbol != symbol
            and strongest.relative_strength - feature.relative_strength >= 0.05
        ):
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
        if (
            strongest is not None
            and strongest.symbol != symbol
            and strongest.score - feature.score >= 0.04
        ):
            return ExitDecision(True, "rotation_winner_changed")
        if age >= timedelta(hours=24):
            return ExitDecision(True, "rotation_time_stop")
        return ExitDecision(False)

    if version == "v2.9":
        entry_reason = position.entry_reason or ""
        if "reversion" in entry_reason:
            if _range_target_reached(position.side, feature.z_score):
                return ExitDecision(True, "expanded_crypto_mean_reached")
            if feature.regime not in {Regime.RANGE, Regime.MIXED}:
                return ExitDecision(True, "expanded_crypto_reversion_regime_lost")
            if age >= timedelta(hours=6):
                return ExitDecision(True, "expanded_crypto_reversion_time_stop")
            return ExitDecision(False)

        if _signal_reversed(position.side, feature.trend_score):
            return ExitDecision(True, "expanded_crypto_trend_reversal")
        if feature.regime not in {Regime.TREND, Regime.VOL_BREAKOUT}:
            return ExitDecision(True, "expanded_crypto_trend_regime_lost")
        if abs(feature.trend_score) < 0.20 and age >= timedelta(hours=2):
            return ExitDecision(True, "expanded_crypto_trend_edge_gone")
        if age >= timedelta(hours=12):
            return ExitDecision(True, "expanded_crypto_trend_time_stop")
        return ExitDecision(False)

    if version == "v3.11":
        # Fixed holding window for a small execution-control cohort.
        # Stops and portfolio drawdown protection are processed independently.
        if age >= timedelta(hours=3):
            return ExitDecision(True, "liquidity_probe_time_stop")
        return ExitDecision(False)

    if version == "v3.10":
        if feature.regime not in {Regime.TREND, Regime.VOL_BREAKOUT}:
            return ExitDecision(True, "forward_trend_regime_lost")
        if _signal_reversed(position.side, feature.trend_score):
            return ExitDecision(True, "forward_trend_reversed")
        if age >= timedelta(hours=36):
            return ExitDecision(True, "forward_trend_time_stop")
        return ExitDecision(False)

    if version == "v3.0":
        if not feature.absolute_trend_positive or feature.regime in {Regime.STRESS, Regime.MIXED}:
            return ExitDecision(True, "research_momentum_lost")
        strongest = max(all_features, key=lambda item: item.relative_strength, default=None)
        if (
            strongest is not None
            and strongest.symbol != symbol
            and strongest.relative_strength - feature.relative_strength >= 0.06
        ):
            return ExitDecision(True, "research_momentum_rotated")
        if age >= timedelta(hours=24):
            return ExitDecision(True, "research_momentum_time_stop")
        return ExitDecision(False)

    if version in {"v3.1", "v3.3"}:
        if _signal_reversed(position.side, feature.trend_score):
            return ExitDecision(True, "research_trend_reversal")
        if feature.regime not in {Regime.TREND, Regime.VOL_BREAKOUT, Regime.MIXED}:
            return ExitDecision(True, "research_trend_regime_lost")
        if age >= timedelta(hours=48):
            return ExitDecision(True, "research_trend_time_stop")
        return ExitDecision(False)

    if version == "v3.2":
        if _range_target_reached(position.side, feature.z_score):
            return ExitDecision(True, "research_rsi2_mean_reached")
        if not feature.absolute_trend_positive:
            return ExitDecision(True, "research_rsi2_trend_filter_lost")
        if age >= timedelta(hours=12):
            return ExitDecision(True, "research_rsi2_time_stop")
        return ExitDecision(False)

    if version == "v3.7":
        if _signal_reversed(position.side, feature.trend_score):
            return ExitDecision(True, "activity_trend_reversal")
        if feature.regime not in {Regime.TREND, Regime.VOL_BREAKOUT}:
            return ExitDecision(True, "activity_trend_regime_lost")
        if abs(feature.trend_score) < 0.20 and age >= timedelta(hours=2):
            return ExitDecision(True, "activity_trend_edge_gone")
        if age >= timedelta(hours=8):
            return ExitDecision(True, "activity_trend_time_stop")
        return ExitDecision(False)

    if version == "v3.8":
        if _range_target_reached(position.side, feature.z_score):
            return ExitDecision(True, "activity_reversion_mean_reached")
        if feature.regime not in {Regime.RANGE, Regime.MIXED}:
            return ExitDecision(True, "activity_reversion_regime_lost")
        if age >= timedelta(hours=6):
            return ExitDecision(True, "activity_reversion_time_stop")
        return ExitDecision(False)

    if version == "v3.9":
        if _signal_reversed(position.side, feature.trend_score):
            return ExitDecision(True, "activity_rotation_reversal")
        crypto_features = [
            item for item in all_features if item.symbol in {"BTC/USD", "ETH/USD", "SOL/USD"}
        ]
        strongest = max(crypto_features, key=lambda item: abs(item.trend_score), default=None)
        if (
            strongest is not None
            and strongest.symbol != symbol
            and abs(strongest.trend_score) - abs(feature.trend_score) >= 0.08
        ):
            return ExitDecision(True, "activity_rotation_changed")
        if age >= timedelta(hours=8):
            return ExitDecision(True, "activity_rotation_time_stop")
        return ExitDecision(False)

    # v3.4 is a no-trade readiness scout until a passive maker fill model exists.
    if version == "v3.4":
        return ExitDecision(True, "mm_scout_should_not_hold_positions")

    # v2 control, v2.1 balanced and v2.5 volatility-adaptive use the
    # ensemble score direction as their primary lifecycle signal.
    if _signal_reversed(position.side, feature.score):
        return ExitDecision(True, "ensemble_reversal")
    if abs(feature.score) < 0.15 and age >= timedelta(hours=2):
        return ExitDecision(True, "ensemble_edge_gone")
    if age >= timedelta(hours=24):
        return ExitDecision(True, "ensemble_time_stop")
    return ExitDecision(False)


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
