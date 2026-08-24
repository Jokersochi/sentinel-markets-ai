from __future__ import annotations

from collections.abc import Sequence

from sentinel_agents.lab import Action, MarketFeatures, StrategyDecision, StrategyRegistry

V28_MAX_POSITIONS = 3

V28_DIVERSIFICATION_BUCKETS: dict[str, str] = {
    "BTC/USD": "crypto",
    "ETH/USD": "crypto",
    "SOL/USD": "crypto",
    "SPY": "us_equity_broad",
    "IWM": "us_equity_broad",
    "DIA": "us_equity_broad",
    "QQQ": "us_equity_growth",
    "XLK": "us_equity_growth",
    "XLF": "us_equity_sector",
    "XLV": "us_equity_sector",
    "XLE": "energy",
    "USO": "energy",
    "GLD": "metals",
    "SLV": "metals",
    "GDX": "metals",
    "TLT": "fixed_income",
    "HYG": "fixed_income",
    "LQD": "fixed_income",
    "EEM": "emerging_markets",
}


def next_global_rotation_decision(
    features: Sequence[MarketFeatures], *, held_symbols: set[str]
) -> StrategyDecision:
    """Apply the frozen v2.8 signal to the next still-diversified slot."""
    if len(held_symbols) >= V28_MAX_POSITIONS:
        return StrategyDecision("v2.8", Action.HOLD, reason="max_three_positions")

    occupied_buckets: set[str] = set()
    for symbol in held_symbols:
        bucket = V28_DIVERSIFICATION_BUCKETS.get(symbol)
        if bucket is None:
            return StrategyDecision("v2.8", Action.HOLD, reason="unknown_held_bucket")
        occupied_buckets.add(bucket)

    candidates = [
        feature
        for feature in features
        if feature.symbol not in held_symbols
        and (bucket := V28_DIVERSIFICATION_BUCKETS.get(feature.symbol)) is not None
        and bucket not in occupied_buckets
    ]
    return StrategyRegistry.global_rotation(candidates)
