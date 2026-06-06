"""Tests for MarketAnalysisService."""

from app.services.market_analysis import MarketAnalysisService
from sentinel_data.mock import MockMarketDataProvider, MockNewsProvider, MockMacroProvider


def test_market_analysis_service_import() -> None:
    from app.services.market_analysis import MarketAnalysisService
    assert MarketAnalysisService is not None


def test_build_brief_returns_dict() -> None:
    service = MarketAnalysisService(
        market_data=MockMarketDataProvider(),
        news=MockNewsProvider(),
        macro=MockMacroProvider(),
    )
    result = service.build_brief().model_dump()
    assert isinstance(result, dict)
    assert "mode" in result
    assert "watchlist" in result
    assert "macro" in result
    assert "headlines" in result
    assert "summary" in result
    assert "disclaimer" in result
    assert result["mode"] == "demo"


def test_analyze_symbol_returns_dict() -> None:
    service = MarketAnalysisService(
        market_data=MockMarketDataProvider(),
    )
    result = service.analyze_symbol("BTC").model_dump()
    assert isinstance(result, dict)
    assert "mode" in result
    assert "symbol" in result
    assert "quote" in result
    assert "stance" in result
    assert "risk_score" in result
    assert "confidence" in result
    assert "factors" in result
    assert "disclaimer" in result
    assert result["symbol"] == "BTC"
    assert result["mode"] == "demo"
