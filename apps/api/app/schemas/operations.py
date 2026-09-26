"""Owner-only operational status schemas."""

from datetime import datetime
from typing import Literal

from app.schemas.base import BaseSchema

__all__ = ["PaperLimitStatus", "SystemStatusResponse", "WorkerStatus"]


class WorkerStatus(BaseSchema):
    """Last paper worker heartbeat visible to the owner."""

    state: Literal["ready", "degraded", "offline"]
    checked_at: datetime | None = None
    last_outcome: str | None = None
    last_successful_run: str | None = None


class PaperLimitStatus(BaseSchema):
    """Immutable public summary of the configured paper-only limits."""

    profile: str
    initial_capital_usd: float
    daily_stop_usd: float
    max_drawdown_usd: float
    max_position_percent: float
    max_open_positions: int


class SystemStatusResponse(BaseSchema):
    """Operational status without secrets or provider payloads."""

    service: str
    version: str
    environment: str
    trading_mode: Literal["paper"]
    real_trading_allowed: Literal[False] = False
    worker: WorkerStatus
    limits: PaperLimitStatus
