"""Pure paper pre-trade risk evaluation."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from app.services.paper.money import ONE_HUNDRED, ZERO, money


@dataclass(frozen=True)
class RiskLimits:
    initial_capital_usd: Decimal
    daily_stop_usd: Decimal
    max_drawdown_usd: Decimal
    max_position_percent: Decimal
    max_open_positions: int

    @property
    def max_position_usd(self) -> Decimal:
        return money(self.initial_capital_usd * self.max_position_percent / ONE_HUNDRED)


@dataclass(frozen=True)
class RiskState:
    cash_usd: Decimal
    equity_usd: Decimal
    daily_pnl_usd: Decimal
    drawdown_usd: Decimal
    current_position_quantity: Decimal
    open_position_count: int
    reconciliation_ok: bool
    drawdown_kill_switch: bool


@dataclass(frozen=True)
class OrderProjection:
    side: Literal["BUY", "SELL"]
    quantity: Decimal
    gross_usd: Decimal
    total_cash_required_usd: Decimal
    projected_position_usd: Decimal


@dataclass(frozen=True)
class RiskOutcome:
    allowed: bool
    code: str
    reason: str


def evaluate_order(
    *, limits: RiskLimits, state: RiskState, projection: OrderProjection
) -> RiskOutcome:
    """Evaluate all capital-preservation rules in deterministic order."""

    if projection.quantity <= ZERO:
        return RiskOutcome(False, "INVALID_QUANTITY", "Quantity must be positive")

    if projection.side == "SELL":
        if projection.quantity > state.current_position_quantity:
            return RiskOutcome(False, "SHORT_NOT_ALLOWED", "Sell exceeds the open long position")
        return RiskOutcome(True, "REDUCE_ONLY_ALLOWED", "Sell reduces an existing paper position")

    if not state.reconciliation_ok:
        return RiskOutcome(False, "RECONCILIATION_BLOCK", "Reconciliation must pass before BUY")
    if state.drawdown_kill_switch or state.drawdown_usd >= limits.max_drawdown_usd:
        return RiskOutcome(False, "DRAWDOWN_KILL_SWITCH", "Maximum paper drawdown reached")
    if state.daily_pnl_usd <= -limits.daily_stop_usd:
        return RiskOutcome(False, "DAILY_STOP", "Daily paper loss limit reached")
    if projection.projected_position_usd > limits.max_position_usd:
        return RiskOutcome(
            False,
            "POSITION_LIMIT",
            f"Projected position exceeds the ${limits.max_position_usd} limit",
        )
    if (
        state.current_position_quantity == ZERO
        and state.open_position_count >= limits.max_open_positions
    ):
        return RiskOutcome(False, "OPEN_POSITION_LIMIT", "Maximum open positions reached")
    if projection.total_cash_required_usd > state.cash_usd:
        return RiskOutcome(False, "INSUFFICIENT_CASH", "Insufficient virtual cash")
    return RiskOutcome(True, "ALLOWED", "Paper order is within server-side risk limits")
