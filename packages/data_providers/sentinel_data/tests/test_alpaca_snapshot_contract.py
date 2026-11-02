from datetime import UTC, datetime

import httpx
import pytest
from sentinel_data.alpaca_snapshot import collect_alpaca_snapshot


@pytest.mark.asyncio
async def test_alpaca_collector_preserves_book_trade_and_daily_bar_fields() -> None:
    now = datetime(2026, 10, 3, 13, 30, tzinfo=UTC)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v2/clock":
            return httpx.Response(
                200,
                json={
                    "is_open": True,
                    "timestamp": now.isoformat(),
                    "next_open": None,
                    "next_close": None,
                },
            )
        return httpx.Response(
            200,
            json={
                "snapshots": {
                    "SPY": {
                        "latestQuote": {
                            "bp": 500.0,
                            "ap": 500.1,
                            "bs": 100.0,
                            "as": 120.0,
                            "t": now.isoformat(),
                        },
                        "latestTrade": {"p": 500.05, "t": now.isoformat()},
                        "dailyBar": {
                            "o": 495.0,
                            "h": 502.0,
                            "l": 494.0,
                            "c": 500.05,
                            "v": 1_000_000,
                            "vw": 498.5,
                        },
                        "prevDailyBar": {"c": 490.0},
                    }
                }
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        payload = await collect_alpaca_snapshot(
            api_key="test-key",
            secret_key="test-secret",
            symbols=["SPY"],
            client=client,
            now=now,
        )

    quote = payload["quotes"]["SPY"]
    assert quote["asset_class"] == "unknown"
    assert quote["bid_size"] == pytest.approx(100.0)
    assert quote["ask_size"] == pytest.approx(120.0)
    assert quote["last_trade_price"] == pytest.approx(500.05)
    assert quote["last_trade_timestamp"] == now.isoformat()
    assert quote["day_open"] == pytest.approx(495.0)
    assert quote["day_high"] == pytest.approx(502.0)
    assert quote["day_low"] == pytest.approx(494.0)
    assert quote["day_close"] == pytest.approx(500.05)
    assert quote["day_volume"] == pytest.approx(1_000_000.0)
    assert quote["day_vwap"] == pytest.approx(498.5)
    assert quote["previous_close"] == pytest.approx(490.0)
    assert quote["change_percent_24h"] == pytest.approx((500.05 / 490.0 - 1.0) * 100.0)


@pytest.mark.asyncio
async def test_alpaca_collector_keeps_unknown_daily_change_as_none() -> None:
    now = datetime(2026, 10, 3, 13, 30, tzinfo=UTC)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v2/clock":
            return httpx.Response(200, json={"is_open": True})
        return httpx.Response(
            200,
            json={
                "snapshots": {
                    "SPY": {
                        "latestQuote": {
                            "bp": 500.0,
                            "ap": 500.1,
                            "t": now.isoformat(),
                        }
                    }
                }
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        payload = await collect_alpaca_snapshot(
            api_key="test-key",
            secret_key="test-secret",
            symbols=["SPY"],
            client=client,
            now=now,
        )

    assert payload["quotes"]["SPY"]["change_percent_24h"] is None
