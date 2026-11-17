"""Forward-only cost-stressed PAPER challenger (no historical v2.9 tuning)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta

from sentinel_agents.lab import (
    Action,
    MarketFeatures,
    MarketQuote,
    Regime,
    Side,
    StrategyDecision,
)

from .market_data import V29_CRYPTO_SYMBOLS
from .models import MarketObservation

VERSION = "v3.10"
MIN_LIVE_SAMPLES = 26
MAX_OBSERVATION_AGE = timedelta(hours=2)
MAX_QUOTE_AGE = timedelta(minutes=2)
MAX_SPREAD_PCT = 0.0010
MIN_BOOK_DEPTH_MULTIPLE = 5.0
TEST_NOTIONAL_USD = 100.0
STRESSED_COST_COVERAGE = 2.0


def next_forward_cost_guard_decision(
    features: Mapping[str, MarketFeatures],
    histories: Mapping[str, list[MarketObservation]],
    quotes: Mapping[str, MarketQuote],
    *,
    now: datetime,
    commission_rate: float,
    held_symbols: set[str],
    gate_outcomes: dict[str, str] | None = None,
) -> StrategyDecision:
    """Conservative economic/market-quality gates, NOT a proven alpha forecast.

    COSTx2 budget models four one-way commissions and one round-trip spread;
    DELAY proxy adds another full spread. Observed ATR and momentum are opportunity
    proxies, NOT forecasts. A separate forward stress report decides robustness.
    """
    if held_symbols:
        return StrategyDecision(VERSION, Action.HOLD, reason="one_crypto_position_only")
    if now.utcoffset() is None or not 0 < commission_rate < 1:
        return StrategyDecision(VERSION, Action.HOLD, reason="invalid_runtime_inputs")

    def record_gate(symbol: str, reason: str) -> None:
        if gate_outcomes is not None:
            gate_outcomes[symbol] = reason

    candidates: list[tuple[float, str, Side, float, float]] = []
    for symbol in sorted(V29_CRYPTO_SYMBOLS):
        feature = features.get(symbol)
        quote = quotes.get(symbol)
        history = histories.get(symbol, [])
        if feature is None or quote is None or feature.atr_pct is None:
            record_gate(symbol, "missing_eligible_market_inputs")
            continue
        if not feature.feature_flags.get("reliable", False):
            record_gate(symbol, "unreliable_features")
            continue
        if feature.regime not in {Regime.TREND, Regime.VOL_BREAKOUT}:
            record_gate(symbol, "not_trend_regime")
            continue
        if abs(feature.trend_score) < 0.65 or feature.confirmations < 2:
            record_gate(symbol, "insufficient_trend_confirmation")
            continue
        if feature.adx is None or feature.adx < 25:
            record_gate(symbol, "weak_adx")
            continue
        if not 0 < feature.atr_pct < 1:
            record_gate(symbol, "invalid_atr")
            continue
        if not _is_live_history(history, now):
            record_gate(symbol, "insufficient_live_history")
            continue
        if quote.asset_class.value != "crypto" or not quote.market_open:
            record_gate(symbol, "non_crypto_or_closed_market")
            continue
        # The async Kraken response may arrive seconds after cycle start.
        # Reject timestamps beyond the two-minute in-flight request window.
        if quote.timestamp.utcoffset() is None or quote.timestamp > now + MAX_QUOTE_AGE:
            record_gate(symbol, "invalid_quote_time")
            continue
        if now - quote.timestamp > MAX_QUOTE_AGE:
            record_gate(symbol, "stale_quote")
            continue
        if quote.bid <= 0 or quote.ask < quote.bid:
            record_gate(symbol, "invalid_book_prices")
            continue
        if not 0 < quote.spread_pct <= MAX_SPREAD_PCT:
            record_gate(symbol, "spread_too_wide")
            continue

        direction = 1 if feature.trend_score > 0 else -1
        if direction > 0 and not feature.absolute_trend_positive:
            record_gate(symbol, "positive_trend_not_confirmed")
            continue
        if direction < 0 and not feature.absolute_trend_negative:
            record_gate(symbol, "negative_trend_not_confirmed")
            continue
        side = Side.LONG if direction > 0 else Side.SHORT
        if feature.z_score is not None and direction * feature.z_score > 2.0:
            record_gate(symbol, "overextended_z_score")
            continue

        recent = history[-MIN_LIVE_SAMPLES:]
        prices = [observation.midpoint for observation in recent]
        if _persistent_ema_direction(prices) != direction:
            record_gate(symbol, "ema_persistence_not_confirmed")
            continue
        six_step_move = prices[-1] / prices[-7] - 1.0
        if direction * six_step_move <= 0:
            record_gate(symbol, "recent_momentum_reversed")
            continue

        if quote.bid_size is None or quote.ask_size is None:
            record_gate(symbol, "missing_executable_book_size")
            continue
        entry_price = quote.ask if side is Side.LONG else quote.bid
        expected_quantity = TEST_NOTIONAL_USD / entry_price
        if min(quote.bid_size, quote.ask_size) < MIN_BOOK_DEPTH_MULTIPLE * expected_quantity:
            record_gate(symbol, "insufficient_book_depth")
            continue

        stressed_cost_pct = 4.0 * commission_rate + 2.0 * quote.spread_pct
        opportunity_proxy_pct = min(feature.atr_pct, abs(six_step_move))
        if opportunity_proxy_pct < STRESSED_COST_COVERAGE * stressed_cost_pct:
            record_gate(symbol, "costx2_delay_budget_not_covered")
            continue

        cost_coverage = opportunity_proxy_pct / stressed_cost_pct
        ranking = abs(feature.trend_score) * cost_coverage
        stop_distance = max(1.5 * feature.atr_pct, 0.005)
        candidates.append((ranking, symbol, side, cost_coverage, stop_distance))
        record_gate(symbol, "eligible")

    if not candidates:
        return StrategyDecision(VERSION, Action.HOLD, reason="forward_cost_quality_gate")

    rank, symbol, side, coverage, stop_distance = max(
        candidates, key=lambda item: (item[0], item[1])
    )
    return StrategyDecision(
        VERSION,
        Action.OPEN,
        symbol,
        side,
        min(rank / 5.0, 1.0),
        f"forward_cost_guard_{coverage:.2f}x",
        stop_distance,
        0.0010,
        0.10,
    )


def _is_live_history(history: list[MarketObservation], now: datetime) -> bool:
    if len(history) < MIN_LIVE_SAMPLES:
        return False
    # Future or timezone-ambiguous records anywhere in the feature window
    # must not influence even indirectly derived feature scores.
    if any(item.captured_at.utcoffset() is None for item in history):
        return False
    if any(item.captured_at > now for item in history):
        return False
    recent = history[-MIN_LIVE_SAMPLES:]
    if any(item.captured_at.utcoffset() is None for item in recent):
        return False
    if any(item.captured_at > now or item.midpoint <= 0 for item in recent):
        return False
    if any(item.source != "kraken_public_topbook" for item in recent):
        return False
    if any(
        right.captured_at <= left.captured_at
        for left, right in zip(recent, recent[1:], strict=False)
    ):
        return False
    return now - recent[-1].captured_at <= MAX_OBSERVATION_AGE


def _ema(values: list[float], period: int) -> float:
    weight = 2.0 / (period + 1.0)
    current = values[0]
    for value in values[1:]:
        current = weight * value + (1.0 - weight) * current
    return current


def _persistent_ema_direction(prices: list[float]) -> int:
    if len(prices) < MIN_LIVE_SAMPLES:
        return 0
    signs: list[int] = []
    for offset in (2, 1, 0):
        sample = prices if offset == 0 else prices[:-offset]
        fast, slow = _ema(sample, 8), _ema(sample, 21)
        signs.append(1 if fast > slow else -1 if fast < slow else 0)
    if signs == [1, 1, 1]:
        return 1
    if signs == [-1, -1, -1]:
        return -1
    return 0
