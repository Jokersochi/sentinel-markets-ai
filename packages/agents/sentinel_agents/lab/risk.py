from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from .models import PaperAccount, RiskLimits


@dataclass(frozen=True, slots=True)
class RiskSizing:
    notional: float
    risk_at_stop: float


@dataclass(frozen=True, slots=True)
class ProtectionStatus:
    state: str | None
    changed: bool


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
        requested_risk_budget = equity * risk_fraction
        current_stop_risk = self.current_stop_risk(account)
        total_risk_cap = equity * limits.max_total_risk
        remaining_total_risk = max(0.0, total_risk_cap - current_stop_risk)
        risk_budget = min(requested_risk_budget, remaining_total_risk)
        notional_by_risk = risk_budget / stop_distance_pct
        notional_cap = equity * limits.max_notional
        if requested_notional_fraction is not None:
            notional_cap = min(notional_cap, equity * requested_notional_fraction)
        gross_room = max(0.0, equity * limits.max_gross - account.gross_exposure())
        notional = min(notional_by_risk, notional_cap, gross_room, account.cash)
        risk_at_stop = notional * stop_distance_pct
        return RiskSizing(max(0.0, notional), max(0.0, risk_at_stop))

    @staticmethod
    def current_stop_risk(account: PaperAccount) -> float:
        total = 0.0
        for position in account.positions.values():
            if position.initial_risk_at_stop is not None and position.initial_risk_at_stop > 0:
                total += position.initial_risk_at_stop
                continue
            if position.entry_price <= 0 or position.quantity <= 0:
                continue
            total += abs(position.entry_price - position.stop_price) * position.quantity
        return total

    def evaluate_protection(
        self,
        *,
        account: PaperAccount,
        current_equity: float,
        limits: RiskLimits,
        now: datetime,
    ) -> ProtectionStatus:
        previous_state = account.protection_state
        self._refresh_period_anchors(account=account, current_equity=current_equity, now=now)
        triggered = self.protection_triggered(
            current_equity=current_equity,
            start_of_day_equity=account.day_start_equity or current_equity,
            start_of_week_equity=account.week_start_equity or current_equity,
            peak_equity=account.peak_equity,
            limits=limits,
        )
        if triggered is not None and self._priority(triggered) > self._priority(
            account.protection_state
        ):
            account.protection_state = triggered
        return ProtectionStatus(
            state=account.protection_state,
            changed=account.protection_state != previous_state,
        )

    def protection_triggered(
        self,
        *,
        current_equity: float,
        start_of_day_equity: float,
        start_of_week_equity: float,
        peak_equity: float,
        limits: RiskLimits,
    ) -> str | None:
        if peak_equity > 0 and current_equity <= peak_equity * (1.0 - limits.max_drawdown):
            return "max_drawdown"
        if current_equity <= start_of_week_equity * (1.0 - limits.weekly_stop):
            return "weekly_stop"
        if current_equity <= start_of_day_equity * (1.0 - limits.daily_stop):
            return "daily_stop"
        return None

    @staticmethod
    def _refresh_period_anchors(
        *, account: PaperAccount, current_equity: float, now: datetime
    ) -> None:
        utc_now = now.astimezone(UTC)
        day_key = utc_now.date().isoformat()
        iso_year, iso_week, _ = utc_now.isocalendar()
        week_key = f"{iso_year}-W{iso_week:02d}"

        if account.risk_week != week_key:
            account.risk_week = week_key
            account.week_start_equity = current_equity
            if account.protection_state == "weekly_stop":
                account.protection_state = None

        if account.risk_day != day_key:
            account.risk_day = day_key
            account.day_start_equity = current_equity
            if account.protection_state == "daily_stop":
                account.protection_state = None

    @staticmethod
    def _priority(state: str | None) -> int:
        return {
            None: 0,
            "daily_stop": 1,
            "weekly_stop": 2,
            "max_drawdown": 3,
        }.get(state, 0)
