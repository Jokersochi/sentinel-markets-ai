"""Read-only validated market snapshot API contract."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Literal

from sentinel_data.market_snapshot import (
    AssetClass,
    MarketSnapshot,
    SessionState,
    SnapshotQuality,
)

from app.schemas.base import BaseSchema

__all__ = ["ValidatedMarketSnapshotResponse"]


class ValidatedMarketSnapshotResponse(BaseSchema):
    """An explicitly paper-only, freshness-gated market observation."""

    mode: Literal["paper_snapshot"] = "paper_snapshot"
    data_status: Literal["current"] = "current"
    symbol: str
    asset_class: AssetClass
    source: str
    observed_at: datetime
    stale_after: datetime
    session_state: SessionState
    bid: float
    ask: float
    midpoint: float
    spread_bps: float
    bid_size: float | None = None
    ask_size: float | None = None
    last_trade_at: datetime | None = None
    last_trade_price: float | None = None
    change_percent_24h: float | None = None
    day_open: float | None = None
    day_high: float | None = None
    day_low: float | None = None
    day_close: float | None = None
    day_volume: float | None = None
    day_vwap: float | None = None
    previous_close: float | None = None
    quality: SnapshotQuality
    quality_issues: tuple[str, ...]


def from_market_snapshot(snapshot: MarketSnapshot) -> ValidatedMarketSnapshotResponse:
    """Project the immutable DTO without inventing missing numeric observations."""
    return ValidatedMarketSnapshotResponse(
        **asdict(snapshot),
        midpoint=snapshot.midpoint,
        spread_bps=snapshot.spread_bps,
    )
