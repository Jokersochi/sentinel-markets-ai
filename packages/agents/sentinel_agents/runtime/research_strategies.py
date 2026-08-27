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

from .models import MarketObservation


class ResearchStrategyRegistry:
    """Clean-room research adaptations of public strategy ideas.

    These are paper-only shadow candidates. They intentionally reuse Sentinel's
    existing execution, cost, risk, and ledger model instead of copying third-party code.
    """

    @staticmethod
    def quantconnect_momentum(features: Sequence[MarketFeatures]) -> StrategyDecision:
        candidates = [
            item
            for item in features
            if item.feature_flags.get("reliable", True)
            and item.absolute_trend_positive
            and item.regime not in {Regime.STRESS, Regime.MIXED}
        ]
        if len(candidates) < 2:
            return StrategyDecision("v3.0", Action.HOLD, reason="momentum_universe_too_small")
        ranked = sorted(
            candidates,
            key=lambda item: 0.65 * item.relative_strength + 0.35 * max(item.trend_score, 0.0),
            reverse=True,
        )
        top, runner_up = ranked[0], ranked[1]
        top_score = 0.65 * top.relative_strength + 0.35 * max(top.trend_score, 0.0)
        runner_score = 0.65 * runner_up.relative_strength + 0.35 * max(runner_up.trend_score, 0.0)
        if top_score < 0.62 or top_score - runner_score < 0.035 or top.atr_pct is None:
            return StrategyDecision("v3.0", Action.HOLD, reason="momentum_not_separated")
        return StrategyDecision(
            "v3.0",
            Action.OPEN,
            top.symbol,
            Side.LONG,
            top_score,
            "qc_inspired_relative_momentum",
            max(top.atr_pct * 1.8, 0.0025),
            0.0025,
            0.25,
        )

    @staticmethod
    def freqtrade_ema_trend(
        features: Mapping[str, MarketFeatures],
        histories: Mapping[str, list[MarketObservation]],
    ) -> StrategyDecision:
        signals: list[tuple[float, MarketFeatures, Side]] = []
        for symbol, feature in features.items():
            history = histories.get(symbol, [])
            cross = _ema_cross(history, fast=8, slow=21)
            if cross == 0 or feature.atr_pct is None:
                continue
            if feature.adx is not None and feature.adx < 25:
                continue
            side = Side.LONG if cross > 0 else Side.SHORT
            if side is Side.LONG and feature.trend_score <= 0:
                continue
            if side is Side.SHORT and feature.trend_score >= 0:
                continue
            signals.append((abs(feature.trend_score), feature, side))
        if not signals:
            return StrategyDecision("v3.1", Action.HOLD, reason="ema_adx_no_cross")
        _, feature, side = max(signals, key=lambda item: item[0])
        return StrategyDecision(
            "v3.1",
            Action.OPEN,
            feature.symbol,
            side,
            abs(feature.trend_score),
            "freqtrade_inspired_ema_adx_cross",
            max((feature.atr_pct or 0.01) * 2.0, 0.003),
            0.0025,
            0.20,
        )

    @staticmethod
    def jesse_rsi2(
        features: Mapping[str, MarketFeatures],
        histories: Mapping[str, list[MarketObservation]],
    ) -> StrategyDecision:
        candidates: list[tuple[float, MarketFeatures]] = []
        for symbol, feature in features.items():
            history = histories.get(symbol, [])
            rsi2 = _rsi(history, period=2)
            if rsi2 is None or feature.atr_pct is None:
                continue
            if (
                rsi2 <= 10
                and feature.absolute_trend_positive
                and feature.regime is not Regime.STRESS
            ):
                candidates.append((10 - rsi2, feature))
        if not candidates:
            return StrategyDecision("v3.2", Action.HOLD, reason="rsi2_not_oversold_in_uptrend")
        _, feature = max(candidates, key=lambda item: item[0])
        return StrategyDecision(
            "v3.2",
            Action.OPEN,
            feature.symbol,
            Side.LONG,
            abs(feature.mean_reversion_score),
            "jesse_inspired_rsi2_reversion",
            max((feature.atr_pct or 0.01) * 1.5, 0.0025),
            0.0020,
            0.15,
        )

    @staticmethod
    def nautilus_ema_atr(
        features: Mapping[str, MarketFeatures],
        histories: Mapping[str, list[MarketObservation]],
    ) -> StrategyDecision:
        signals: list[tuple[float, MarketFeatures, Side]] = []
        for symbol, feature in features.items():
            cross = _ema_cross(histories.get(symbol, []), fast=10, slow=20)
            if cross == 0 or feature.atr_pct is None or feature.regime is Regime.STRESS:
                continue
            side = Side.LONG if cross > 0 else Side.SHORT
            signals.append((abs(feature.trend_score), feature, side))
        if not signals:
            return StrategyDecision("v3.3", Action.HOLD, reason="nautilus_ema_no_cross")
        _, feature, side = max(signals, key=lambda item: item[0])
        return StrategyDecision(
            "v3.3",
            Action.OPEN,
            feature.symbol,
            side,
            abs(feature.trend_score),
            "nautilus_inspired_ema_atr",
            max((feature.atr_pct or 0.01) * 3.0, 0.003),
            0.0020,
            0.20,
        )

    @staticmethod
    def hummingbot_market_making_scout(
        quotes: Mapping[str, MarketQuote],
    ) -> StrategyDecision:
        crypto = [quote for quote in quotes.values() if quote.asset_class.value == "crypto"]
        if not crypto:
            return StrategyDecision("v3.4", Action.HOLD, reason="mm_no_crypto_quote")
        best = min(crypto, key=lambda quote: quote.spread_pct)
        if best.spread_pct > 0.0010:
            return StrategyDecision("v3.4", Action.HOLD, reason="mm_spread_too_wide")
        if (best.bid_size or 0.0) <= 0 or (best.ask_size or 0.0) <= 0:
            return StrategyDecision("v3.4", Action.HOLD, reason="mm_missing_top_book_size")
        # Sentinel's current broker models marketable fills, not resting maker orders.
        # Trading this account before a passive-fill simulator exists would overstate edge.
        return StrategyDecision(
            "v3.4",
            Action.HOLD,
            symbol=best.symbol,
            score=max(0.0, 1.0 - best.spread_pct / 0.0010),
            reason="mm_passive_fill_model_required",
        )


def _ema_cross(history: list[MarketObservation], *, fast: int, slow: int) -> int:
    prices = [item.midpoint for item in history]
    if len(prices) < slow + 1:
        return 0
    fast_now = _ema(prices, fast)
    slow_now = _ema(prices, slow)
    fast_prev = _ema(prices[:-1], fast)
    slow_prev = _ema(prices[:-1], slow)
    if fast_prev <= slow_prev and fast_now > slow_now:
        return 1
    if fast_prev >= slow_prev and fast_now < slow_now:
        return -1
    return 0


def _ema(values: list[float], period: int) -> float:
    alpha = 2.0 / (period + 1.0)
    current = values[0]
    for value in values[1:]:
        current = alpha * value + (1.0 - alpha) * current
    return current


def _rsi(history: list[MarketObservation], *, period: int) -> float | None:
    prices = [item.midpoint for item in history]
    if len(prices) < period + 2:
        return None
    changes = [
        current - previous for previous, current in zip(prices, prices[1:], strict=False)
    ]
    recent = changes[-period:]
    gains = sum(max(change, 0.0) for change in recent) / period
    losses = sum(max(-change, 0.0) for change in recent) / period
    if losses <= 1e-12:
        return 100.0
    rs = gains / losses
    return 100.0 - (100.0 / (1.0 + rs))
