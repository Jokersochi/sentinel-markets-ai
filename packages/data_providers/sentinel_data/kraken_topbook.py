"""Executable public crypto top-of-book provider for PAPER trading.

This provider never places orders. It reads public Kraken spot market data to obtain
real bid/ask prices, top-of-book sizes and a recent trade timestamp, while CoinGecko
supplies the 24h change used by existing strategy features.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import httpx

from sentinel_data.coingecko import CoinGeckoProvider
from sentinel_data.providers import MarketQuote

_SYMBOL_MAP = {
    "BTC": "BTC/USD",
    "ETH": "ETH/USD",
    "SOL": "SOL/USD",
    "LINK": "LINK/USD",
    "AVAX": "AVAX/USD",
    "XRP": "XRP/USD",
    "ADA": "ADA/USD",
    "DOGE": "DOGE/USD",
    "LTC": "LTC/USD",
    "BCH": "BCH/USD",
    "DOT": "DOT/USD",
}


class KrakenExecutableCryptoProvider:
    """Read-only executable crypto quotes suitable for PAPER quality gates."""

    def __init__(
        self,
        coingecko_api_key: str | None = None,
        *,
        base_url: str = "https://api.kraken.com/0",
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._context = CoinGeckoProvider(coingecko_api_key)

    async def get_quote(self, symbol: str) -> MarketQuote:
        pair = self._pair(symbol)
        async with httpx.AsyncClient(timeout=15.0) as client:
            book_response, trades_response = await asyncio.gather(
                self._request(client, "/public/PreTrade", {"symbol": pair}),
                self._request(client, "/public/PostTrade", {"symbol": pair, "count": "1"}),
            )

        book_payload = book_response.json()
        trades_payload = trades_response.json()
        self._raise_kraken_error(book_payload)
        self._raise_kraken_error(trades_payload)

        book = book_payload.get("result")
        if not isinstance(book, dict):
            raise ValueError(f"Kraken PreTrade result missing for {pair}")
        bids = book.get("bids")
        asks = book.get("asks")
        if not isinstance(bids, list) or not bids or not isinstance(asks, list) or not asks:
            raise ValueError(f"Kraken top book missing for {pair}")

        best_bid = bids[0]
        best_ask = asks[0]
        if not isinstance(best_bid, dict) or not isinstance(best_ask, dict):
            raise ValueError(f"Kraken top book malformed for {pair}")

        bid = float(best_bid["price"])
        ask = float(best_ask["price"])
        bid_size = float(best_bid["qty"])
        ask_size = float(best_ask["qty"])
        if bid <= 0 or ask <= 0 or ask < bid or bid_size <= 0 or ask_size <= 0:
            raise ValueError(f"Kraken top book invalid for {pair}")

        quote_timestamp = min(
            self._parse_timestamp(best_bid.get("publication_ts")),
            self._parse_timestamp(best_ask.get("publication_ts")),
        )

        trade_result = trades_payload.get("result")
        if not isinstance(trade_result, dict):
            raise ValueError(f"Kraken PostTrade result missing for {pair}")
        last_trade_timestamp = self._parse_timestamp(trade_result.get("last_ts"))

        change_percent_24h = 0.0
        try:
            context = await self._context.get_quote(symbol)
            change_percent_24h = float(context.change_percent_24h)
        except Exception:
            # Price discovery and executable liquidity come from Kraken. A context
            # outage must not erase an otherwise executable public quote.
            pass

        return MarketQuote(
            symbol=symbol.upper(),
            price=(bid + ask) / 2.0,
            source="kraken_public_topbook",
            change_percent_24h=change_percent_24h,
            bid=bid,
            ask=ask,
            bid_size=bid_size,
            ask_size=ask_size,
            timestamp=quote_timestamp,
            last_trade_timestamp=last_trade_timestamp,
        )

    async def _request(
        self,
        client: httpx.AsyncClient,
        path: str,
        params: dict[str, str],
    ) -> httpx.Response:
        url = f"{self._base_url}{path}"
        for attempt in range(3):
            response = await client.get(url, params=params, headers={"Accept": "application/json"})
            if response.status_code != 429 and response.status_code < 500:
                response.raise_for_status()
                return response
            if attempt == 2:
                response.raise_for_status()
            await asyncio.sleep(2**attempt)
        raise RuntimeError("Kraken request retry loop exhausted")

    @staticmethod
    def _raise_kraken_error(payload: object) -> None:
        if not isinstance(payload, dict):
            raise ValueError("Kraken response is not an object")
        errors = payload.get("error")
        if isinstance(errors, list) and errors:
            raise RuntimeError(f"Kraken API error: {', '.join(str(item) for item in errors)}")

    @staticmethod
    def _parse_timestamp(value: object) -> datetime:
        if not isinstance(value, str) or not value:
            raise ValueError("Kraken timestamp missing")
        normalized = value.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)

    @staticmethod
    def _pair(symbol: str) -> str:
        pair = _SYMBOL_MAP.get(symbol.upper())
        if pair is None:
            raise ValueError(f"Unsupported crypto symbol: {symbol}")
        return pair
