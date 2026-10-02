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

    @staticmethod
    def cost_aware_anti_overtrading(
        features: Mapping[str, MarketFeatures],
        quotes: Mapping[str, MarketQuote],
        *,
        commission_rate: float,
    ) -> StrategyDecision:
        """High-conviction research variant of v2.1/v2.5.

        The expected-move proxy is deliberately conservative and is not a price forecast.
        It is used only to reject trades whose ATR-scaled opportunity is too small relative
        to the modeled round-trip spread plus commissions.
        """
        candidates: list[tuple[float, float, MarketFeatures, Side]] = []
        for symbol, feature in features.items():
            quote = quotes.get(symbol)
            if quote is None or feature.atr_pct is None:
                continue
            if not feature.feature_flags.get("reliable", True):
                continue
            if feature.regime in {Regime.STRESS, Regime.MIXED}:
                continue
            magnitude = abs(feature.score)
            if magnitude < 0.60 or feature.confirmations < 2:
                continue

            expected_move_pct = _expected_move_proxy_pct(feature)
            round_trip_cost_pct = quote.spread_pct + 2.0 * commission_rate
            if round_trip_cost_pct <= 0:
                continue
            cost_multiple = expected_move_pct / round_trip_cost_pct
            if cost_multiple < 1.75:
                continue

            side = Side.LONG if feature.score > 0 else Side.SHORT
            ranking_score = magnitude * cost_multiple
            candidates.append((ranking_score, cost_multiple, feature, side))

        if not candidates:
            return StrategyDecision("v3.5", Action.HOLD, reason="cost_aware_no_edge")

        _, cost_multiple, feature, side = max(candidates, key=lambda item: item[0])
        return StrategyDecision(
            "v3.5",
            Action.OPEN,
            feature.symbol,
            side,
            min(cost_multiple / 3.0, 1.0),
            f"cost_aware_edge_{cost_multiple:.2f}x",
            max((feature.atr_pct or 0.01) * 1.8, 0.0025),
            0.0020,
            0.18,
        )

    @staticmethod
    def persistent_cost_aware_trend(
        features: Mapping[str, MarketFeatures],
        histories: Mapping[str, list[MarketObservation]],
        quotes: Mapping[str, MarketQuote],
        *,
        commission_rate: float,
    ) -> StrategyDecision:
        """Low-turnover trend candidate with persistence, cost and chase filters.

        This forward-only research account is intentionally conservative. It combines the
        strongest observed properties of Sentinel's trend and relative-strength accounts
        without modifying either frozen strategy. A trade must have persistent EMA
        alignment, strong trend evidence, relative strength/weakness, and an ATR-scaled
        opportunity comfortably above modeled round-trip costs. Extreme z-score extension
        is rejected to reduce late entries after a move has already stretched too far.
        """
        candidates: list[tuple[float, float, MarketFeatures, Side]] = []
        for symbol, feature in features.items():
            quote = quotes.get(symbol)
            history = histories.get(symbol, [])
            if quote is None or feature.atr_pct is None:
                continue
            if not feature.feature_flags.get("reliable", True):
                continue
            if feature.regime not in {Regime.TREND, Regime.VOL_BREAKOUT}:
                continue
            if feature.confirmations < 3:
                continue
            if feature.adx is not None and feature.adx < 25:
                continue

            magnitude = abs(feature.trend_score)
            if magnitude < 0.70:
                continue
            side = Side.LONG if feature.trend_score > 0 else Side.SHORT
            if side is Side.LONG and not feature.absolute_trend_positive:
                continue
            if side is Side.SHORT and not feature.absolute_trend_negative:
                continue

            alignment = _persistent_ema_alignment(history, fast=8, slow=21, observations=3)
            if alignment == 0:
                continue
            if side is Side.LONG and alignment < 0:
                continue
            if side is Side.SHORT and alignment > 0:
                continue

            if feature.z_score is not None:
                if side is Side.LONG and feature.z_score > 2.25:
                    continue
                if side is Side.SHORT and feature.z_score < -2.25:
                    continue

            relative_edge = (
                feature.relative_strength if side is Side.LONG else 1.0 - feature.relative_strength
            )
            if relative_edge < 0.55:
                continue

            expected_move_pct = _expected_move_proxy_pct(feature)
            round_trip_cost_pct = quote.spread_pct + 2.0 * commission_rate
            if round_trip_cost_pct <= 0:
                continue
            cost_multiple = expected_move_pct / round_trip_cost_pct
            if cost_multiple < 2.25:
                continue

            normalized_cost = min(cost_multiple / 4.0, 1.0)
            ranking_score = magnitude * (0.70 + 0.30 * relative_edge) * normalized_cost
            candidates.append((ranking_score, cost_multiple, feature, side))

        if not candidates:
            return StrategyDecision("v3.6", Action.HOLD, reason="persistent_cost_trend_no_edge")

        ranking_score, cost_multiple, feature, side = max(candidates, key=lambda item: item[0])
        return StrategyDecision(
            "v3.6",
            Action.OPEN,
            feature.symbol,
            side,
            min(ranking_score, 1.0),
            f"persistent_cost_trend_{cost_multiple:.2f}x",
            max((feature.atr_pct or 0.01) * 2.0, 0.0030),
            0.0015,
            0.015,
        )


    @staticmethod
    def crypto_activity_trend(
        features: Mapping[str, MarketFeatures],
        quotes: Mapping[str, MarketQuote],
        *,
        commission_rate: float,
    ) -> StrategyDecision:
        """Higher-activity crypto trend challenger with explicit cost coverage."""
        candidates: list[tuple[float, float, MarketFeatures, Side]] = []
        for symbol, feature in features.items():
            quote = quotes.get(symbol)
            if quote is None or quote.asset_class.value != "crypto" or feature.atr_pct is None:
                continue
            if not feature.feature_flags.get("reliable", True):
                continue
            if feature.regime not in {Regime.TREND, Regime.VOL_BREAKOUT}:
                continue
            if feature.adx is not None and feature.adx < 18:
                continue
            if feature.confirmations < 1:
                continue

            magnitude = abs(feature.trend_score)
            if magnitude < 0.45:
                continue
            side = Side.LONG if feature.trend_score > 0 else Side.SHORT
            if side is Side.LONG and not feature.absolute_trend_positive:
                continue
            if side is Side.SHORT and not feature.absolute_trend_negative:
                continue

            expected_move_pct = feature.atr_pct * max(0.75, min(1.25, magnitude + 0.25))
            round_trip_cost_pct = quote.spread_pct + 2.0 * commission_rate
            if round_trip_cost_pct <= 0:
                continue
            cost_multiple = expected_move_pct / round_trip_cost_pct
            if cost_multiple < 1.35:
                continue

            ranking_score = magnitude * min(cost_multiple / 3.0, 1.0)
            candidates.append((ranking_score, cost_multiple, feature, side))

        if not candidates:
            return StrategyDecision("v3.7", Action.HOLD, reason="activity_trend_no_edge")

        ranking_score, cost_multiple, feature, side = max(candidates, key=lambda item: item[0])
        return StrategyDecision(
            "v3.7",
            Action.OPEN,
            feature.symbol,
            side,
            min(ranking_score, 1.0),
            f"activity_trend_{cost_multiple:.2f}x",
            max((feature.atr_pct or 0.01) * 1.4, 0.0025),
            0.0015,
            0.18,
        )

    @staticmethod
    def crypto_activity_reversion(
        features: Mapping[str, MarketFeatures],
        quotes: Mapping[str, MarketQuote],
        *,
        commission_rate: float,
    ) -> StrategyDecision:
        """Short-horizon crypto reversion challenger for range/mixed regimes."""
        candidates: list[tuple[float, float, MarketFeatures, Side]] = []
        for symbol, feature in features.items():
            quote = quotes.get(symbol)
            if quote is None or quote.asset_class.value != "crypto" or feature.atr_pct is None:
                continue
            if not feature.feature_flags.get("reliable", True):
                continue
            if feature.regime not in {Regime.RANGE, Regime.MIXED}:
                continue
            if feature.adx is not None and feature.adx > 30:
                continue
            if feature.z_score is None or abs(feature.z_score) < 0.65:
                continue

            magnitude = abs(feature.mean_reversion_score)
            if magnitude < 0.35:
                continue
            side = Side.LONG if feature.z_score < 0 else Side.SHORT
            expected_move_pct = feature.atr_pct * max(0.70, min(1.15, magnitude + 0.20))
            round_trip_cost_pct = quote.spread_pct + 2.0 * commission_rate
            if round_trip_cost_pct <= 0:
                continue
            cost_multiple = expected_move_pct / round_trip_cost_pct
            if cost_multiple < 1.25:
                continue

            ranking_score = magnitude * min(cost_multiple / 2.5, 1.0)
            candidates.append((ranking_score, cost_multiple, feature, side))

        if not candidates:
            return StrategyDecision("v3.8", Action.HOLD, reason="activity_reversion_no_edge")

        ranking_score, cost_multiple, feature, side = max(candidates, key=lambda item: item[0])
        return StrategyDecision(
            "v3.8",
            Action.OPEN,
            feature.symbol,
            side,
            min(ranking_score, 1.0),
            f"activity_reversion_{cost_multiple:.2f}x",
            max((feature.atr_pct or 0.01) * 1.25, 0.0025),
            0.0012,
            0.15,
        )

    @staticmethod
    def crypto_activity_rotation(
        features: Mapping[str, MarketFeatures],
        quotes: Mapping[str, MarketQuote],
        *,
        commission_rate: float,
    ) -> StrategyDecision:
        """Directional crypto rotation challenger across BTC/ETH/SOL."""
        candidates: list[tuple[float, float, MarketFeatures, Side]] = []
        for symbol, feature in features.items():
            quote = quotes.get(symbol)
            if quote is None or quote.asset_class.value != "crypto" or feature.atr_pct is None:
                continue
            if not feature.feature_flags.get("reliable", True) or feature.regime is Regime.STRESS:
                continue

            magnitude = abs(feature.trend_score)
            if magnitude < 0.35:
                continue
            side = Side.LONG if feature.trend_score > 0 else Side.SHORT
            relative_edge = (
                feature.relative_strength if side is Side.LONG else 1.0 - feature.relative_strength
            )
            if relative_edge < 0.48:
                continue

            expected_move_pct = feature.atr_pct * max(0.70, min(1.20, magnitude + 0.20))
            round_trip_cost_pct = quote.spread_pct + 2.0 * commission_rate
            if round_trip_cost_pct <= 0:
                continue
            cost_multiple = expected_move_pct / round_trip_cost_pct
            if cost_multiple < 1.25:
                continue

            ranking_score = (
                0.70 * magnitude + 0.30 * relative_edge
            ) * min(cost_multiple / 2.5, 1.0)
            candidates.append((ranking_score, cost_multiple, feature, side))

        if not candidates:
            return StrategyDecision("v3.9", Action.HOLD, reason="activity_rotation_no_edge")

        ordered = sorted(candidates, key=lambda item: item[0], reverse=True)
        ranking_score, cost_multiple, feature, side = ordered[0]
        if len(ordered) > 1 and ranking_score - ordered[1][0] < 0.02:
            return StrategyDecision("v3.9", Action.HOLD, reason="activity_rotation_not_separated")

        return StrategyDecision(
            "v3.9",
            Action.OPEN,
            feature.symbol,
            side,
            min(ranking_score, 1.0),
            f"activity_rotation_{cost_multiple:.2f}x",
            max((feature.atr_pct or 0.01) * 1.5, 0.0025),
            0.0015,
            0.20,
        )


