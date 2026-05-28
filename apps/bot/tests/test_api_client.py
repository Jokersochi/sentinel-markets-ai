import asyncio
from collections.abc import Coroutine
from typing import Any

import httpx
import pytest
from bot.services.api_client import (
    AnalyzePayload,
    BriefPayload,
    MarketApiClient,
    MarketApiUnavailableError,
    SymbolNotFoundError,
)

BRIEF_PAYLOAD = {
    "mode": "demo",
    "summary": "Demo market brief",
    "macro": {"dxy": 104.2, "us10y": 4.38, "vix": 16.4, "source": "mock"},
    "headlines": [{"title": "Macro risk remains important", "source": "mock", "url": None}],
    "watchlist": [
        {"symbol": "BTC", "price": 100000.0, "source": "mock", "change_percent_24h": 1.8}
    ],
    "disclaimer": "Information is not individual investment advice.",
}

ANALYZE_PAYLOAD = {
    "mode": "demo",
    "symbol": "BTC",
    "quote": {"symbol": "BTC", "price": 100000.0, "source": "mock", "change_percent_24h": 1.8},
    "stance": "constructive",
    "risk_score": 74,
    "confidence": 0.62,
    "factors": ["24h change is 1.8%."],
    "disclaimer": "Information is not individual investment advice.",
}


def run[T](coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro)


def test_fetch_brief_success() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=BRIEF_PAYLOAD)

    async def scenario() -> BriefPayload:
        async with httpx.AsyncClient(
            base_url="http://api.test",
            transport=httpx.MockTransport(handler),
        ) as async_client:
            return await MarketApiClient("http://api.test", client=async_client).fetch_brief()

    brief = run(scenario())

    assert requests[0].url.path == "/api/v1/brief"
    assert brief.summary == "Demo market brief"
    assert brief.watchlist[0].symbol == "BTC"


def test_analyze_symbol_success_normalizes_symbol() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=ANALYZE_PAYLOAD)

    async def scenario() -> AnalyzePayload:
        async with httpx.AsyncClient(
            base_url="http://api.test",
            transport=httpx.MockTransport(handler),
        ) as async_client:
            return await MarketApiClient("http://api.test/", client=async_client).analyze_symbol(
                " btc "
            )

    analysis = run(scenario())

    assert requests[0].url.path == "/api/v1/analyze/BTC"
    assert analysis.symbol == "BTC"


def test_analyze_unknown_symbol_raises_not_found() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": {"code": "not_found"}})

    async def scenario() -> None:
        async with httpx.AsyncClient(
            base_url="http://api.test",
            transport=httpx.MockTransport(handler),
        ) as async_client:
            await MarketApiClient("http://api.test", client=async_client).analyze_symbol("unknown")

    with pytest.raises(SymbolNotFoundError) as exc_info:
        run(scenario())

    assert exc_info.value.symbol == "UNKNOWN"


def test_transport_failure_raises_api_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection failed", request=request)

    async def scenario() -> None:
        async with httpx.AsyncClient(
            base_url="http://api.test",
            transport=httpx.MockTransport(handler),
        ) as async_client:
            await MarketApiClient("http://api.test", client=async_client).fetch_brief()

    with pytest.raises(MarketApiUnavailableError):
        run(scenario())


def test_invalid_response_shape_raises_api_unavailable() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"summary": "missing fields"})

    async def scenario() -> None:
        async with httpx.AsyncClient(
            base_url="http://api.test",
            transport=httpx.MockTransport(handler),
        ) as async_client:
            await MarketApiClient("http://api.test", client=async_client).fetch_brief()

    with pytest.raises(MarketApiUnavailableError):
        run(scenario())


def test_timeout_raises_api_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("timed out", request=request)

    async def scenario() -> None:
        async with httpx.AsyncClient(
            base_url="http://api.test",
            transport=httpx.MockTransport(handler),
        ) as async_client:
            await MarketApiClient("http://api.test", client=async_client).fetch_brief()

    with pytest.raises(MarketApiUnavailableError):
        run(scenario())
