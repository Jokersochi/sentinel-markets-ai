"""Market analysis response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Self

from pydantic import Field, model_validator

from app.schemas.base import BaseSchema

__all__ = [
    "QuoteResponse",
    "PriceResponse",
    "DataFreshnessResponse",
    "NewsItemResponse",
    "MacroSnapshotResponse",
    "BriefResponse",
    "AnalyzeResponse",
]


class QuoteResponse(BaseSchema):
    """Market quote API response."""

    symbol: str = Field(description="Ticker symbol, e.g., BTC, ETH")
    price: float = Field(description="Current price in USD")
    source: str = Field(description="Data source identifier")
    change_percent_24h: float = Field(description="24-hour price change percentage")


class PriceResponse(BaseSchema):
    """Timestamped current-price response safe for freshness-aware clients."""

    symbol: str = Field(description="Normalized ticker symbol")
    price: float = Field(description="Observed price in USD")
    change_percent_24h: float | None = Field(
        description="24-hour price change percentage, or null when unavailable"
    )
    source: str = Field(description="Underlying market-data source identifier")
    observed_at: datetime = Field(
        description="UTC time when Sentinel observed the provider response"
    )
    stale_after: datetime = Field(description="UTC time after which the observation is stale")


class DataFreshnessResponse(BaseSchema):
    """Response-level provenance metadata for financial analysis surfaces."""

    status: Literal["fixture", "current", "stale"] = Field(
        description=(
            "Whether underlying data is a fixture, current observation, "
            "or stale observation"
        )
    )
    generated_at: datetime = Field(description="UTC time when Sentinel assembled the response")
    observed_at: datetime | None = Field(
        description="UTC time underlying market data was observed, or null for static fixtures"
    )
    stale_after: datetime | None = Field(
        description="UTC time current data becomes stale, or null when freshness is not applicable"
    )

    @model_validator(mode="after")
    def validate_freshness_semantics(self) -> Self:
        """Prevent fixture data from masquerading as timestamped market observations."""
        if self.status == "fixture":
            if self.observed_at is not None or self.stale_after is not None:
                raise ValueError(
                    "fixture freshness cannot include observation/staleness timestamps"
                )
            return self

        if self.observed_at is None or self.stale_after is None:
            raise ValueError(
                "current/stale freshness requires observation and staleness timestamps"
            )
        if self.stale_after <= self.observed_at:
            raise ValueError("stale_after must be later than observed_at")
        return self


class NewsItemResponse(BaseSchema):
    """Market news item API response."""

    title: str = Field(description="News headline")
    source: str = Field(description="News source name")
    url: str | None = Field(default=None, description="Link to full article")


class MacroSnapshotResponse(BaseSchema):
    """Macro snapshot API response."""

    dxy: float = Field(description="US Dollar Index value")
    us10y: float = Field(description="US 10-year Treasury yield")
    vix: float = Field(description="CBOE Volatility Index")
    source: str = Field(description="Data source identifier")


class BriefResponse(BaseSchema):
    """Daily market brief API response."""

    mode: str = Field(description="Operation mode: demo or live")
    freshness: DataFreshnessResponse = Field(description="Response data provenance/freshness")
    summary: str = Field(description="Brief market summary")
    macro: MacroSnapshotResponse = Field(description="Macro indicators snapshot")
    headlines: list[NewsItemResponse] = Field(description="Top market headlines")
    watchlist: list[QuoteResponse] = Field(description="Tracked symbols")
    disclaimer: str = Field(description="Risk disclaimer")


class AnalyzeResponse(BaseSchema):
    """Single-symbol analysis API response."""

    mode: str = Field(description="Operation mode: demo or live")
    freshness: DataFreshnessResponse = Field(description="Response data provenance/freshness")
    symbol: str = Field(description="Analyzed ticker symbol")
    quote: QuoteResponse = Field(description="Current quote data")
    stance: str = Field(description="Analyst stance: constructive, neutral, or cautious")
    risk_score: int = Field(description="Risk score from 0-100")
    confidence: float = Field(description="Confidence level 0.0-1.0")
    factors: list[str] = Field(description="Key factors influencing the analysis")
    disclaimer: str = Field(description="Risk disclaimer")
