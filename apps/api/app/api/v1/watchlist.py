"""Authenticated server-side watchlist endpoints."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import get_current_subject
from app.core.product_analytics import ProductEvent, capture_product_event
from app.db.session import get_db
from app.models.watchlist import WatchlistItem
from app.schemas.watchlist import WatchlistItemResponse, WatchlistResponse

router = APIRouter(tags=["watchlist"])

OwnerSubject = Annotated[str, Depends(get_current_subject)]
DatabaseSession = Annotated[AsyncSession, Depends(get_db)]

ASSET_TYPE_BY_SYMBOL: dict[str, str] = {
    "BTC": "crypto",
    "ETH": "crypto",
    "SOL": "crypto",
    "SPY": "etf",
    "QQQ": "etf",
    "NVDA": "equity",
    "AAPL": "equity",
    "XAU/USD": "commodity",
    "WTI": "commodity",
    "EUR/USD": "fx",
}


def normalize_watchlist_symbol(symbol: str) -> tuple[str, str]:
    """Normalize and validate a symbol against the current canonical asset universe."""
    normalized = symbol.strip().upper()
    asset_type = ASSET_TYPE_BY_SYMBOL.get(normalized)
    if asset_type is None:
        raise HTTPException(status_code=404, detail=f"Unsupported symbol: {normalized or symbol}")
    return normalized, asset_type


def to_response(item: WatchlistItem) -> WatchlistItemResponse:
    """Convert a persistence model to a stable API DTO."""
    return WatchlistItemResponse(
        symbol=item.symbol,
        asset_type=item.asset_type,
        added_at=item.added_at,
    )


@router.get("/watchlist", response_model=WatchlistResponse)
async def get_watchlist(
    owner_subject: OwnerSubject,
    db: DatabaseSession,
) -> WatchlistResponse:
    """Return only the authenticated subject's saved assets."""
    result = await db.execute(
        select(WatchlistItem)
        .where(WatchlistItem.owner_subject == owner_subject)
        .order_by(WatchlistItem.added_at, WatchlistItem.id)
    )
    items = result.scalars().all()
    return WatchlistResponse(
        items=[to_response(item) for item in items],
        as_of=datetime.now(UTC),
    )


@router.put("/watchlist/{symbol:path}", response_model=WatchlistItemResponse)
async def add_watchlist_item(
    symbol: str,
    owner_subject: OwnerSubject,
    db: DatabaseSession,
    request: Request,
) -> WatchlistItemResponse:
    """Idempotently save a supported asset for the authenticated subject."""
    normalized, asset_type = normalize_watchlist_symbol(symbol)
    result = await db.execute(
        select(WatchlistItem).where(
            WatchlistItem.owner_subject == owner_subject,
            WatchlistItem.symbol == normalized,
        )
    )
    existing = result.scalar_one_or_none()
    if existing is not None:
        return to_response(existing)

    item = WatchlistItem(
        owner_subject=owner_subject,
        symbol=normalized,
        asset_type=asset_type,
    )
    try:
        async with db.begin_nested():
            db.add(item)
            await db.flush()
    except IntegrityError:
        existing_result = await db.execute(
            select(WatchlistItem).where(
                WatchlistItem.owner_subject == owner_subject,
                WatchlistItem.symbol == normalized,
            )
        )
        raced_item = existing_result.scalar_one_or_none()
        if raced_item is not None:
            return to_response(raced_item)
        raise
    capture_product_event(
        request,
        ProductEvent.WATCHLIST_ITEM_ADDED,
        properties={"asset_symbol": normalized, "asset_type": asset_type},
    )
    return to_response(item)


@router.delete("/watchlist/{symbol:path}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_watchlist_item(
    symbol: str,
    owner_subject: OwnerSubject,
    db: DatabaseSession,
    request: Request,
) -> Response:
    """Idempotently remove an asset owned by the authenticated subject."""
    normalized, asset_type = normalize_watchlist_symbol(symbol)
    existing_id = await db.scalar(
        select(WatchlistItem.id).where(
            WatchlistItem.owner_subject == owner_subject,
            WatchlistItem.symbol == normalized,
        )
    )
    if existing_id is None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    await db.execute(
        delete(WatchlistItem).where(
            WatchlistItem.owner_subject == owner_subject,
            WatchlistItem.symbol == normalized,
        )
    )
    await db.flush()
    capture_product_event(
        request,
        ProductEvent.WATCHLIST_ITEM_REMOVED,
        properties={"asset_symbol": normalized, "asset_type": asset_type},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
