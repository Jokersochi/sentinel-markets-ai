"""Stock market data provider using Twelve Data API."""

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
        async with httpx.AsyncClient() as client:
            response = await client.get(f"{self._base_url}/quote", params=params)
            response.raise_for_status()
            data = response.json()

        if "close" not in data:
            raise ValueError(f"Unknown symbol: {symbol}")

        price = float(data.get("close", 0))
        change = float(data.get("percent_change", 0))
        return MarketQuote(
            symbol=symbol.upper(),
            price=price,
            source="twelve_data",
            change_percent_24h=change,
        )
