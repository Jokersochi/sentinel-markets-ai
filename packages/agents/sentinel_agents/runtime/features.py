from __future__ import annotations

import math
import statistics
from dataclasses import replace

from sentinel_agents.lab import MarketFeatures, Regime

from .models import MarketObservation


class FeatureBuilder:
    min_reliable_samples: int = 4

    def build(self, symbol: str, history: list[MarketObservation]) -> MarketFeatures:
        if not history:
            return MarketFeatures(symbol=symbol, regime=Regime.MIXED)
        prices = [item.midpoint for item in history]
        latest = history[-1]
        returns = _simple_returns(prices)
        atr_pct = max(statistics.fmean(abs(item) for item in returns), 0.0025) if returns else 0.01
        if len(prices) >= self.min_reliable_samples:
            momentum = prices[-1] / prices[max(0, len(prices) - 6)] - 1.0
        else:
            momentum = latest.change_percent_24h / 100.0
        trend_scale = max(atr_pct * 4.0, 0.01)
        trend_score = math.tanh(momentum / trend_scale)

        z_score = _z_score(prices[-12:])
        mean_reversion_score = -math.tanh(z_score / 1.5)
        if len(returns) >= 2:
            realized_vol = statistics.pstdev(returns) * math.sqrt(24.0 * 365.0)
        else:
            realized_vol = abs(latest.change_percent_24h) / 100.0 * math.sqrt(365.0)

        if realized_vol >= 1.8:
            regime = Regime.STRESS
        elif abs(trend_score) >= 0.45:
            regime = Regime.TREND
        elif abs(z_score) >= 0.75:
            regime = Regime.RANGE
        else:
            regime = Regime.MIXED

        if regime is Regime.TREND:
            score = trend_score
        elif regime is Regime.RANGE:
            score = mean_reversion_score
        else:
            score = math.tanh(latest.change_percent_24h / 6.0)

        relative_strength = 0.5 + 0.5 * math.tanh(latest.change_percent_24h / 10.0)
        confirmations = sum(
            (
                abs(z_score) >= 1.0,
                abs(mean_reversion_score) >= 0.55,
                abs(latest.change_percent_24h) >= 1.0,
            )
        )
        reliable = len(history) >= self.min_reliable_samples
        return MarketFeatures(
            symbol=symbol,
            regime=regime,
            score=score,
            trend_score=trend_score,
            mean_reversion_score=mean_reversion_score,
            relative_strength=relative_strength,
            realized_vol=realized_vol,
            atr_pct=atr_pct,
            adx=min(50.0, abs(trend_score) * 55.0),
            z_score=z_score,
            absolute_trend_positive=momentum > 0,
            absolute_trend_negative=momentum < 0,
            confirmations=confirmations,
            feature_flags={"reliable": reliable},
        )

    def build_pair(
        self,
        first: MarketFeatures,
        first_history: list[MarketObservation],
        second_history: list[MarketObservation],
    ) -> MarketFeatures:
        sample_count = min(len(first_history), len(second_history), 48)
        if sample_count < 6:
            return replace(first, correlation=None, pair_z_score=None)
        first_prices = [item.midpoint for item in first_history[-sample_count:]]
        second_prices = [item.midpoint for item in second_history[-sample_count:]]
        first_returns = _simple_returns(first_prices)
        second_returns = _simple_returns(second_prices)
        correlation = _correlation(first_returns, second_returns)
        spreads = [
            math.log(a) - math.log(b) for a, b in zip(first_prices, second_prices, strict=True)
        ]
        pair_z_score = _z_score(spreads)
        return replace(first, correlation=correlation, pair_z_score=pair_z_score)


def _simple_returns(prices: list[float]) -> list[float]:
    returns: list[float] = []
    for previous, current in zip(prices, prices[1:], strict=False):
        if previous > 0:
            returns.append(current / previous - 1.0)
    return returns


def _z_score(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    deviation = statistics.pstdev(values)
    if deviation <= 1e-12:
        return 0.0
    return (values[-1] - statistics.fmean(values)) / deviation


def _correlation(first: list[float], second: list[float]) -> float | None:
    sample_count = min(len(first), len(second))
    if sample_count < 3:
        return None
    first_values = first[-sample_count:]
    second_values = second[-sample_count:]
    first_mean = statistics.fmean(first_values)
    second_mean = statistics.fmean(second_values)
    covariance = statistics.fmean(
        (a - first_mean) * (b - second_mean)
        for a, b in zip(first_values, second_values, strict=True)
    )
    first_std = statistics.pstdev(first_values)
    second_std = statistics.pstdev(second_values)
    denominator = first_std * second_std
    if denominator <= 1e-12:
        return None
    return max(-1.0, min(1.0, covariance / denominator))
