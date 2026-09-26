import asyncio
from collections.abc import Coroutine
from typing import Any

import httpx
import pytest
from bot.services.api_client import (
    AnalyzePayload,
    BriefPayload,
    MarketApiClient,
    MarketApiUnauthorizedError,
    MarketApiUnavailableError,
    PaperRiskPayload,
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


def test_fetch_paper_risk_uses_owner_bearer_token() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "profile": "PAPER_AGGRESSIVE_1000",
                "initial_capital_usd": 1000,
                "daily_stop_usd": 100,
                "max_drawdown_usd": 150,
                "max_position_usd": 200,
                "max_open_positions": 3,
                "daily_loss_usd": 12.5,
                "drawdown_usd": 20,
                "daily_stop_active": False,
                "drawdown_kill_switch": False,
                "real_trading_allowed": False,
            },
        )

    async def scenario() -> PaperRiskPayload:
        async with httpx.AsyncClient(
            base_url="http://api.test",
            transport=httpx.MockTransport(handler),
        ) as async_client:
            return await MarketApiClient(
                "http://api.test",
                access_token="owner-token",
                client=async_client,
            ).fetch_paper_risk()

    risk = run(scenario())

    assert requests[0].url.path == "/api/v1/paper/risk"
    assert requests[0].headers["Authorization"] == "Bearer owner-token"
    assert risk.daily_stop_usd == 100
    assert risk.real_trading_allowed is False


def test_owner_command_requires_configured_api_token() -> None:
    async def scenario() -> None:
        await MarketApiClient("http://api.test").fetch_paper_risk()

    with pytest.raises(MarketApiUnauthorizedError, match="OWNER_API_TOKEN"):
        run(scenario())


def test_owner_command_maps_unauthorized_response() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"detail": "Invalid token"})

    async def scenario() -> None:
        async with httpx.AsyncClient(
            base_url="http://api.test",
            transport=httpx.MockTransport(handler),
        ) as async_client:
            await MarketApiClient(
                "http://api.test",
                access_token="expired",
                client=async_client,
            ).fetch_paper_risk()

    with pytest.raises(MarketApiUnauthorizedError):
        run(scenario())


def test_owner_status_clients_accept_fastapi_paper_contracts() -> None:
    payloads: dict[str, Any] = {
        "/api/v1/paper/account": {
            "profile": "PAPER_AGGRESSIVE_1000",
            "initial_capital_usd": 1000,
            "cash_usd": 800,
            "market_value_usd": 190,
            "equity_usd": 990,
        },
        "/api/v1/paper/positions": [
            {
                "symbol": "SBER",
                "quantity": 1,
                "average_cost_usd": 200,
                "market_price_usd": 190,
                "market_value_usd": 190,
                "unrealized_pnl_usd": -10,
                "exposure_percent": 19,
            }
        ],
        "/api/v1/paper/statistics": {
            "net_pnl_usd": -10,
            "realized_pnl_usd": 0,
            "unrealized_pnl_usd": -10,
            "commissions_usd": 0.2,
            "slippage_usd": 0.2,
            "closed_trades": 0,
            "win_rate_percent": 0,
        },
        "/api/v1/paper/reconciliation": {
            "ok": True,
            "expected_cash_usd": 800,
            "actual_cash_usd": 800,
            "ledger_balanced": True,
            "ledger_chain_valid": True,
            "details": "balanced",
            "checked_at": "2026-08-12T10:00:00Z",
        },
        "/api/v1/pilot": {
            "valid_sessions": 2,
            "total_attempts": 3,
            "runs": [
                {
                    "kind": "OBSERVATION_ONLY",
                    "status": "COMPLETED",
                    "counts_toward_validation": False,
                }
            ],
        },
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payloads[request.url.path])

    async def scenario() -> tuple[float, str, float, bool, int]:
        async with httpx.AsyncClient(
            base_url="http://api.test",
            transport=httpx.MockTransport(handler),
        ) as async_client:
            client = MarketApiClient(
                "http://api.test",
                access_token="owner-token",
                client=async_client,
            )
            account = await client.fetch_paper_account()
            positions = await client.fetch_paper_positions()
            statistics = await client.fetch_paper_statistics()
            reconciliation = await client.fetch_reconciliation()
            pilot = await client.fetch_pilot()
            return (
                account.cash_balance_usd,
                positions[0].symbol,
                statistics.win_rate or 0,
                reconciliation.ok is True,
                pilot.total_attempts,
            )

    assert run(scenario()) == (800, "SBER", 0, True, 3)
