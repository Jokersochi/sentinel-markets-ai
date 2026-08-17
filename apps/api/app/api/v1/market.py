"""Market brief and symbol analysis endpoints."""

from datetime import UTC, datetime, timedelta

import httpx
from fastapi import APIRouter, HTTPException
from sentinel_data.mock import UnknownSymbolError

from app.schemas.market import AnalyzeResponse, BriefResponse, PriceResponse
from app.services.market_analysis import MarketAnalysisService

DEFAULT_TIMEOUT = 10.0
PRICE_FRESHNESS_SECONDS = 60

router = APIRouter(tags=["market"])


@router.get("/brief", response_model=BriefResponse)
async def brief() -> BriefResponse:
    """Return a demo market brief."""
    return MarketAnalysisService().build_brief()


@router.get("/analyze/{symbol}", response_model=AnalyzeResponse)
async def analyze_symbol(symbol: str) -> AnalyzeResponse:
    """Return demo analysis for one symbol."""
    try:
        return MarketAnalysisService().analyze_symbol(symbol)
    except UnknownSymbolError as exc:
        raise HTTPException(status_code=404, detail=f"Unknown symbol: {exc}") from exc


@router.get("/price/{symbol}", response_model=PriceResponse)
async def get_price(symbol: str) -> PriceResponse:
    """Return a timestamped current price observation for a supported symbol."""
    try:
        symbol_map = {
            "BTC": "bitcoin",
            "ETH": "ethereum",
            "SOL": "solana",
        }
        normalized_symbol = symbol.upper()
        coin_id = symbol_map.get(normalized_symbol)
        if not coin_id:
            raise ValueError(f"Unsupported symbol: {symbol}")

        url = "https://api.coingecko.com/api/v3/simple/price"
        params = {"ids": coin_id, "vs_currencies": "usd", "include_24hr_change": "true"}
        async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()

        coin_data = data.get(coin_id, {})
        if "usd" not in coin_data:
            raise RuntimeError("Provider response missing USD price")

        raw_change = coin_data.get("usd_24h_change")
        observed_at = datetime.now(UTC)
        return PriceResponse(
            symbol=normalized_symbol,
            price=float(coin_data["usd"]),
            change_percent_24h=float(raw_change) if raw_change is not None else None,
            source="coingecko",
            observed_at=observed_at,
            stale_after=observed_at + timedelta(seconds=PRICE_FRESHNESS_SECONDS),
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Price service unavailable") from exc
