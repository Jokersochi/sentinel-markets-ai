"""Market quote boundary used by paper execution."""

import inspect
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Protocol

from sentinel_data.coingecko import CoinGeckoProvider
from sentinel_data.finnhub import FinnhubProvider
from sentinel_data.stock_provider import TwelveDataProvider


@dataclass(frozen=True)
class QuoteSnapshot:
    """Server-observed quote with enough provenance for execution audit."""

    symbol: str
    price_usd: Decimal
    source: str
    market_at: datetime
    received_at: datetime


class PaperQuoteProvider(Protocol):
    """Quote provider contract; callers never accept execution prices from clients."""

    async def get_quote(self, symbol: str) -> QuoteSnapshot:
        """Return a current USD quote or raise an integration error."""


class ConfiguredPaperQuoteProvider:
    """Select an existing live provider without exposing provider keys to the API."""

    _crypto_symbols = frozenset({"BTC", "ETH", "SOL"})

    async def get_quote(self, symbol: str) -> QuoteSnapshot:
        normalized = symbol.upper()
        provider: CoinGeckoProvider | FinnhubProvider | TwelveDataProvider
        if normalized in self._crypto_symbols:
            provider = CoinGeckoProvider(os.getenv("COINGECKO_API_KEY"))
        elif finnhub_key := os.getenv("FINNHUB_API_KEY"):
            provider = FinnhubProvider(finnhub_key)
        elif twelve_data_key := os.getenv("TWELVE_DATA_API_KEY"):
            provider = TwelveDataProvider(twelve_data_key)
        else:
            raise ValueError("No server-side market data provider is configured for this symbol")

        received_at = datetime.now(UTC)
        result = provider.get_quote(normalized)
        quote = await result if inspect.isawaitable(result) else result
        if quote.price <= 0:
            raise ValueError("Market data provider returned a non-positive price")
        return QuoteSnapshot(
            symbol=quote.symbol.upper(),
            price_usd=Decimal(str(quote.price)),
            source=quote.source,
            market_at=received_at,
            received_at=datetime.now(UTC),
        )
