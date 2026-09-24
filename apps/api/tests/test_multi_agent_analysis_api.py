"""API regressions for the canonical deterministic analysis pipeline adapter."""

import re

from app.core.config import Settings
from app.main import create_app
from app.services.market_analysis import _fixture_analysis_input
from fastapi.testclient import TestClient
from sentinel_data.mock import MockMacroProvider, MockMarketDataProvider, MockNewsProvider


def test_analyze_uses_fixture_capped_canonical_pipeline() -> None:
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/api/v1/analyze/BTC")

    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "demo"
    assert body["freshness"]["status"] == "fixture"
    assert body["freshness"]["observed_at"] is None
    assert body["freshness"]["stale_after"] is None
    assert 0.0 <= body["confidence"] <= 0.55
    assert body["confidence"] != 0.62
    assert body["stance"] in {"constructive", "neutral", "cautious", "mixed"}
    assert 0 <= body["risk_score"] <= 100


def test_fixture_adapter_claims_no_symbol_news_or_historical_edge() -> None:
    market = MockMarketDataProvider()
    macro = MockMacroProvider()
    news = MockNewsProvider()

    request = _fixture_analysis_input(
        quote=market.get_quote("BTC"),
        macro=macro.get_snapshot(),
        headlines=news.get_headlines(),
    )

    assert request.data_status == "fixture"
    assert request.data_quality == "medium"
    assert request.historical_sample == 0
    assert request.news_sentiment == 0.0
    assert request.macro_pressure == 0.0
    assert request.volatility_pct == 1.8


def test_fixture_adapter_uses_strict_asset_types() -> None:
    market = MockMarketDataProvider()
    macro = MockMacroProvider()
    news = MockNewsProvider()

    nvda = _fixture_analysis_input(
        quote=market.get_quote("NVDA"),
        macro=macro.get_snapshot(),
        headlines=news.get_headlines(),
    )
    eurusd = _fixture_analysis_input(
        quote=market.get_quote("EUR/USD"),
        macro=macro.get_snapshot(),
        headlines=news.get_headlines(),
    )

    assert nvda.asset_type == "stock"
    assert eurusd.asset_type == "forex"


def test_analyze_user_facing_factors_contain_no_direct_trade_commands() -> None:
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/api/v1/analyze/BTC")

    assert response.status_code == 200
    factors = " ".join(response.json()["factors"])
    assert re.search(r"\b(?:buy now|sell now)\b", factors, flags=re.IGNORECASE) is None
    assert re.search(r"\bgo\s+(?:long|short)\b", factors, flags=re.IGNORECASE) is None
    assert "guaranteed profit" not in factors.lower()


def test_analyze_semantics_repeat_for_identical_fixture_inputs() -> None:
    client = TestClient(create_app(Settings(environment="test")))

    first = client.get("/api/v1/analyze/BTC").json()
    second = client.get("/api/v1/analyze/BTC").json()

    for field in ("symbol", "stance", "risk_score", "confidence", "factors", "disclaimer"):
        assert first[field] == second[field]


def test_neutral_analysis_preserves_symbol_specific_price_rationale() -> None:
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/api/v1/analyze/AAPL")

    assert response.status_code == 200
    factors = response.json()["factors"]
    assert any("price_momentum" in factor for factor in factors)


def test_analyze_unknown_symbol_still_fails_closed() -> None:
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/api/v1/analyze/UNKNOWN")

    assert response.status_code == 404
