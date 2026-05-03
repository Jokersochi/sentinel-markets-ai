"""Market brief and symbol analysis endpoints."""

from fastapi import APIRouter, HTTPException
from sentinel_data.mock import UnknownSymbolError

from app.schemas.market import AnalyzeResponse, BriefResponse
from app.services.market_analysis import MarketAnalysisService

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
