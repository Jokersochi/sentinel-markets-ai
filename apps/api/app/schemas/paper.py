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
