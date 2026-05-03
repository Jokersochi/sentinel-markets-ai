"""Market analysis response schemas."""

from pydantic import BaseModel


class QuoteResponse(BaseModel):
    """Market quote API response."""

    symbol: str
    price: float
    source: str
    change_percent_24h: float


class NewsItemResponse(BaseModel):
    """Market news item API response."""

    title: str
    source: str
    url: str | None = None


class MacroSnapshotResponse(BaseModel):
    """Macro snapshot API response."""

    dxy: float
    us10y: float
    vix: float
    source: str


class BriefResponse(BaseModel):
    """Daily market brief API response."""

    mode: str
    summary: str
    macro: MacroSnapshotResponse
    headlines: list[NewsItemResponse]
    watchlist: list[QuoteResponse]
    disclaimer: str


class AnalyzeResponse(BaseModel):
    """Single-symbol analysis API response."""

    mode: str
    symbol: str
    quote: QuoteResponse
    stance: str
    risk_score: int
    confidence: float
    factors: list[str]
    disclaimer: str
