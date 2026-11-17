"""Forward-only liquidity-aware PAPER activity control, not a proven alpha strategy.

This cohort intentionally collects frequent small, cost-recorded executable trades for
comparison against CASH/RANDOM. Never infer expected profitability from activity count.
Frozen v2-v2.8 and retired v2.9 are not modified.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta

from sentinel_agents.lab import (
    Action,
    AssetClass,
    MarketFeatures,
    MarketQuote,
    Regime,
    Side,
    StrategyDecision,
)

from .market_data import V29_CRYPTO_SYMBOLS
from .models import MarketObservation

VERSION = "v3.11"
MAX_POSITIONS = 3
MAX_ENTRY_USD = 25.0
MIN_ENTRY_USD = 7.0
MAX_TOP_BOOK_FRACTION = 0.14  # stricter than broker's 0.20 hard limit
MAX_SPREAD_PCT = 0.0008
MAX_QUOTE_AGE = timedelta(minutes=2)
MAX_TRADE_AGE = timedelta(minutes=10)
MAX_HISTORY_AGE = timedelta(hours=2)
HOLD_PERIOD = timedelta(hours=3)
MIN_LIVE_HISTORY = 4


def next_liquidity_probe_decision(
    features: Mapping[str, MarketFeatures],
    histories: Mapping[str, list[MarketObservation]],
    quotes: Mapping[str, MarketQuote],
    *,
    now: datetime,
    commission_rate: float,
    held_symbols: set[str],
) -> StrategyDecision:
    """Pick a small executable PAPER probe; enforce true bid/ask liquidity before entry."""
    if len(held_symbols) >= MAX_POSITIONS:
        return StrategyDecision(VERSION, Action.HOLD, reason="probe_position_cap")
    if now.utcoffset() is None or not 0 < commission_rate < 1:
        return StrategyDecision(VERSION, Action.HOLD, reason="probe_invalid_inputs")

    candidates: list[tuple[float, str, Side, float, float]] = []
    for symbol in sorted(V29_CRYPTO_SYMBOLS):
        if symbol in held_symbols:
            continue
        feature = features.get(symbol)
        quote = quotes.get(symbol)
        history = histories.get(symbol, [])
        if feature is None or quote is None or feature.atr_pct is None:
            continue
        if not feature.feature_flags.get("reliable", False):
            continue
        if feature.regime is Regime.STRESS or not 0 < feature.atr_pct <= 0.10:
            continue
        if len(history) < MIN_LIVE_HISTORY:
            continue
        recent = history[-MIN_LIVE_HISTORY:]
        if any(item.source != "kraken_public_topbook" for item in recent):
            continue
        if any(
            item.captured_at.utcoffset() is None or item.captured_at > now
            for item in recent
        ):
            continue
        if any(
            later.captured_at <= earlier.captured_at
            for earlier, later in zip(recent, recent[1:], strict=False)
        ):
            continue
        if now - recent[-1].captured_at > MAX_HISTORY_AGE:
            continue
        if quote.asset_class is not AssetClass.CRYPTO or not quote.market_open:
            continue
        if quote.timestamp.utcoffset() is None or quote.last_trade_timestamp is None:
            continue
        if quote.last_trade_timestamp.utcoffset() is None:
            continue
        if not -MAX_QUOTE_AGE <= now - quote.timestamp <= MAX_QUOTE_AGE:
            continue
        if not -MAX_QUOTE_AGE <= now - quote.last_trade_timestamp <= MAX_TRADE_AGE:
            continue
        if quote.bid <= 0 or quote.ask < quote.bid:
            continue
        if not 0 < quote.spread_pct <= MAX_SPREAD_PCT:
            continue
        # This is an execution-control benchmark; a small directional proxy is
        # sufficient, unlike the statistically unproven forecast needed for alpha.
        if abs(feature.trend_score) >= 0.05:
            side = Side.LONG if feature.trend_score > 0 else Side.SHORT
            proxy = abs(feature.trend_score)
        elif abs(feature.mean_reversion_score) >= 0.05:
            side = Side.LONG if feature.mean_reversion_score > 0 else Side.SHORT
            proxy = abs(feature.mean_reversion_score)
        else:
            continue
        entry_price = quote.ask if side is Side.LONG else quote.bid
        executable_size = quote.ask_size if side is Side.LONG else quote.bid_size
        if executable_size is None or executable_size <= 0:
            continue
        book_capacity_usd = executable_size * entry_price * MAX_TOP_BOOK_FRACTION
        order_usd = min(MAX_ENTRY_USD, book_capacity_usd)
        if order_usd < MIN_ENTRY_USD:
            continue
        # Conservative observed-volatility budget, NOT an expectation of net edge.
        if feature.atr_pct < 2.0 * commission_rate + quote.spread_pct:
            continue
        stop_distance = max(1.25 * feature.atr_pct, 0.0075)
        if 0.5 / stop_distance < MIN_ENTRY_USD:
            continue

        liquidity_score = min(1.0, order_usd / MAX_ENTRY_USD)
        quality_score = (1.0 - quote.spread_pct / MAX_SPREAD_PCT)
        rank = liquidity_score * quality_score * (0.5 + 0.5 * min(proxy, 1.0))
        candidates.append((rank, symbol, side, order_usd, stop_distance))

    if not candidates:
        return StrategyDecision(VERSION, Action.HOLD, reason="probe_no_executable_market")

    rank, symbol, side, order_usd, stop_distance = max(
        candidates, key=lambda item: (item[0], item[1])
    )
    return StrategyDecision(
        VERSION,
        Action.OPEN,
        symbol,
        side,
        rank,
        "liquidity_probe_not_alpha",
        stop_distance,
        0.0005,
        order_usd / 1000.0,
    )
