from __future__ import annotations

from dataclasses import dataclass

from .models import PaperAccount, RiskLimits


@dataclass(frozen=True, slots=True)
class RiskSizing:
    notional: float
    risk_at_stop: float


@dataclass(frozen=True, slots=True)
class RiskEngine:
    def size_position(
        self,
        *,
        account: PaperAccount,
        limits: RiskLimits,
        stop_distance_pct: float,
        requested_risk_fraction: float,
        requested_notional_fraction: float | None = None,
    ) -> RiskSizing:
        if stop_distance_pct <= 0:
            raise ValueError("stop_distance_pct must be positive")
        equity = account.equity()
        risk_fraction = min(requested_risk_fraction, limits.hard_risk)
        risk_budget = equity * risk_fraction
        notional_by_risk = risk_budget / stop_distance_pct
        notional_cap = equity * limits.max_notional
        if requested_notional_fraction is not None:
            notional_cap = min(notional_cap, equity * requested_notional_fraction)
        gross_room = max(0.0, equity * limits.max_gross - account.gross_exposure())
        notional = min(notional_by_risk, notional_cap, gross_room, account.cash)
        risk_at_stop = notional * stop_distance_pct
        return RiskSizing(max(0.0, notional), max(0.0, risk_at_stop))

    def protection_triggered(
        self,
        *,
        current_equity: float,
        start_of_day_equity: float,
        start_of_week_equity: float,
        peak_equity: float,
        limits: RiskLimits,
    ) -> str | None:
        if current_equity <= start_of_day_equity * (1.0 - limits.daily_stop):
            return "daily_stop"
        if current_equity <= start_of_week_equity * (1.0 - limits.weekly_stop):
            return "weekly_stop"
        if peak_equity > 0 and current_equity <= peak_equity * (1.0 - limits.max_drawdown):
            return "max_drawdown"
        return None
