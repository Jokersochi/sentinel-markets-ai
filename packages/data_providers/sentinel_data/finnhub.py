"""Finnhub provider for real-time stock quotes via WebSocket and REST API."""

import asyncio
import logging
import time
from collections.abc import Callable, Coroutine
from typing import Any

import httpx
import websockets

from sentinel_data.providers import MarketQuote

logger = logging.getLogger(__name__)


class RateLimiter:
    """Simple rate limiter for API calls."""

    def __init__(self, calls_per_second: float = 10.0) -> None:
        self._min_interval = 1.0 / calls_per_second
        self._last_call: float = 0.0
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        """Wait until the next call is allowed."""
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_call
            if elapsed < self._min_interval:
                await asyncio.sleep(self._min_interval - elapsed)
            self._last_call = time.monotonic()


class FinnhubProvider:
    """Real-time stock quotes via Finnhub WebSocket and REST API."""

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key
        self._base_url = "https://finnhub.io/api/v1"
        self._ws_url = f"wss://ws.finnhub.io?token={api_key}"
        self._rate_limiter = RateLimiter(calls_per_second=10.0)
        self._ws: Any = None
        self._subscriptions: set[str] = set()
        self._quote_cache: dict[str, MarketQuote] = {}
        self._ws_lock = asyncio.Lock()

    async def _ensure_websocket(self) -> Any:
        """Ensure WebSocket connection is established."""
        async with self._ws_lock:
            if self._ws is None or not self._ws.open:
                try:
                    self._ws = await websockets.connect(self._ws_url)
                    logger.info("WebSocket connected to Finnhub")
                except Exception as e:
                    logger.error(f"Failed to connect to Finnhub WebSocket: {e}")
                    raise
            return self._ws

    async def subscribe(self, symbol: str) -> None:
        """Subscribe to real-time updates for a symbol."""
        if symbol in self._subscriptions:
            return
        ws = await self._ensure_websocket()
        try:
            await ws.send(f'{{"type":"subscribe","symbol":"{symbol}"}}')
            self._subscriptions.add(symbol)
            logger.debug(f"Subscribed to {symbol}")
        except Exception as e:
            logger.error(f"Failed to subscribe to {symbol}: {e}")
            raise

    async def unsubscribe(self, symbol: str) -> None:
        """Unsubscribe from real-time updates for a symbol."""
        if symbol not in self._subscriptions:
            return
        if self._ws and self._ws.open:
            try:
                await self._ws.send(f'{{"type":"unsubscribe","symbol":"{symbol}"}}')
                self._subscriptions.remove(symbol)
                logger.debug(f"Unsubscribed from {symbol}")
            except Exception as e:
                logger.error(f"Failed to unsubscribe from {symbol}: {e}")

    async def listen(self, callback: Callable[[MarketQuote], Coroutine[Any, Any, None]]) -> None:
        """Listen for real-time quote updates and invoke callback with MarketQuote."""
        ws = await self._ensure_websocket()
        try:
            async for message in ws:
                try:
                    import json

                    data = json.loads(message)
                    if data.get("type") == "trade":
                        for trade in data.get("data", []):
                            symbol = trade.get("s", "")
                            price = float(trade.get("p", 0))
                            quote = MarketQuote(
                                symbol=symbol,
                                price=price,
                                source="finnhub",
                                change_percent_24h=0.0,
                            )
                            self._quote_cache[symbol] = quote
                            await callback(quote)
                except Exception as e:
                    logger.warning(f"Error processing WebSocket message: {e}")
        except Exception as e:
            logger.error(f"WebSocket connection lost: {e}")
            self._ws = None
            raise

    async def get_quote(self, symbol: str) -> MarketQuote:
        """Fetch quote via REST API as fallback."""
        await self._rate_limiter.acquire()
        url = f"{self._base_url}/quote"
        params = {"symbol": symbol, "token": self._api_key}
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(url, params=params, timeout=10.0)
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPStatusError as e:
            logger.error(f"HTTP error fetching quote for {symbol}: {e}")
            raise
        except httpx.RequestError as e:
            logger.error(f"Request error fetching quote for {symbol}: {e}")
            raise

        if not data.get("c"):
            raise ValueError(f"No quote data for symbol: {symbol}")

        price = float(data.get("c", 0))
        prev_close = float(data.get("pc", price))
        change = ((price - prev_close) / prev_close * 100) if prev_close else 0.0

        quote = MarketQuote(
            symbol=symbol.upper(),
            price=price,
            source="finnhub",
            change_percent_24h=change,
        )
        self._quote_cache[symbol.upper()] = quote
        return quote

    async def close(self) -> None:
        """Close WebSocket connection and clean up."""
        async with self._ws_lock:
            if self._ws and self._ws.open:
                for symbol in list(self._subscriptions):
                    await self.unsubscribe(symbol)
                await self._ws.close()
                self._ws = None
                logger.info("Finnhub WebSocket closed")
