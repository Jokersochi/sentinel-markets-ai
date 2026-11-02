from datetime import UTC, datetime

import httpx
import pytest
from sentinel_data.coingecko import CoinGeckoProvider
from sentinel_data.kraken_topbook import KrakenExecutableCryptoProvider
from sentinel_data.providers import MarketQuote

NOW = datetime(2026, 9, 21, 0, 0, tzinfo=UTC)


class _FakeContext(CoinGeckoProvider):
    async def get_quote(self, symbol: str) -> MarketQuote:
        return MarketQuote(
            symbol=symbol,
            price=100.0,
            source="context",
            change_percent_24h=2.5,
        )


class _FakeKrakenProvider(KrakenExecutableCryptoProvider):
    async def _request(
        self,
        client: httpx.AsyncClient,
        path: str,
        params: dict[str, str],
    ) -> httpx.Response:
        del client, params
        if path.endswith("PreTrade"):
            return httpx.Response(
                200,
                json={
                    "error": [],
                    "result": {
                        "bids": [
                            {
                                "price": "99990.0",
                                "qty": "0.75",
                                "publication_ts": "2026-09-21T00:00:00Z",
                            }
                        ],
                        "asks": [
                            {
                                "price": "100010.0",
                                "qty": "0.80",
                                "publication_ts": "2026-09-21T00:00:01Z",
                            }
                        ],
                    },
                },
            )
        return httpx.Response(
            200,
            json={
                "error": [],
                "result": {
                    "last_ts": "2026-09-21T00:00:02Z",
                    "count": 1,
                    "trades": [],
                },
            },
        )


@pytest.mark.asyncio
async def test_kraken_provider_returns_executable_top_book() -> None:
    provider = _FakeKrakenProvider()
    provider._context = _FakeContext()

    quote = await provider.get_quote("BTC")

    assert quote.source == "kraken_public_topbook"
    assert quote.bid == 99990.0
    assert quote.ask == 100010.0
    assert quote.bid_size == 0.75
    assert quote.ask_size == 0.80
    assert quote.timestamp == NOW
    assert quote.last_trade_timestamp == datetime(2026, 9, 21, 0, 0, 2, tzinfo=UTC)
    assert quote.change_percent_24h == 2.5


@pytest.mark.asyncio
async def test_kraken_provider_rejects_unsupported_symbol() -> None:
    provider = _FakeKrakenProvider()
    with pytest.raises(ValueError, match="Unsupported crypto symbol"):
        await provider.get_quote("SHIB")
