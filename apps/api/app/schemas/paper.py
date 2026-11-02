"""Public API schemas for owner-only paper trading."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.base import BaseSchema

__all__ = [
    "PaperRunStatus",
    "PaperStrategyStatus",
    "PaperExecutionCostDiagnostic",
    "PaperStatusResponse",
    "PaperLedgerEventResponse",
    "PaperLedgerResponse",
    "LedgerEntryResponse",
    "PaperAccountResponse",
    "PaperOrderCreate",
    "PaperOrderResponse",
    "PaperPositionResponse",
    "PaperStatisticsResponse",
    "PilotRunCreate",
    "PilotRunDetailResponse",
    "PilotRunResponse",
    "PilotStatusResponse",
    "ReconciliationResponse",
    "RiskResponse",
]


class PaperOrderCreate(BaseSchema):
    """A virtual order intent; execution mode can never select a broker."""

    symbol: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9._-]+$")
    side: Literal["BUY", "SELL"]
    quantity: Decimal = Field(gt=0, max_digits=24, decimal_places=10)
    execution_mode: Literal["PAPER"]
    idempotency_key: str = Field(min_length=8, max_length=128)

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        return value.upper()


class PaperAccountResponse(BaseSchema):
    """Paper account valuation."""

    profile: str
    execution_mode: Literal["PAPER"] = "PAPER"
    initial_capital_usd: float
    cash_usd: float
    market_value_usd: float
    equity_usd: float
    high_water_mark_usd: float
    real_trading_allowed: Literal[False] = False


class RiskResponse(BaseSchema):
    """Current server-enforced risk status."""

    profile: str
    initial_capital_usd: float
    daily_stop_usd: float
    max_drawdown_usd: float
    max_position_usd: float
    max_open_positions: int
    daily_loss_usd: float
    drawdown_usd: float
    daily_stop_active: bool
    drawdown_kill_switch: bool
    real_trading_allowed: Literal[False] = False


class PaperOrderResponse(BaseSchema):
    """Stored virtual order and optional execution result."""

    id: int
    execution_mode: Literal["PAPER"] = "PAPER"
    idempotency_key: str
    symbol: str
    side: Literal["BUY", "SELL"]
    quantity: float
    status: Literal["PENDING", "FILLED", "REJECTED", "CANCELLED"]
    rejection_code: str | None = None
    rejection_reason: str | None = None
    market_price_usd: float | None = None
    execution_price_usd: float | None = None
    commission_usd: float | None = None
    slippage_usd: float | None = None
    realized_pnl_usd: float | None = None
    requested_at: datetime
    completed_at: datetime | None = None


class PaperPositionResponse(BaseSchema):
    """Aggregated open FIFO inventory."""

    symbol: str
    quantity: float
    average_cost_usd: float
    market_price_usd: float
    market_value_usd: float
    unrealized_pnl_usd: float
    exposure_percent: float


class PaperStatisticsResponse(BaseSchema):
    """Statistics derived only from persisted fills and market marks."""

    initial_capital_usd: float
    cash_usd: float
    market_value_usd: float
    equity_usd: float
    realized_pnl_usd: float
    unrealized_pnl_usd: float
    net_pnl_usd: float
    commissions_usd: float
    slippage_usd: float
    daily_pnl_usd: float
    daily_stop_usd: float
    drawdown_usd: float
    max_drawdown_usd: float
    high_water_mark_usd: float
    closed_trades: int
    wins: int
    losses: int
    win_rate_percent: float
    profit_factor: float | None
    expectancy_usd: float | None
    reconciliation_ok: bool


class LedgerEntryResponse(BaseSchema):
    """One immutable line in a balanced paper transaction."""

    sequence: int
    transaction_id: str
    account_code: str
    debit_usd: float
    credit_usd: float
    previous_hash: str
    entry_hash: str
    description: str
    created_at: datetime


class ReconciliationResponse(BaseSchema):
    """Latest persisted reconciliation result."""

    ok: bool
    expected_cash_usd: float
    actual_cash_usd: float
    ledger_balanced: bool
    ledger_chain_valid: bool
    details: str
    checked_at: datetime


class PilotRunCreate(BaseSchema):
    """Worker pilot request; the server independently derives validation counting."""

    execution_mode: Literal["PAPER"]
    session_kind: Literal["VALID_SCHEDULED", "MANUAL_TEST", "OBSERVATION_ONLY"]
    scheduled_for: datetime | None = None
    counts_toward_validation: bool = False


class PilotRunResponse(BaseSchema):
    """Audited pilot attempt."""

    run_id: str
    status: Literal["STARTED", "COMPLETED", "FAILED"]


class PilotRunDetailResponse(BaseSchema):
    """Owner-visible pilot run audit record."""

    run_id: str
    session_key: str
    kind: Literal["VALID_SCHEDULED", "MANUAL_TEST", "OBSERVATION_ONLY"]
    status: Literal["STARTED", "COMPLETED", "FAILED"]
    counts_toward_validation: bool
    scheduled_for: datetime | None
    started_at: datetime
    completed_at: datetime | None
    error: str | None
    decision_action: Literal["HOLD", "BUY", "SELL"] | None = None
    decision_quality: Literal["A", "B", "C", "UNAVAILABLE"] | None = None
    decision_reason: str | None = None
    decision_analysis: dict[str, object] | None = None
    postmortem_summary: str | None = None


class PilotStatusResponse(BaseSchema):
    """Owner pilot progress, excluding tests and observations from validation."""

    valid_sessions: int
    total_attempts: int
    real_trading_allowed: Literal[False] = False
    runs: list[PilotRunDetailResponse]


class PaperRunStatus(BaseModel):
    started_at: datetime
    finished_at: datetime
    status: str
    universe_size: int
    tradable_quotes: int
    errors: dict[str, str] = Field(default_factory=dict)


class PaperStrategyStatus(BaseModel):
    version: str
    updated_at: datetime
    cash: float
    equity: float
    realized_pnl: float
    fees: float
    open_positions: int
    return_pct: float
    drawdown_pct: float
    net_liquidation_equity: float | None = None
    estimated_exit_fees: float = 0.0
    net_liquidation_return_pct: float | None = None


class PaperExecutionCostDiagnostic(BaseModel):
    """Observed execution costs only; unavailable historical components stay unknown."""

    symbol: str
    recorded_commissions: float = 0.0
    realized_pnl: float = 0.0
    closed_trades: int = 0
    spread_cost: float | None = None
    spread_samples: int = 0
    top_book_utilization_pct: float | None = None
    top_book_samples: int = 0
    liquidity_rejections: int = 0


class PaperStatusResponse(BaseModel):
    mode: str = "paper"
    real_orders_enabled: bool = False
    latest_run: PaperRunStatus | None = None
    strategies: list[PaperStrategyStatus] = Field(default_factory=list)
    execution_costs: list[PaperExecutionCostDiagnostic] = Field(default_factory=list)


class PaperLedgerEventResponse(BaseModel):
    """One immutable event from the append-only paper ledger."""

    sequence: int
    timestamp: str
    version: str
    event_type: str
    payload_json: str
    previous_hash: str
    record_hash: str


class PaperLedgerResponse(BaseModel):
    """Read-only page of canonical paper-ledger evidence."""

    mode: str = "paper"
    real_orders_enabled: bool = False
    events: list[PaperLedgerEventResponse] = Field(default_factory=list)
    has_more: bool = False
    next_before_sequence: int | None = None
