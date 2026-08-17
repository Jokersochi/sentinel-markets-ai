"""Watchlist API response schemas."""

from datetime import datetime

from app.schemas.base import BaseSchema


class WatchlistItemResponse(BaseSchema):
    """One server-owned watchlist entry."""

    symbol: str
    asset_type: str
    added_at: datetime


class WatchlistResponse(BaseSchema):
    """Authenticated user's watchlist snapshot."""

    items: list[WatchlistItemResponse]
    as_of: datetime
