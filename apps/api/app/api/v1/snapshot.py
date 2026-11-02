"""Authenticated read-only access to validated PAPER market snapshots."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from sentinel_data.market_snapshot import MarketSnapshot
from sentinel_data.snapshot_provider import SnapshotEquityProvider

from app.api.v1.auth import get_current_subject
from app.schemas.snapshot import ValidatedMarketSnapshotResponse, from_market_snapshot
from app.services.market_analysis import asset_type_for_symbol
from sentinel_data.mock import UnknownSymbolError

router = APIRouter(tags=["market-snapshot"])


@router.get("/snapshot/{symbol}", response_model=ValidatedMarketSnapshotResponse)
async def get_validated_snapshot(
    symbol: str,
    request: Request,
    _subject: Annotated[str, Depends(get_current_subject)],
) -> ValidatedMarketSnapshotResponse:
    """Expose only current observations from the configured PAPER handoff."""
    normalized = symbol.strip().upper()
    try:
        expected_class = asset_type_for_symbol(normalized)
    except UnknownSymbolError as exc:
        raise HTTPException(status_code=404, detail="Unsupported asset") from exc

    settings = request.app.state.settings
    path = settings.paper_equity_snapshot_path
    if not path:
        raise HTTPException(status_code=503, detail="Validated market snapshot unavailable")
    provider = SnapshotEquityProvider(
        path,
        max_age_seconds=settings.paper_equity_snapshot_max_age_seconds,
        max_source_spread_pct=settings.paper_equity_snapshot_max_spread_bps / 10_000,
        require_market_open=False,
    )
    try:
        snapshot: MarketSnapshot = await provider.get_snapshot(normalized)
        if expected_class != snapshot.asset_class:
            # Alpaca IEX does not supply stock-versus-ETF taxonomy; allow unknown
            # only for slash-free equity tickers from that trusted source.
            if not (
                expected_class in ("stock", "etf")
                and snapshot.asset_class == "unknown"
                and snapshot.source.startswith("alpaca_iex")
                and "/" not in normalized
            ):
                raise ValueError("snapshot asset class mismatch")
        if expected_class != "crypto" and snapshot.session_state != "open":
            raise ValueError("equity market is closed")
        return from_market_snapshot(snapshot)
    except (OSError, RuntimeError, ValueError) as exc:
        raise HTTPException(
            status_code=503, detail="Validated market snapshot unavailable"
        ) from exc
