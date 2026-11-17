from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from .models import (
    Action,
    MarketFeatures,
    MarketQuote,
    Regime,
    RiskLimits,
    Side,
    StrategyDecision,
)


@dataclass(frozen=True, slots=True)
class StrategySpec:
    version: str
    name: str
    limits: RiskLimits
    group: str = "main"


SPECS: dict[str, StrategySpec] = {
    "v2": StrategySpec(
        "v2",
        "control",
        RiskLimits(0.0035, 0.0075, 0.40, 0.60, 0.010, 0.020, 0.050, 0.080),
    ),
    "v2.1": StrategySpec(
        "v2.1",
        "balanced_active",
        RiskLimits(0.0030, 0.0050, 0.25, 0.60, 0.015, 0.015, 0.040, 0.060),
    ),
    "v2.2": StrategySpec(
        "v2.2",
        "trend",
        RiskLimits(0.0030, 0.0050, 0.30, 0.70, 0.015, 0.015, 0.040, 0.060),
    ),
    "v2.3": StrategySpec(
        "v2.3",
        "range",
        RiskLimits(0.0025, 0.0040, 0.20, 0.50, 0.012, 0.0125, 0.035, 0.050),
    ),
    "v2.4": StrategySpec(
        "v2.4",
        "relative_strength",
        RiskLimits(0.0030, 0.0045, 0.30, 0.60, 0.012, 0.015, 0.040, 0.060),
    ),
    "v2.5": StrategySpec(
        "v2.5",
        "vol_adaptive",
        RiskLimits(0.0030, 0.0045, 0.25, 0.60, 0.012, 0.015, 0.040, 0.060),
    ),
    "v2.6": StrategySpec(
        "v2.6",
        "pairs",
        RiskLimits(0.0030, 0.0045, 0.40, 0.60, 0.012, 0.0125, 0.035, 0.050),
    ),
    "v2.7": StrategySpec(
        "v2.7",
        "random_control",
        RiskLimits(0.0010, 0.0015, 0.10, 0.10, 0.0015, 0.010, 0.025, 0.040),
    ),
    "v2.8": StrategySpec(
        "v2.8",
        "global_rotation",
        RiskLimits(0.0025, 0.0040, 0.25, 0.60, 0.010, 0.015, 0.040, 0.060),
    ),
    "v2.9": StrategySpec(
        "v2.9",
        "expanded_crypto_activity",
        RiskLimits(0.0012, 0.0020, 0.12, 0.45, 0.008, 0.012, 0.035, 0.050),
        "research",
    ),
    "v3.11": StrategySpec(
        "v3.11",
        "liquidity_aware_paper_activity_probe",
        RiskLimits(0.0005, 0.0005, 0.025, 0.075, 0.002, 0.008, 0.020, 0.030),
        "research",
    ),
    "v3.10": StrategySpec(
        "v3.10",
        "forward_cost_stressed_trend",
        RiskLimits(0.0010, 0.0015, 0.10, 0.10, 0.002, 0.006, 0.020, 0.030),
        "research",
    ),
    "v3.0": StrategySpec(
        "v3.0",
        "qc_inspired_momentum_rotation",
        RiskLimits(0.0025, 0.0035, 0.25, 0.50, 0.010, 0.0125, 0.035, 0.050),
        "research",
    ),
    "v3.1": StrategySpec(
        "v3.1",
        "freqtrade_inspired_ema_adx",
        RiskLimits(0.0025, 0.0035, 0.20, 0.40, 0.010, 0.0125, 0.035, 0.050),
        "research",
    ),
    "v3.2": StrategySpec(
        "v3.2",
        "jesse_inspired_rsi2",
        RiskLimits(0.0020, 0.0030, 0.15, 0.30, 0.008, 0.010, 0.030, 0.045),
        "research",
    ),
    "v3.3": StrategySpec(
        "v3.3",
        "nautilus_inspired_ema_atr",
        RiskLimits(0.0020, 0.0030, 0.20, 0.40, 0.010, 0.0125, 0.035, 0.050),
        "research",
    ),
    "v3.4": StrategySpec(
        "v3.4",
        "hummingbot_mm_readiness_scout",
        RiskLimits(0.0010, 0.0015, 0.10, 0.10, 0.003, 0.010, 0.025, 0.040),
        "research",
    ),
    "v3.5": StrategySpec(
        "v3.5",
        "cost_aware_anti_overtrading",
        RiskLimits(0.0020, 0.0025, 0.18, 0.18, 0.006, 0.010, 0.030, 0.040),
        "research",
    ),
    "v3.6": StrategySpec(
        "v3.6",
        "persistent_cost_aware_trend",
        RiskLimits(0.0015, 0.0020, 0.015, 0.015, 0.003, 0.008, 0.025, 0.035),
        "research",
    ),
    "v3.7": StrategySpec(
        "v3.7",
        "crypto_activity_trend",
        RiskLimits(0.0015, 0.0020, 0.18, 0.24, 0.005, 0.010, 0.030, 0.040),
        "research",
    ),
    "v3.8": StrategySpec(
        "v3.8",
        "crypto_activity_reversion",
        RiskLimits(0.0012, 0.0018, 0.15, 0.20, 0.004, 0.009, 0.028, 0.040),
        "research",
    ),
    "v3.9": StrategySpec(
        "v3.9",
        "crypto_activity_rotation",
        RiskLimits(0.0015, 0.0020, 0.20, 0.25, 0.005, 0.010, 0.030, 0.040),
        "research",
    ),
}


