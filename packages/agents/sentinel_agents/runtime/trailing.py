from __future__ import annotations

from dataclasses import dataclass

from sentinel_agents.lab import MarketFeatures, MarketQuote, PaperAccount, Position, Regime, Side


@dataclass(frozen=True, slots=True)
class StopAdjustment:
    new_stop: float
    reason: str
    r_multiple: float


def trailing_stop_adjustment(
    *,
    account: PaperAccount,
    position: Position,
    quote: MarketQuote,
    feature: MarketFeatures | None,
) -> StopAdjustment | None:
    if feature is None or not _eligible(account.version, position.entry_regime):
        return None
    initial_risk = position.initial_risk_at_stop
    if initial_risk is None or initial_risk <= 0 or position.quantity <= 0:
        return None

    executable_price = quote.bid if position.side is Side.LONG else quote.ask
    direction = 1.0 if position.side is Side.LONG else -1.0
    gross_profit = direction * position.quantity * (executable_price - position.entry_price)
    r_multiple = gross_profit / initial_risk
    if r_multiple < 1.0:
        return None

    candidate = position.entry_price
    reason = "break_even_after_1r"
    if r_multiple >= 1.5 and feature.atr_pct is not None and feature.atr_pct > 0:
        distance = executable_price * feature.atr_pct * 2.0
        atr_stop = (
            executable_price - distance
            if position.side is Side.LONG
            else executable_price + distance
        )
        candidate = (
            max(position.entry_price, atr_stop)
            if position.side is Side.LONG
            else min(position.entry_price, atr_stop)
        )
        reason = "atr_trail_after_1_5r"

    if position.side is Side.LONG:
        if candidate <= position.stop_price:
            return None
    elif candidate >= position.stop_price:
        return None
    return StopAdjustment(candidate, reason, r_multiple)


def _eligible(version: str, entry_regime: str | None) -> bool:
    if version in {"v2.2", "v3.1", "v3.3", "v3.7", "v3.9"}:
        return True
    if version not in {"v2", "v2.1", "v2.5"}:
        return False
    return entry_regime in {Regime.TREND.value, Regime.VOL_BREAKOUT.value}
