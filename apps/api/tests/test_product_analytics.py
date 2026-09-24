"""Privacy and stability tests for product analytics events."""

from typing import Any

from fastapi import FastAPI
from starlette.requests import Request

from app.core.analytics import Analytics
from app.core.product_analytics import (
    ProductEvent,
    capture_product_event,
    confidence_band,
    risk_band,
)


class FakePostHogClient:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    def capture(self, event: str, **kwargs: Any) -> str | None:
        self.events.append((event, kwargs))
        return "event-id"

    def capture_exception(self, exception: BaseException | None, **kwargs: Any) -> str | None:
        return "exception-id"

    def shutdown(self) -> None:
        return None


def _request_with_analytics(client: FakePostHogClient) -> Request:
    app = FastAPI()
    app.state.analytics = Analytics(client=client, environment="test", version="1.2.3")
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": [],
            "app": app,
        }
    )


def test_product_event_drops_undocumented_and_non_scalar_properties() -> None:
    client = FakePostHogClient()
    request = _request_with_analytics(client)

    capture_product_event(
        request,
        ProductEvent.WATCHLIST_ITEM_ADDED,
        properties={
            "asset_symbol": "BTC",
            "asset_type": "crypto",
            "user_id": "user-alpha",
            "email": "private@example.com",
            "token": "secret-token",
            "body": {"portfolio": 1000},
        },
    )

    assert len(client.events) == 1
    event, kwargs = client.events[0]
    assert event == "watchlist_item_added"
    assert kwargs["distinct_id"] == "sentinel-api"
    assert kwargs["properties"] == {
        "asset_symbol": "BTC",
        "asset_type": "crypto",
        "service": "sentinel-api",
        "environment": "test",
        "app_version": "1.2.3",
        "$process_person_profile": False,
    }


def test_confidence_bands_are_stable() -> None:
    assert confidence_band(0.0) == "low"
    assert confidence_band(0.39) == "low"
    assert confidence_band(0.4) == "medium"
    assert confidence_band(0.69) == "medium"
    assert confidence_band(0.7) == "high"
    assert confidence_band(1.0) == "high"


def test_risk_bands_are_stable() -> None:
    assert risk_band(0) == "low"
    assert risk_band(33) == "low"
    assert risk_band(34) == "medium"
    assert risk_band(66) == "medium"
    assert risk_band(67) == "high"
    assert risk_band(100) == "high"
