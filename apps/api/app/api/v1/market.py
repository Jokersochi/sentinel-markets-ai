"""Market brief and symbol analysis endpoints."""

import httpx
from fastapi import APIRouter, HTTPException
from sentinel_data.mock import UnknownSymbolError

from app.schemas.market import AnalyzeResponse, BriefResponse
from app.schemas.payments import PriceResponse
from app.services.market_analysis import MarketAnalysisService

DEFAULT_TIMEOUT = 10.0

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
    """Return current price for a symbol."""
    try:
        symbol_map = {
            "BTC": "bitcoin",
            "ETH": "ethereum",
            "SOL": "solana",
        }
        coin_id = symbol_map.get(symbol.upper())
        if not coin_id:
            raise ValueError(f"Unsupported symbol: {symbol}")
        url = "https://api.coingecko.com/api/v3/simple/price"
        params = {"ids": coin_id, "vs_currencies": "usd", "include_24hr_change": "true"}
        async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
        coin_data = data.get(coin_id, {})
        price = coin_data.get("usd", 0.0)
        change = coin_data.get("usd_24h_change", 0.0)
        return PriceResponse(
            symbol=symbol.upper(), price=price, source="coingecko", change_percent_24h=change
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Price service unavailable") from exc
