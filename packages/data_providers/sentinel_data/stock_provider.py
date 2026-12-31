"""Stock market data provider using Twelve Data API."""

import math
from datetime import UTC, datetime

import httpx

from sentinel_data.providers import MarketQuote


class TwelveDataProvider:
    """Real-time stock quotes via Twelve Data API."""

    def __init__(self, api_key: str):
        self._api_key = api_key
        self._base_url = "https://api.twelvedata.com/v1"

    async def get_quote(self, symbol: str) -> MarketQuote:
        """Fetch quote for a stock symbol."""
        params = {
            "symbol": symbol,
            "apikey": self._api_key,
            "format": "json",
        }
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(f"{self._base_url}/quote", params=params)
            response.raise_for_status()
            data = response.json()

        if not isinstance(data, dict) or data.get("close") is None:
            raise ValueError(f"Unknown symbol: {symbol}")

        try:
            price = float(data["close"])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid price for symbol: {symbol}") from exc
        if not math.isfinite(price) or price <= 0:
            raise ValueError(f"Non-positive or non-finite price for symbol: {symbol}")

        raw_change = data.get("percent_change")
        if raw_change is None or raw_change == "" or isinstance(raw_change, bool):
            change = 0.0
        else:
            try:
                parsed_change = float(raw_change)
                change = parsed_change if math.isfinite(parsed_change) else 0.0
            except (TypeError, ValueError):
                change = 0.0

        quote_ts: datetime | None = None
        raw_ts = data.get("timestamp")
        if isinstance(raw_ts, (int, float)) and not isinstance(raw_ts, bool) and raw_ts > 0:
            try:
                quote_ts = datetime.fromtimestamp(float(raw_ts), tz=UTC)
            except (OverflowError, OSError, ValueError):
                quote_ts = None

        return MarketQuote(
            symbol=symbol.upper(),
            price=price,
            source="twelve_data",
            change_percent_24h=change,
            timestamp=quote_ts,
        )
