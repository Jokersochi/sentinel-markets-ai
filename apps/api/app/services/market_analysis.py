"""Demo market analysis service."""

from dataclasses import dataclass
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
    DeterministicMockPipeline,
    MockAnalysisInput,
    PipelineResult,
)
from sentinel_agents.schemas import AssetType, EventRisk, ReportOutput
from sentinel_data.mock import (
    MockMacroProvider,
    MockMarketDataProvider,
    MockNewsProvider,
    UnknownSymbolError,
)
from sentinel_data.providers import MacroSnapshot, MarketQuote, NewsItem
from sentinel_shared.disclaimers import ANALYTICS_DISCLAIMER

DEFAULT_WATCHLIST = ["BTC", "ETH", "SOL", "SPY", "QQQ", "NVDA", "AAPL"]

_ASSET_TYPE_BY_SYMBOL: dict[str, AssetType] = {
    "BTC": "crypto",
    "ETH": "crypto",
    "SOL": "crypto",
    "SPY": "etf",
    "QQQ": "etf",
    "NVDA": "stock",
    "AAPL": "stock",
    "XAU/USD": "commodity",
    "WTI": "commodity",
    "EUR/USD": "forex",
}


def asset_type_for_symbol(symbol: str) -> AssetType:
    """Return the canonical MVP asset type without running market/provider analysis."""

    normalized_symbol = symbol.strip().upper()
    try:
        return _ASSET_TYPE_BY_SYMBOL[normalized_symbol]
    except KeyError as exc:
        raise UnknownSymbolError(normalized_symbol) from exc


@dataclass(frozen=True, slots=True)
class MarketAnalysisRun:
    """One deterministic analysis run with the exact quote used by the pipeline."""

    quote: MarketQuote
    result: PipelineResult


class MarketAnalysisService:
    """Build demo brief and symbol analysis responses."""

    def __init__(
        self,
        market_data: MockMarketDataProvider | None = None,
        news: MockNewsProvider | None = None,
        macro: MockMacroProvider | None = None,
        pipeline: DeterministicMockPipeline | None = None,
    ) -> None:
        self._market_data = market_data or MockMarketDataProvider()
        self._news = news or MockNewsProvider()
        self._macro = macro or MockMacroProvider()
        self._pipeline = pipeline or DeterministicMockPipeline()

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

    def run_symbol_pipeline(self, symbol: str) -> MarketAnalysisRun:
        """Run the strict deterministic pipeline and retain its exact fixture quote."""

        quote = self._market_data.get_quote(symbol)
        macro = self._macro.get_snapshot()
        headlines = self._news.get_headlines()
        result = self._pipeline.run(
            _fixture_analysis_input(
                quote=quote,
                macro=macro,
                headlines=headlines,
            )
        )
        return MarketAnalysisRun(quote=quote, result=result)

    def analyze_symbol(self, symbol: str) -> AnalyzeResponse:
        """Build a deterministic demo analysis through the canonical strict pipeline."""

        run = self.run_symbol_pipeline(symbol)
        report = run.result.report
        if report is None:
            raise RuntimeError("Analysis blocked by compliance guard")

        return AnalyzeResponse(
            mode="demo",
            freshness=_fixture_freshness(),
            symbol=run.quote.symbol,
            quote=_quote_response(run.quote),
            stance=report.stance,
            risk_score=report.risk_score,
            confidence=report.confidence,
            factors=_report_factors(report),
            disclaimer=report.disclaimer,
        )


def _fixture_analysis_input(
    *,
    quote: MarketQuote,
    macro: MacroSnapshot,
    headlines: list[NewsItem],
) -> MockAnalysisInput:
    """Adapt existing static providers without inventing live/calibrated evidence."""

    return MockAnalysisInput(
        asset=quote.symbol,
        asset_type=asset_type_for_symbol(quote.symbol),
        timeframe="1d",
        as_of=datetime.now(UTC),
        price_change_pct=quote.change_percent_24h,
        volatility_pct=_fixture_volatility_proxy(quote.change_percent_24h),
        news_sentiment=_fixture_news_sentiment(headlines),
        macro_pressure=_fixture_macro_pressure(macro),
        data_quality="medium",
        data_status="fixture",
        event_risk=_fixture_event_risk(macro),
        historical_sample=0,
    )


def _fixture_volatility_proxy(change_percent_24h: float) -> float:
    """Use only the static one-day move as a non-live demo volatility proxy."""

    return max(abs(change_percent_24h), 1.0)


def _fixture_news_sentiment(_headlines: list[NewsItem]) -> float:
    """Keep broad fixture headlines neutral until symbol-level relevance exists."""

    return 0.0


def _fixture_macro_pressure(_snapshot: MacroSnapshot) -> float:
    """Avoid claiming a calibrated macro score from three static demo indicators."""

    return 0.0


def _fixture_event_risk(snapshot: MacroSnapshot) -> EventRisk:
    """Use VIX only as a coarse fixture event-risk bucket, not a return forecast."""

    if snapshot.vix >= 30.0:
        return "high"
    if snapshot.vix >= 20.0:
        return "medium"
    return "low"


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
    """Project the approved strict report into the existing public API shape."""

    neutral_factors = [
        factor for output in report.agent_outputs for factor in output.neutral_factors
    ]
    factors = [
        report.summary,
        *report.bullish_case,
        *report.bearish_case,
        *neutral_factors,
        *report.key_risks[:2],
        *report.what_to_watch[:1],
    ]
    return list(dict.fromkeys(factors))
