"""Deterministic demo data providers.

These providers make the MVP runnable without external API keys. They are not
intended to represent live market data.
"""

from sentinel_data.providers import MacroSnapshot, MarketQuote, NewsItem


class UnknownSymbolError(ValueError):
    """Raised when demo data does not contain a requested symbol."""


class MockMarketDataProvider:
    """Static quotes for the first MVP asset universe."""

    _quotes: dict[str, MarketQuote] = {
        "BTC": MarketQuote("BTC", 100_000.0, "mock", 1.8),
        "ETH": MarketQuote("ETH", 5_000.0, "mock", 1.2),
        "SOL": MarketQuote("SOL", 220.0, "mock", -0.7),
        "SPY": MarketQuote("SPY", 620.0, "mock", 0.3),
        "QQQ": MarketQuote("QQQ", 540.0, "mock", 0.5),
        "NVDA": MarketQuote("NVDA", 145.0, "mock", 2.1),
        "AAPL": MarketQuote("AAPL", 215.0, "mock", -0.2),
        "XAU/USD": MarketQuote("XAU/USD", 2_420.0, "mock", 0.4),
        "WTI": MarketQuote("WTI", 78.0, "mock", -1.1),
        "EUR/USD": MarketQuote("EUR/USD", 1.09, "mock", 0.1),
    }

    def get_quote(self, symbol: str) -> MarketQuote:
        """Return a demo quote for a symbol."""

        normalized_symbol = symbol.strip().upper()
        try:
            return self._quotes[normalized_symbol]
        except KeyError as exc:
            raise UnknownSymbolError(normalized_symbol) from exc

    def list_symbols(self) -> list[str]:
        """Return supported demo symbols."""

        return list(self._quotes)


class MockNewsProvider:
    """Static headlines for demo market briefs."""

    def get_headlines(self) -> list[NewsItem]:
        """Return demo headlines."""

        return [
            NewsItem("Macro risk remains the dominant driver for broad markets", "mock"),
            NewsItem("Crypto majors consolidate while liquidity conditions stay mixed", "mock"),
            NewsItem("AI leaders continue to influence index breadth and sentiment", "mock"),
        ]


class MockMacroProvider:
    """Static macro context for demo market briefs."""

    def get_snapshot(self) -> MacroSnapshot:
        """Return demo macro context."""

        return MacroSnapshot(dxy=104.2, us10y=4.38, vix=16.4, source="mock")
