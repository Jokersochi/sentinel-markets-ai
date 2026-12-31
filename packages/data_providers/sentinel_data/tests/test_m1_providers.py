"""Regression tests for M1 data provider hardening."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sentinel_data.coingecko import CoinGeckoProvider
from sentinel_data.finnhub import FinnhubProvider
from sentinel_data.stock_provider import TwelveDataProvider


class _FakeWsV14:
    """Mock matching websockets>=14 ClientConnection (has .state, NO .open)."""

    def __init__(self, state_name: str = "OPEN") -> None:
        self.state = SimpleNamespace(name=state_name)
        self.send = AsyncMock()
        self.close = AsyncMock()


@pytest.mark.asyncio
async def test_finnhub_ws_v14_state_and_json_escaping() -> None:
    provider = FinnhubProvider("secret-token-123")
    ws = _FakeWsV14("OPEN")
    assert not hasattr(ws, "open")

    with patch("sentinel_data.finnhub.websockets.connect", AsyncMock(return_value=ws)):
        symbol = 'AAPL","injected":true,"x":"'
        await provider.subscribe(symbol)
        assert ws.send.await_args is not None
        payload = json.loads(ws.send.await_args.args[0])
        assert payload == {"type": "subscribe", "symbol": symbol}

        await provider.unsubscribe(symbol)
        assert ws.send.await_args is not None
        unsub_payload = json.loads(ws.send.await_args.args[0])
        assert unsub_payload == {"type": "unsubscribe", "symbol": symbol}

        await provider.close()
        ws.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_finnhub_connect_error_redacts_api_key() -> None:
    api_key = "super-secret-finnhub-key"
    provider = FinnhubProvider(api_key)
    with (
        patch("sentinel_data.finnhub.logger.error") as log_error,
        patch(
            "sentinel_data.finnhub.websockets.connect",
            AsyncMock(side_effect=RuntimeError(f"failed wss://ws.finnhub.io?token={api_key}")),
        ),
        pytest.raises(RuntimeError),
    ):
        await provider._ensure_websocket()

    log_error.assert_called_once()
    logged_msg = log_error.call_args.args[0]
    assert api_key not in logged_msg
    assert "***" in logged_msg


@pytest.mark.asyncio
async def test_coingecko_guards_null_fields_and_parses_timestamp() -> None:
    provider = CoinGeckoProvider()
    ok_resp = MagicMock()
    ok_resp.json.return_value = {
        "bitcoin": {
            "usd": 95000.0,
            "usd_24h_change": None,
            "last_updated_at": 1_750_000_000,
        }
    }
    with patch.object(provider, "_request", AsyncMock(return_value=ok_resp)):
        quote = await provider.get_quote("BTC")
    assert quote.price == 95000.0
    assert quote.change_percent_24h == 0.0
    assert quote.timestamp is not None

    bad_resp = MagicMock()
    bad_resp.json.return_value = {"bitcoin": {"usd": None}}
    with (
        patch.object(provider, "_request", AsyncMock(return_value=bad_resp)),
        pytest.raises(ValueError, match="Missing USD price"),
    ):
        await provider.get_quote("BTC")


@pytest.mark.asyncio
async def test_twelvedata_guards_null_percent_change_and_parses_timestamp() -> None:
    provider = TwelveDataProvider("td-key")
    resp = MagicMock()
    resp.raise_for_status = MagicMock()
    resp.json.return_value = {
        "close": "185.25",
        "percent_change": None,
        "timestamp": 1_750_000_000,
    }
    fake_client = MagicMock()
    fake_client.get = AsyncMock(return_value=resp)
    fake_client.__aenter__ = AsyncMock(return_value=fake_client)
    fake_client.__aexit__ = AsyncMock(return_value=False)

    with patch("sentinel_data.stock_provider.httpx.AsyncClient", return_value=fake_client):
        quote = await provider.get_quote("AAPL")

    assert quote.price == 185.25
    assert quote.change_percent_24h == 0.0
    assert quote.timestamp is not None