def _expected_move_proxy_pct(feature: MarketFeatures) -> float:
    if feature.atr_pct is None:
        return 0.0
    conviction = max(0.75, min(1.25, abs(feature.score) + 0.25))
    return feature.atr_pct * conviction


def _persistent_ema_alignment(
    history: list[MarketObservation], *, fast: int, slow: int, observations: int
) -> int:
    prices = [item.midpoint for item in history]
    if observations <= 0 or len(prices) < slow + observations - 1:
        return 0
    alignments: list[int] = []
    for offset in range(observations):
        values = prices if offset == 0 else prices[:-offset]
        fast_value = _ema(values, fast)
        slow_value = _ema(values, slow)
        if fast_value > slow_value:
            alignments.append(1)
        elif fast_value < slow_value:
            alignments.append(-1)
        else:
            alignments.append(0)
    if all(value > 0 for value in alignments):
        return 1
    if all(value < 0 for value in alignments):
        return -1
    return 0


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
    changes = [current - previous for previous, current in zip(prices, prices[1:], strict=False)]
    recent = changes[-period:]
    gains = sum(max(change, 0.0) for change in recent) / period
    losses = sum(max(-change, 0.0) for change in recent) / period
    if losses <= 1e-12:
        return 100.0
    rs = gains / losses
    return 100.0 - (100.0 / (1.0 + rs))
