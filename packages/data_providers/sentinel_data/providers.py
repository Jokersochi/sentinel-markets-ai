"""Provider contracts for market data integrations."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class MarketQuote:
    """Minimal quote shape for future data providers."""

    symbol: str
    price: float
    source: str
    change_percent_24h: float
    bid: float | None = None
    ask: float | None = None
    bid_size: float | None = None
    ask_size: float | None = None
    timestamp: datetime | None = None
    last_trade_timestamp: datetime | None = None


@dataclass(frozen=True)
class NewsItem:
    """Minimal news item shape for market briefs."""

    title: str
    source: str
    url: str | None = None


@dataclass(frozen=True)
class MacroSnapshot:
    """Minimal macro context shape for market briefs."""

    dxy: float
    us10y: float
    vix: float
    source: str


class MarketDataProvider(Protocol):
    """Interface for market data providers."""

    def get_quote(self, symbol: str) -> MarketQuote:
        """Return the latest available quote for a symbol."""


class NewsProvider(Protocol):
    """Interface for market news providers."""

    def get_headlines(self) -> list[NewsItem]:
        """Return current market headlines."""


class MacroProvider(Protocol):
    """Interface for macro context providers."""

    def get_snapshot(self) -> MacroSnapshot:
        """Return current macro snapshot."""
