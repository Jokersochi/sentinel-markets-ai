from datetime import datetime
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


class FakePriceResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Any]:
        return self.payload


class FakeAsyncClient:
    payload: dict[str, Any] = {"bitcoin": {"usd": 67240.5, "usd_24h_change": 1.25}}

    def __init__(self, *args: object, **kwargs: object) -> None:
        pass

    async def __aenter__(self) -> "FakeAsyncClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def get(self, url: str, params: dict[str, str]) -> FakePriceResponse:
        assert url == "https://api.coingecko.com/api/v3/simple/price"
        assert params["ids"] == "bitcoin"
        return FakePriceResponse(self.payload)


def test_price_endpoint_returns_provenance_and_freshness(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/api/v1/price/BTC")

    assert response.status_code == 200
    body = response.json()
    assert body["symbol"] == "BTC"
    assert body["price"] == 67240.5
    assert body["change_percent_24h"] == 1.25
    assert body["source"] == "coingecko"

    observed_at = datetime.fromisoformat(body["observed_at"])
    stale_after = datetime.fromisoformat(body["stale_after"])
    assert stale_after > observed_at


def test_price_endpoint_preserves_unknown_24h_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class MissingChangeClient(FakeAsyncClient):
        payload = {"bitcoin": {"usd": 67240.5}}

    monkeypatch.setattr(httpx, "AsyncClient", MissingChangeClient)
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/api/v1/price/BTC")

    assert response.status_code == 200
    assert response.json()["change_percent_24h"] is None


def test_price_endpoint_rejects_unsupported_symbol() -> None:
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/api/v1/price/AAPL")

    assert response.status_code == 404


def test_price_endpoint_fails_closed_when_provider_payload_has_no_price(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class MissingPriceClient(FakeAsyncClient):
        payload = {"bitcoin": {"usd_24h_change": 0.5}}

    monkeypatch.setattr(httpx, "AsyncClient", MissingPriceClient)
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/api/v1/price/BTC")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_unavailable"
