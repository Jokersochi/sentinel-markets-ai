"""Provider contracts for market data integrations."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class MarketQuote:
    """Minimal quote shape for future data providers."""

    symbol: str
    price: float
    source: str


class MarketDataProvider(Protocol):
    """Interface for market data providers."""

    def get_quote(self, symbol: str) -> MarketQuote:
        """Return the latest available quote for a symbol."""
