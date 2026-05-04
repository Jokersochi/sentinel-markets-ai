"""CoinGecko provider for cryptocurrency market data."""

import httpx

from sentinel_data.providers import MarketQuote


class CoinGeckoProvider:
    """Real-time cryptocurrency quotes via CoinGecko API."""

    def __init__(self, api_key: str | None = None):
        self._api_key = api_key
        self._base_url = "https://api.coingecko.com/api/v3"

    async def get_quote(self, symbol: str) -> MarketQuote:
        """Fetch quote by symbol (e.g. BTC, ETH)."""
        symbol_map = {
            "BTC": "bitcoin",
            "ETH": "ethereum",
            "SOL": "solana",
        }
        coin_id = symbol_map.get(symbol.upper())
        if not coin_id:
            raise ValueError(f"Unsupported symbol: {symbol}")

        url = f"{self._base_url}/simple/price"
        params = {"ids": coin_id, "vs_currencies": "usd", "include_24hr_change": "true"}
        if self._api_key:
            params["x_cg_demo_api_key"] = self._api_key

        async with httpx.AsyncClient() as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()

        coin_data = data.get(coin_id, {})
        price = coin_data.get("usd", 0.0)
        change = coin_data.get("usd_24h_change", 0.0)
        return MarketQuote(
            symbol=symbol.upper(), price=price, source="coingecko", change_percent_24h=change
        )
