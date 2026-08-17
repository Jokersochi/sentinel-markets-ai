"""Freshness/provenance tests for mobile-facing market analysis."""

from datetime import UTC, datetime, timedelta

import pytest
from app.core.config import Settings
from app.main import create_app
from app.schemas.market import DataFreshnessResponse
from fastapi.testclient import TestClient
from pydantic import ValidationError


def assert_fixture_freshness(payload: dict[str, object]) -> None:
    freshness = payload["freshness"]
    assert isinstance(freshness, dict)
    assert freshness["status"] == "fixture"
    assert isinstance(freshness["generated_at"], str)
    assert freshness["observed_at"] is None
    assert freshness["stale_after"] is None


def test_brief_explicitly_labels_static_data_as_fixture() -> None:
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/api/v1/brief")

    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "demo"
    assert_fixture_freshness(body)


def test_analysis_explicitly_labels_static_data_as_fixture() -> None:
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/api/v1/analyze/BTC")

    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "demo"
    assert_fixture_freshness(body)


def test_fixture_cannot_claim_market_observation_timestamp() -> None:
    generated_at = datetime.now(UTC)

    with pytest.raises(ValidationError, match="fixture freshness cannot include"):
        DataFreshnessResponse(
            status="fixture",
            generated_at=generated_at,
            observed_at=generated_at,
            stale_after=generated_at + timedelta(minutes=1),
        )


def test_current_data_requires_observation_and_staleness_timestamps() -> None:
    with pytest.raises(ValidationError, match="current/stale freshness requires"):
        DataFreshnessResponse(
            status="current",
            generated_at=datetime.now(UTC),
            observed_at=None,
            stale_after=None,
        )
