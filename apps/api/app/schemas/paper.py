"""Read-only paper runtime API schemas."""

from datetime import datetime

from pydantic import BaseModel, Field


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
