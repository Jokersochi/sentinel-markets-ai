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
from sentinel_agents.pipeline import (
    AnalysisContext,
    DeterministicAnalysisPipeline,
    infer_asset_type,
)
from sentinel_agents.schemas import ReportOutput
from sentinel_data.mock import MockMacroProvider, MockMarketDataProvider, MockNewsProvider
from sentinel_data.providers import MacroSnapshot, MarketQuote, NewsItem
from sentinel_shared.disclaimers import ANALYTICS_DISCLAIMER

DEFAULT_WATCHLIST = ["BTC", "ETH", "SOL", "SPY", "QQQ", "NVDA", "AAPL"]


class MarketAnalysisService:
    """Build demo brief and strict multi-agent symbol analysis responses."""

    def __init__(
        self,
        market_data: MockMarketDataProvider | None = None,
        news: MockNewsProvider | None = None,
        macro: MockMacroProvider | None = None,
        pipeline: DeterministicAnalysisPipeline | None = None,
    ) -> None:
        self._market_data = market_data or MockMarketDataProvider()
        self._news = news or MockNewsProvider()
        self._macro = macro or MockMacroProvider()
        self._pipeline = pipeline or DeterministicAnalysisPipeline()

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
        """Build deterministic demo analysis through strict multi-agent contracts."""

        quote = self._market_data.get_quote(symbol)
        macro = self._macro.get_snapshot()
        headlines = self._news.get_headlines()
        report = self._pipeline.run(
            AnalysisContext(
                asset=quote.symbol,
                asset_type=infer_asset_type(quote.symbol),
                price=quote.price,
                change_percent_24h=quote.change_percent_24h,
                headlines=tuple(item.title for item in headlines),
                dxy=macro.dxy,
                us10y=macro.us10y,
                vix=macro.vix,
                source=quote.source,
                data_status="fixture",
            )
        )

        return AnalyzeResponse(
            mode="demo",
            freshness=_fixture_freshness(),
            symbol=quote.symbol,
            quote=_quote_response(quote),
            stance=report.stance,
            risk_score=report.risk_score,
            confidence=report.confidence,
            factors=_report_factors(report),
            disclaimer=report.disclaimer,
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


def _report_factors(report: ReportOutput) -> list[str]:
    factors = [
        report.summary,
        *report.bullish_case,
        *report.bearish_case,
        *report.key_risks[:2],
        *report.what_to_watch[:1],
    ]
    return list(dict.fromkeys(factors))
