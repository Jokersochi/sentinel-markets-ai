"""Market quote boundary used by paper execution."""

import inspect
import math
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Protocol

from app.core.config import Settings, get_settings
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

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._coingecko: CoinGeckoProvider | None = None
        self._finnhub: FinnhubProvider | None = None
        self._twelve_data: TwelveDataProvider | None = None

    def _select_provider(
        self, symbol: str
    ) -> CoinGeckoProvider | FinnhubProvider | TwelveDataProvider:
        if symbol in self._crypto_symbols:
            if self._coingecko is None:
                self._coingecko = CoinGeckoProvider(self._settings.coingecko_api_key)
            return self._coingecko
        if self._settings.finnhub_api_key:
            if self._finnhub is None:
                self._finnhub = FinnhubProvider(self._settings.finnhub_api_key)
            return self._finnhub
        if self._settings.twelve_data_api_key:
            if self._twelve_data is None:
                self._twelve_data = TwelveDataProvider(self._settings.twelve_data_api_key)
            return self._twelve_data
        raise ValueError("No server-side market data provider is configured for this symbol")

    async def get_quote(self, symbol: str) -> QuoteSnapshot:
        normalized = symbol.upper()
        provider = self._select_provider(normalized)

        result = provider.get_quote(normalized)
        quote = await result if inspect.isawaitable(result) else result
        received_at = datetime.now(UTC)

        if not math.isfinite(quote.price) or quote.price <= 0:
            raise ValueError("Market data provider returned a non-positive price")

        market_at = quote.timestamp or quote.last_trade_timestamp
        if not isinstance(market_at, datetime):
            raise ValueError("Market data provider did not supply a quote timestamp")
        if market_at.tzinfo is None or market_at.utcoffset() is None:
            raise ValueError("Market data provider returned a naive quote timestamp")

        return QuoteSnapshot(
            symbol=quote.symbol.upper(),
            price_usd=Decimal(str(quote.price)),
            source=quote.source,
            market_at=market_at.astimezone(UTC),
            received_at=received_at,
        )
