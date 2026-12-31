"""Finnhub provider for real-time stock quotes via WebSocket and REST API."""

import asyncio
import json
import logging
import time
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from typing import Any

import httpx
import websockets

from sentinel_data.providers import MarketQuote

logger = logging.getLogger(__name__)


def _is_ws_open(ws: Any) -> bool:
    """Check whether a websockets connection is open across websockets v13 and v14+."""
    if ws is None:
        return False
    state = getattr(ws, "state", None)
    state_name = getattr(state, "name", None)
    if isinstance(state_name, str):
        return state_name == "OPEN"
    open_attr = getattr(ws, "open", None)
    return bool(open_attr) if open_attr is not None else False


def _epoch_to_utc(raw: Any, *, divisor: float = 1.0) -> datetime | None:
    """Convert a positive Unix epoch value to an aware UTC datetime."""
    if not isinstance(raw, (int, float)) or raw <= 0:
        return None
    try:
        return datetime.fromtimestamp(float(raw) / divisor, tz=UTC)
    except (OverflowError, OSError, ValueError):
        return None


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

    def _redact(self, message: object) -> str:
        """Redact the configured API key from log strings."""
        text = str(message)
        if self._api_key:
            text = text.replace(self._api_key, "***")
        return text

    async def _ensure_websocket(self) -> Any:
        """Ensure WebSocket connection is established."""
        async with self._ws_lock:
            if not _is_ws_open(self._ws):
                try:
                    self._ws = await websockets.connect(self._ws_url)
                    logger.info("WebSocket connected to Finnhub")
                except Exception as e:
                    logger.error(f"Failed to connect to Finnhub WebSocket: {self._redact(e)}")
                    raise
            return self._ws

    async def subscribe(self, symbol: str) -> None:
        """Subscribe to real-time updates for a symbol."""
        if symbol in self._subscriptions:
            return
        ws = await self._ensure_websocket()
        try:
            await ws.send(json.dumps({"type": "subscribe", "symbol": symbol}))
            self._subscriptions.add(symbol)
            logger.debug(f"Subscribed to {symbol}")
        except Exception as e:
            logger.error(f"Failed to subscribe to {symbol}: {self._redact(e)}")
            raise

    async def unsubscribe(self, symbol: str) -> None:
        """Unsubscribe from real-time updates for a symbol."""
        if symbol not in self._subscriptions:
            return
        if _is_ws_open(self._ws):
            try:
                await self._ws.send(json.dumps({"type": "unsubscribe", "symbol": symbol}))
                self._subscriptions.remove(symbol)
                logger.debug(f"Unsubscribed from {symbol}")
            except Exception as e:
                logger.error(f"Failed to unsubscribe from {symbol}: {self._redact(e)}")

    async def listen(self, callback: Callable[[MarketQuote], Coroutine[Any, Any, None]]) -> None:
        """Listen for real-time quote updates and invoke callback with MarketQuote."""
        ws = await self._ensure_websocket()
        try:
            async for message in ws:
                try:
                    data = json.loads(message)
                    if data.get("type") == "trade":
                        for trade in data.get("data", []):
                            symbol = trade.get("s", "")
                            raw_price = trade.get("p")
                            if raw_price is None:
                                continue
                            price = float(raw_price)
                            trade_ts = _epoch_to_utc(trade.get("t"), divisor=1000.0)
                            quote = MarketQuote(
                                symbol=symbol,
                                price=price,
                                source="finnhub",
                                change_percent_24h=0.0,
                                timestamp=trade_ts,
                                last_trade_timestamp=trade_ts,
                            )
                            self._quote_cache[symbol] = quote
                            await callback(quote)
                except Exception as e:
                    logger.warning(f"Error processing WebSocket message: {self._redact(e)}")
        except Exception as e:
            logger.error(f"WebSocket connection lost: {self._redact(e)}")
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
            logger.error(f"HTTP error fetching quote for {symbol}: {self._redact(e)}")
            raise
        except httpx.RequestError as e:
            logger.error(f"Request error fetching quote for {symbol}: {self._redact(e)}")
            raise

        if not isinstance(data, dict) or data.get("c") is None:
            raise ValueError(f"No quote data for symbol: {symbol}")

        price = float(data["c"])
        if price <= 0:
            raise ValueError(f"No quote data for symbol: {symbol}")
        raw_prev_close = data.get("pc")
        prev_close = float(raw_prev_close) if raw_prev_close is not None else price
        change = ((price - prev_close) / prev_close * 100) if prev_close else 0.0
        quote_ts = _epoch_to_utc(data.get("t"))

        quote = MarketQuote(
            symbol=symbol.upper(),
            price=price,
            source="finnhub",
            change_percent_24h=change,
            timestamp=quote_ts,
        )
        self._quote_cache[symbol.upper()] = quote
        return quote

    async def close(self) -> None:
        """Close WebSocket connection and clean up."""
        async with self._ws_lock:
            if _is_ws_open(self._ws):
                for symbol in list(self._subscriptions):
                    await self.unsubscribe(symbol)
                await self._ws.close()
                self._ws = None
                logger.info("Finnhub WebSocket closed")
