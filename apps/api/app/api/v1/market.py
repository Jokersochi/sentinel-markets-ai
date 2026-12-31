"""Market brief and symbol analysis endpoints."""

from datetime import UTC, datetime, timedelta

import httpx
from fastapi import APIRouter, HTTPException, Request
from sentinel_data.mock import UnknownSymbolError

from app.core.product_analytics import (
    ProductEvent,
    capture_product_event,
    confidence_band,
    risk_band,
)
from app.schemas.market import AnalyzeResponse, BriefResponse, PriceResponse
from app.services.market_analysis import MarketAnalysisService

DEFAULT_TIMEOUT = 10.0
PRICE_FRESHNESS_SECONDS = 60

router = APIRouter(tags=["market"])


@router.get("/brief", response_model=BriefResponse)
async def brief(request: Request) -> BriefResponse:
    """Return a demo market brief."""
    response = MarketAnalysisService().build_brief()
    capture_product_event(
        request,
        ProductEvent.MARKET_BRIEF_VIEWED,
        properties={
            "mode": response.mode,
            "data_status": response.freshness.status,
        },
    )
    return response


@router.get("/analyze/{symbol:path}", response_model=AnalyzeResponse)
async def analyze_symbol(symbol: str, request: Request) -> AnalyzeResponse:
    """Return demo analysis for one symbol."""
    try:
        response = MarketAnalysisService().analyze_symbol(symbol)
    except UnknownSymbolError as exc:
        raise HTTPException(status_code=404, detail=f"Unknown symbol: {exc}") from exc

    capture_product_event(
        request,
        ProductEvent.ASSET_ANALYSIS_COMPLETED,
        properties={
            "asset_symbol": response.symbol,
            "mode": response.mode,
            "stance": response.stance,
            "risk_band": risk_band(response.risk_score),
            "confidence_band": confidence_band(response.confidence),
            "data_status": response.freshness.status,
        },
    )
    return response


@router.get("/price/{symbol}", response_model=PriceResponse)
async def get_price(symbol: str, request: Request) -> PriceResponse:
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
        price_response = PriceResponse(
            symbol=normalized_symbol,
            price=float(coin_data["usd"]),
            change_percent_24h=float(raw_change) if raw_change is not None else None,
            source="coingecko",
            observed_at=observed_at,
            stale_after=observed_at + timedelta(seconds=PRICE_FRESHNESS_SECONDS),
        )
        capture_product_event(
            request,
            ProductEvent.PRICE_OBSERVATION_SERVED,
            properties={
                "asset_symbol": price_response.symbol,
                "provider": price_response.source,
                "freshness_seconds": PRICE_FRESHNESS_SECONDS,
            },
        )
        return price_response
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Price service unavailable") from exc
