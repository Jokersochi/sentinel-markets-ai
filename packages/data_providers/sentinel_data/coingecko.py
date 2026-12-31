"""CoinGecko provider for cryptocurrency market data."""

from __future__ import annotations

import asyncio
import math
from datetime import UTC, datetime

import httpx

from sentinel_data.providers import MarketQuote

_SYMBOL_MAP = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "SOL": "solana",
    "LINK": "chainlink",
    "AVAX": "avalanche-2",
    "XRP": "ripple",
    "ADA": "cardano",
    "DOGE": "dogecoin",
    "LTC": "litecoin",
    "BCH": "bitcoin-cash",
    "DOT": "polkadot",
}


class CoinGeckoProvider:
    """Real-time and historical cryptocurrency prices via CoinGecko API."""

    def __init__(self, api_key: str | None = None):
        self._api_key = api_key
        self._base_url = "https://api.coingecko.com/api/v3"

    async def get_quote(self, symbol: str) -> MarketQuote:
        """Fetch quote by symbol (e.g. BTC, ETH)."""
        coin_id = self._coin_id(symbol)
        url = f"{self._base_url}/simple/price"
        params = {
            "ids": coin_id,
            "vs_currencies": "usd",
            "include_24hr_change": "true",
            "include_last_updated_at": "true",
        }
        if self._api_key:
            params["x_cg_demo_api_key"] = self._api_key

        response = await self._request(url, params)
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError(f"Unexpected CoinGecko response for symbol: {symbol}")
        coin_data = data.get(coin_id)
        if not isinstance(coin_data, dict):
            raise ValueError(f"Missing quote data for symbol: {symbol}")
        raw_price = coin_data.get("usd")
        if raw_price is None or isinstance(raw_price, bool):
            raise ValueError(f"Missing USD price for symbol: {symbol}")
        try:
            price = float(raw_price)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid USD price for symbol: {symbol}") from exc
        if not math.isfinite(price) or price <= 0:
            raise ValueError(f"Non-positive or non-finite USD price for symbol: {symbol}")

        raw_change = coin_data.get("usd_24h_change")
        if raw_change is None or isinstance(raw_change, bool):
            change = 0.0
        else:
            try:
                parsed_change = float(raw_change)
                change = parsed_change if math.isfinite(parsed_change) else 0.0
            except (TypeError, ValueError):
                change = 0.0

        raw_updated = coin_data.get("last_updated_at")
        quote_ts: datetime | None = None
        if (
            isinstance(raw_updated, (int, float))
            and not isinstance(raw_updated, bool)
            and raw_updated > 0
        ):
            try:
                quote_ts = datetime.fromtimestamp(float(raw_updated), tz=UTC)
            except (OverflowError, OSError, ValueError):
                quote_ts = None

        return MarketQuote(
            symbol=symbol.upper(),
            price=price,
            source="coingecko",
            change_percent_24h=change,
            timestamp=quote_ts,
        )

    async def get_hourly_history(
        self, symbol: str, *, hours: int = 72
    ) -> list[tuple[datetime, float]]:
        """Fetch a bounded hourly price history for paper-runtime warm starts."""
        if hours <= 0:
            return []
        coin_id = self._coin_id(symbol)
        days = max(2, math.ceil(hours / 24))
        url = f"{self._base_url}/coins/{coin_id}/market_chart"
        params = {"vs_currency": "usd", "days": str(days)}
        if self._api_key:
            params["interval"] = "hourly"
            params["x_cg_demo_api_key"] = self._api_key

        response = await self._request(url, params)
        data = response.json()
        if not isinstance(data, dict):
            return []
        raw_prices = data.get("prices")
        if not isinstance(raw_prices, list):
            return []

        points: list[tuple[datetime, float]] = []
        for item in raw_prices:
            if not isinstance(item, list) or len(item) < 2:
                continue
            timestamp_ms, raw_price = item[0], item[1]
            if not isinstance(timestamp_ms, (int, float)) or not isinstance(
                raw_price, (int, float)
            ):
                continue
            price = float(raw_price)
            if price <= 0:
                continue
            captured_at = datetime.fromtimestamp(float(timestamp_ms) / 1000.0, tz=UTC)
            points.append((captured_at, price))
        return points[-hours:]

    async def _request(self, url: str, params: dict[str, str]) -> httpx.Response:
        async with httpx.AsyncClient(timeout=20.0) as client:
            for attempt in range(3):
                response = await client.get(url, params=params)
                if response.status_code != 429:
                    response.raise_for_status()
                    return response
                if attempt == 2:
                    response.raise_for_status()
                await asyncio.sleep(2**attempt)
        raise RuntimeError("CoinGecko request retry loop exhausted")

    @staticmethod
    def _coin_id(symbol: str) -> str:
        coin_id = _SYMBOL_MAP.get(symbol.upper())
        if not coin_id:
            raise ValueError(f"Unsupported symbol: {symbol}")
        return coin_id
