"""HTTP client for the market API used by the Telegram bot."""

from __future__ import annotations

from http import HTTPStatus
from types import TracebackType
from typing import Any, Self, TypeVar
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ValidationError

from bot.config import BotSettings


class QuotePayload(BaseModel):
    """Market quote payload returned by the API."""

    symbol: str
    price: float
    source: str
    change_percent_24h: float


class NewsItemPayload(BaseModel):
    """Market news item payload returned by the API."""

    title: str
    source: str
    url: str | None = None


class MacroSnapshotPayload(BaseModel):
    """Macro snapshot payload returned by the API."""

    dxy: float
    us10y: float
    vix: float
    source: str


class BriefPayload(BaseModel):
    """Daily market brief payload returned by the API."""

    mode: str
    summary: str
    macro: MacroSnapshotPayload
    headlines: list[NewsItemPayload]
    watchlist: list[QuotePayload]
    disclaimer: str


class AnalyzePayload(BaseModel):
    """Single-symbol analysis payload returned by the API."""

    mode: str
    symbol: str
    quote: QuotePayload
    stance: str
    risk_score: int
    confidence: float
    factors: list[str]
    disclaimer: str


class MarketApiError(RuntimeError):
    """Base exception for bot-facing market API failures."""


class MarketApiUnavailableError(MarketApiError):
    """Raised when the market API cannot be reached or returns an unexpected failure."""


class SymbolNotFoundError(MarketApiError):
    """Raised when the market API does not know a requested symbol."""

    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        super().__init__(f"Unknown symbol: {symbol}")


PayloadT = TypeVar("PayloadT", bound=BaseModel)


class MarketApiClient:
    """Small async client for the FastAPI market endpoints."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout_seconds: float = 10.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._client = client
        self._owns_client = client is None

    @classmethod
    def from_settings(cls, settings: BotSettings) -> Self:
        """Build a market API client from bot settings."""

        return cls(
            settings.api_base_url,
            timeout_seconds=settings.request_timeout_seconds,
        )

    async def __aenter__(self) -> Self:
        self._ensure_client()
        return self

    async def __aexit__(
        self,
        _exc_type: type[BaseException] | None,
        _exc: BaseException | None,
        _traceback: TracebackType | None,
    ) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    async def fetch_brief(self) -> BriefPayload:
        """Fetch the daily market brief."""

        response = await self._get("/api/v1/brief")
        if response.status_code != HTTPStatus.OK:
            raise MarketApiUnavailableError(
                f"Market API returned {response.status_code} for /brief."
            )
        return self._parse_payload(response, BriefPayload)

    async def analyze_symbol(self, symbol: str) -> AnalyzePayload:
        """Fetch analysis for one symbol."""

        normalized_symbol = symbol.strip().upper()
        response = await self._get(f"/api/v1/analyze/{quote(normalized_symbol, safe='')}")
        if response.status_code == HTTPStatus.NOT_FOUND:
            raise SymbolNotFoundError(normalized_symbol)
        if response.status_code != HTTPStatus.OK:
            raise MarketApiUnavailableError(
                f"Market API returned {response.status_code} for {normalized_symbol}."
            )
        return self._parse_payload(response, AnalyzePayload)

    async def fetch_price(self, symbol: str) -> dict[str, Any]:
        """Fetch current price for a symbol."""
        normalized_symbol = symbol.strip().upper()
        response = await self._get(f"/api/v1/price/{quote(normalized_symbol, safe='')}")
        if response.status_code == HTTPStatus.NOT_FOUND:
            raise SymbolNotFoundError(normalized_symbol)
        if response.status_code != HTTPStatus.OK:
            raise MarketApiUnavailableError(
                f"Market API returned {response.status_code} for {normalized_symbol}."
            )
        result: dict[str, Any] = response.json()
        return result

    def _ensure_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self._base_url,
                timeout=self._timeout_seconds,
            )
        return self._client

    async def _get(self, path: str) -> httpx.Response:
        try:
            return await self._ensure_client().get(path)
        except httpx.TimeoutException as exc:
            msg = "Market API request timed out."
            raise MarketApiUnavailableError(msg) from exc
        except httpx.HTTPError as exc:
            msg = "Market API is unavailable."
            raise MarketApiUnavailableError(msg) from exc

    @staticmethod
    def _parse_payload(response: httpx.Response, payload_type: type[PayloadT]) -> PayloadT:
        try:
            data: dict[str, Any] = response.json()
        except ValueError as exc:
            msg = "Market API returned invalid JSON."
            raise MarketApiUnavailableError(msg) from exc

        try:
            return payload_type.model_validate(data)
        except ValidationError as exc:
            msg = "Market API returned an unexpected response shape."
            raise MarketApiUnavailableError(msg) from exc

    @staticmethod
    def _parse_response(response: httpx.Response) -> dict[str, Any]:
        """Parse response JSON into a typed dict."""
        import json

        try:
            result: dict[str, Any] = json.loads(response.text)
            return result
        except Exception as exc:
            msg = "Invalid JSON response"
            raise MarketApiUnavailableError(msg) from exc
