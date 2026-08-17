"""Demo market analysis service."""

from datetime import UTC, datetime

from app.schemas.market import (
    AnalyzeResponse,
    BriefResponse,
    DataFreshnessResponse,
    MacroSnapshotResponse,
    NewsItemResponse,
    QuoteResponse,
)
from sentinel_data.mock import MockMacroProvider, MockMarketDataProvider, MockNewsProvider
from sentinel_data.providers import MacroSnapshot, MarketQuote, NewsItem
from sentinel_shared.disclaimers import ANALYTICS_DISCLAIMER

DEFAULT_WATCHLIST = ["BTC", "ETH", "SOL", "SPY", "QQQ", "NVDA", "AAPL"]


class MarketAnalysisService:
    """Build demo brief and symbol analysis responses."""

    def __init__(
        self,
        market_data: MockMarketDataProvider | None = None,
        news: MockNewsProvider | None = None,
        macro: MockMacroProvider | None = None,
    ) -> None:
        self._market_data = market_data or MockMarketDataProvider()
        self._news = news or MockNewsProvider()
        self._macro = macro or MockMacroProvider()

    def build_brief(self) -> BriefResponse:
        """Build a demo daily market brief."""

        macro = self._macro.get_snapshot()
        headlines = self._news.get_headlines()
        watchlist = [self._market_data.get_quote(symbol) for symbol in DEFAULT_WATCHLIST]

        return BriefResponse(
            mode="demo",
            freshness=_fixture_freshness(),
            summary=(
                "Demo market brief: risk appetite is mixed, macro conditions remain important, "
                "and users should verify all scenarios before acting."
            ),
            macro=_macro_response(macro),
            headlines=[_news_response(item) for item in headlines],
            watchlist=[_quote_response(quote) for quote in watchlist],
            disclaimer=ANALYTICS_DISCLAIMER,
        )

    def analyze_symbol(self, symbol: str) -> AnalyzeResponse:
        """Build a deterministic demo analysis for one symbol."""

        quote = self._market_data.get_quote(symbol)
        stance = _stance_for_change(quote.change_percent_24h)
        risk_score = _risk_score_for_symbol(quote.symbol, quote.change_percent_24h)

        return AnalyzeResponse(
            mode="demo",
            freshness=_fixture_freshness(),
            symbol=quote.symbol,
            quote=_quote_response(quote),
            stance=stance,
            risk_score=risk_score,
            confidence=0.62,
            factors=[
                f"24h change is {quote.change_percent_24h:.1f}%.",
                "Macro and liquidity context should be checked before forming a thesis.",
                "Demo mode uses static data and cannot validate live execution risk.",
            ],
            disclaimer=ANALYTICS_DISCLAIMER,
        )


def _fixture_freshness() -> DataFreshnessResponse:
    """Describe static demo data without implying a current market observation."""
    return DataFreshnessResponse(
        status="fixture",
        generated_at=datetime.now(UTC),
        observed_at=None,
        stale_after=None,
    )


def _quote_response(quote: MarketQuote) -> QuoteResponse:
    return QuoteResponse(
        symbol=quote.symbol,
        price=quote.price,
        source=quote.source,
        change_percent_24h=quote.change_percent_24h,
    )


def _news_response(item: NewsItem) -> NewsItemResponse:
    return NewsItemResponse(title=item.title, source=item.source, url=item.url)


def _macro_response(snapshot: MacroSnapshot) -> MacroSnapshotResponse:
    return MacroSnapshotResponse(
        dxy=snapshot.dxy,
        us10y=snapshot.us10y,
        vix=snapshot.vix,
        source=snapshot.source,
    )


def _stance_for_change(change_percent_24h: float) -> str:
    if change_percent_24h >= 1.0:
        return "constructive"
    if change_percent_24h <= -1.0:
        return "cautious"
    return "neutral"


def _risk_score_for_symbol(symbol: str, change_percent_24h: float) -> int:
    base_score = 65 if symbol in {"BTC", "ETH", "SOL"} else 45
    volatility_adjustment = min(int(abs(change_percent_24h) * 5), 20)
    return min(base_score + volatility_adjustment, 100)
