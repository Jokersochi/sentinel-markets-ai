"""API regressions for the deterministic strict analysis pipeline."""

import re

from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


def test_analyze_uses_fixture_capped_multi_agent_report() -> None:
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/api/v1/analyze/BTC")

    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "demo"
    assert body["freshness"]["status"] == "fixture"
    assert body["freshness"]["observed_at"] is None
    assert body["freshness"]["stale_after"] is None
    assert body["confidence"] <= 0.55
    assert body["confidence"] != 0.62
    assert body["stance"] in {"constructive", "neutral", "cautious", "mixed"}
    assert 0 <= body["risk_score"] <= 100


def test_analyze_user_facing_factors_contain_no_direct_trade_commands() -> None:
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/api/v1/analyze/BTC")

    assert response.status_code == 200
    factors = " ".join(response.json()["factors"])
    assert re.search(r"\b(?:buy|sell)\b", factors, flags=re.IGNORECASE) is None
    assert re.search(r"\bgo\s+(?:long|short)\b", factors, flags=re.IGNORECASE) is None


def test_analyze_semantics_repeat_for_identical_fixture_inputs() -> None:
    client = TestClient(create_app(Settings(environment="test")))

    first = client.get("/api/v1/analyze/BTC").json()
    second = client.get("/api/v1/analyze/BTC").json()

    for field in ("symbol", "stance", "risk_score", "confidence", "factors", "disclaimer"):
        assert first[field] == second[field]
