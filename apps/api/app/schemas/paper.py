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


class PaperStatusResponse(BaseModel):
    mode: str = "paper"
    real_orders_enabled: bool = False
    latest_run: PaperRunStatus | None = None
    strategies: list[PaperStrategyStatus] = Field(default_factory=list)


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
