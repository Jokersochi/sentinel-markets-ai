from __future__ import annotations

from collections.abc import Sequence

from sentinel_agents.lab import Action, MarketFeatures, StrategyDecision, StrategyRegistry

V28_MAX_POSITIONS = 3

# Historical bucket map retained for exact audit/replay of the original 19-asset epoch.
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

# Forward-only extension. Existing symbols keep the same buckets and thresholds;
# new markets merely become eligible candidates after the policy epoch change.
V28_FORWARD_DIVERSIFICATION_BUCKETS: dict[str, str] = {
    **V28_DIVERSIFICATION_BUCKETS,
    "LINK/USD": "crypto",
    "AVAX/USD": "crypto",
    "XRP/USD": "crypto",
    "ADA/USD": "crypto",
    "DOGE/USD": "crypto",
    "LTC/USD": "crypto",
    "BCH/USD": "crypto",
    "DOT/USD": "crypto",
    "UUP": "fx",
    "FXE": "fx",
    "FXY": "fx",
    "SMH": "semiconductors",
    "XBI": "biotech",
    "KRE": "regional_banks",
    "VNQ": "real_estate",
    "XLI": "industrials",
    "XLP": "consumer_staples",
    "XLY": "consumer_discretionary",
    "XLB": "materials",
    "XLU": "utilities",
}


def next_global_rotation_decision(
    features: Sequence[MarketFeatures], *, held_symbols: set[str]
) -> StrategyDecision:
    """Apply v2.8 thresholds to the active forward diversification universe."""
    if len(held_symbols) >= V28_MAX_POSITIONS:
        return StrategyDecision("v2.8", Action.HOLD, reason="max_three_positions")

    occupied_buckets: set[str] = set()
    for symbol in held_symbols:
        bucket = V28_FORWARD_DIVERSIFICATION_BUCKETS.get(symbol)
        if bucket is None:
            return StrategyDecision("v2.8", Action.HOLD, reason="unknown_held_bucket")
        occupied_buckets.add(bucket)

    candidates = [
        feature
        for feature in features
        if feature.symbol not in held_symbols
        and (bucket := V28_FORWARD_DIVERSIFICATION_BUCKETS.get(feature.symbol)) is not None
        and bucket not in occupied_buckets
    ]
    return StrategyRegistry.global_rotation(candidates)