class StrategyRegistry:
    @staticmethod
    def control(feature: MarketFeatures) -> StrategyDecision:
        if feature.symbol not in {"BTC/USD", "ETH/USD"}:
            return StrategyDecision("v2", Action.HOLD, reason="control_universe")
        if feature.regime is Regime.STRESS or abs(feature.score) < 0.65:
            return StrategyDecision("v2", Action.HOLD, reason="strict_threshold")
        return StrategyDecision(
            "v2",
            Action.OPEN,
            feature.symbol,
            Side.LONG if feature.score > 0 else Side.SHORT,
            abs(feature.score),
            "strict_ensemble",
            feature.atr_pct,
            0.0035,
        )

    @staticmethod
    def balanced(feature: MarketFeatures) -> StrategyDecision:
        if feature.regime is Regime.STRESS:
            return StrategyDecision("v2.1", Action.HOLD, reason="stress")
        magnitude = abs(feature.score)
        if magnitude >= 0.50:
            return StrategyDecision(
                "v2.1",
                Action.OPEN,
                feature.symbol,
                Side.LONG if feature.score > 0 else Side.SHORT,
                magnitude,
                "regular_signal",
                feature.atr_pct,
                0.0030,
            )
        if 0.35 <= magnitude < 0.50:
            return StrategyDecision(
                "v2.1",
                Action.OPEN,
                feature.symbol,
                Side.LONG if feature.score > 0 else Side.SHORT,
                magnitude,
                "probe_signal",
                feature.atr_pct or 0.01,
                0.0015,
                0.10,
            )
        return StrategyDecision("v2.1", Action.HOLD, reason="below_threshold")

    @staticmethod
    def trend(feature: MarketFeatures) -> StrategyDecision:
        if feature.regime not in {Regime.TREND, Regime.VOL_BREAKOUT}:
            return StrategyDecision("v2.2", Action.HOLD, reason="not_trend_regime")
        if abs(feature.trend_score) < 0.55 or feature.atr_pct is None:
            return StrategyDecision("v2.2", Action.HOLD, reason="trend_not_confirmed")
        if feature.adx is not None and feature.adx < 20:
            return StrategyDecision("v2.2", Action.HOLD, reason="weak_adx")
        score = abs(feature.trend_score)
        return StrategyDecision(
            "v2.2",
            Action.OPEN,
            feature.symbol,
            Side.LONG if feature.trend_score > 0 else Side.SHORT,
            score,
            "trend_confirmed",
            max(feature.atr_pct * 1.8, 0.001),
            0.0045 if score >= 0.70 else 0.0030,
        )

    @staticmethod
    def range(feature: MarketFeatures) -> StrategyDecision:
        if feature.regime is not Regime.RANGE:
            return StrategyDecision("v2.3", Action.HOLD, reason="not_range_regime")
        if feature.adx is not None and feature.adx >= 22:
            return StrategyDecision("v2.3", Action.HOLD, reason="adx_too_high")
        if feature.confirmations < 2 or abs(feature.mean_reversion_score) < 0.55:
            return StrategyDecision("v2.3", Action.HOLD, reason="insufficient_confirmation")
        if feature.atr_pct is None:
            return StrategyDecision("v2.3", Action.HOLD, reason="missing_atr")
        return StrategyDecision(
            "v2.3",
            Action.OPEN,
            feature.symbol,
            Side.LONG if feature.mean_reversion_score > 0 else Side.SHORT,
            abs(feature.mean_reversion_score),
            "range_reversion",
            max(feature.atr_pct * 1.2, 0.001),
            0.0025,
        )

    @staticmethod
    def relative_strength(features: Sequence[MarketFeatures]) -> StrategyDecision:
        candidates = [
            feature
            for feature in features
            if feature.absolute_trend_positive and feature.regime is not Regime.STRESS
        ]
        if not candidates:
            return StrategyDecision("v2.4", Action.HOLD, reason="no_positive_candidate")
        ordered = sorted(candidates, key=lambda item: item.relative_strength, reverse=True)
        top = ordered[0]
        second_score = ordered[1].relative_strength if len(ordered) > 1 else 0.0
        if top.relative_strength < 0.60 or top.relative_strength - second_score < 0.05:
            return StrategyDecision("v2.4", Action.HOLD, reason="rank_not_separated")
        return StrategyDecision(
            "v2.4",
            Action.OPEN,
            top.symbol,
            Side.LONG,
            top.relative_strength,
            "strongest_asset",
            top.atr_pct,
            0.0030,
        )

    @staticmethod
    def vol_adaptive(feature: MarketFeatures) -> StrategyDecision:
        base = StrategyRegistry.balanced(feature)
        if base.action is not Action.OPEN:
            return StrategyDecision("v2.5", Action.HOLD, reason=base.reason)
        vol = feature.realized_vol
        multiplier = 1.0
        if vol is not None:
            if vol >= 0.80:
                multiplier = 0.25
            elif vol >= 0.50:
                multiplier = 0.50
            elif vol >= 0.30:
                multiplier = 0.75
            elif vol <= 0.12:
                multiplier = 1.25
        return StrategyDecision(
            "v2.5",
            Action.OPEN,
            base.symbol,
            base.side,
            base.score,
            f"vol_scaled_{multiplier:.2f}x",
            base.stop_distance_pct,
            min(0.0045, (base.risk_fraction or 0.0030) * multiplier),
            min(0.25, (base.notional_fraction or 0.25) * multiplier),
        )

    @staticmethod
    def pairs(first: MarketFeatures, second: MarketFeatures) -> StrategyDecision:
        if first.correlation is None or first.correlation < 0.75:
            return StrategyDecision("v2.6", Action.HOLD, reason="weak_relationship")
        z_score = first.pair_z_score
        if z_score is None or abs(z_score) < 2.0:
            return StrategyDecision("v2.6", Action.HOLD, reason="spread_not_extreme")
        return StrategyDecision(
            "v2.6",
            Action.OPEN,
            first.symbol,
            Side.SHORT if z_score > 0 else Side.LONG,
            abs(z_score),
            "pair_divergence",
            0.01,
            0.0030,
            0.20,
            pair_symbol=second.symbol,
            pair_side=Side.LONG if z_score > 0 else Side.SHORT,
        )

    @staticmethod
    def random_control(
        *, now: datetime, eligible_quotes: Mapping[str, MarketQuote], allow_shorts: bool = True
    ) -> StrategyDecision:
        if now.hour not in {0, 6, 12, 18}:
            return StrategyDecision("v2.7", Action.HOLD, reason="outside_fixed_window")
        symbols = sorted(eligible_quotes)
        if not symbols:
            return StrategyDecision("v2.7", Action.HOLD, reason="no_eligible_symbols")
        token = f"{now:%Y-%m-%dT%H:00Z}|{','.join(symbols)}"
        number = int(hashlib.sha256(token.encode()).hexdigest()[:16], 16)
        choices: list[tuple[str | None, Side | None]] = [(None, None)]
        for candidate_symbol in symbols:
            choices.append((candidate_symbol, Side.LONG))
            if allow_shorts:
                choices.append((candidate_symbol, Side.SHORT))
        selected_symbol, selected_side = choices[number % len(choices)]
        if selected_symbol is None or selected_side is None:
            return StrategyDecision("v2.7", Action.HOLD, reason="deterministic_cash")
        return StrategyDecision(
            "v2.7",
            Action.OPEN,
            selected_symbol,
            selected_side,
            0.0,
            "deterministic_random",
            0.01,
            0.0010,
            0.10,
        )

    @staticmethod
    def global_rotation(features: Sequence[MarketFeatures]) -> StrategyDecision:
        reliable = [
            feature
            for feature in features
            if feature.feature_flags.get("reliable", True)
            and feature.absolute_trend_positive
            and feature.regime not in {Regime.STRESS, Regime.MIXED}
        ]
        if len(reliable) < 3:
            return StrategyDecision("v2.8", Action.HOLD, reason="fewer_than_three_candidates")
        ordered = sorted(reliable, key=lambda item: item.score, reverse=True)
        top = ordered[0]
        second = ordered[1]
        if top.score < 0.62 or top.score - second.score < 0.04:
            return StrategyDecision("v2.8", Action.HOLD, reason="rotation_not_clear")
        if top.atr_pct is None:
            return StrategyDecision("v2.8", Action.HOLD, reason="missing_atr")
        return StrategyDecision(
            "v2.8",
            Action.OPEN,
            top.symbol,
            Side.LONG,
            top.score,
            "global_rotation_winner",
            max(top.atr_pct * 1.8, 0.001),
            0.0035 if top.score >= 0.78 else 0.0025,
        )
