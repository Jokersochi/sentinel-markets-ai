"""Stable, privacy-safe product analytics taxonomy for server-side events."""

from collections.abc import Mapping
from enum import StrEnum

from fastapi import Request

from app.core.analytics import Analytics


class ProductEvent(StrEnum):
    """Low-cardinality product events used for adoption and reliability measurement."""

    MARKET_BRIEF_VIEWED = "market_brief_viewed"
    ASSET_ANALYSIS_COMPLETED = "asset_analysis_completed"
    PRICE_OBSERVATION_SERVED = "price_observation_served"
    WATCHLIST_ITEM_ADDED = "watchlist_item_added"
    WATCHLIST_ITEM_REMOVED = "watchlist_item_removed"
    PAYMENT_CHECKOUT_BLOCKED = "payment_checkout_blocked"


_ALLOWED_PROPERTIES: dict[ProductEvent, frozenset[str]] = {
    ProductEvent.MARKET_BRIEF_VIEWED: frozenset({"mode", "data_status"}),
    ProductEvent.ASSET_ANALYSIS_COMPLETED: frozenset(
        {
            "asset_symbol",
            "mode",
            "stance",
            "risk_band",
            "confidence_band",
            "data_status",
        }
    ),
    ProductEvent.PRICE_OBSERVATION_SERVED: frozenset(
        {"asset_symbol", "provider", "freshness_seconds"}
    ),
    ProductEvent.WATCHLIST_ITEM_ADDED: frozenset({"asset_symbol", "asset_type"}),
    ProductEvent.WATCHLIST_ITEM_REMOVED: frozenset({"asset_symbol", "asset_type"}),
    ProductEvent.PAYMENT_CHECKOUT_BLOCKED: frozenset({"plan_known"}),
}

_SAFE_SCALAR_TYPES = (str, int, float, bool)


def confidence_band(value: float) -> str:
    """Bucket model confidence to avoid high-cardinality telemetry."""

    if value < 0.4:
        return "low"
    if value < 0.7:
        return "medium"
    return "high"


def risk_band(score: int) -> str:
    """Bucket a 0-100 risk score for aggregate product analytics."""

    if score < 34:
        return "low"
    if score < 67:
        return "medium"
    return "high"


def _safe_properties(
    event: ProductEvent,
    properties: Mapping[str, object] | None,
) -> dict[str, object]:
    """Allow only documented low-cardinality scalar properties for each event."""

    if not properties:
        return {}

    allowed = _ALLOWED_PROPERTIES[event]
    return {
        key: value
        for key, value in properties.items()
        if key in allowed and isinstance(value, _SAFE_SCALAR_TYPES)
    }


def capture_product_event(
    request: Request,
    event: ProductEvent,
    *,
    properties: Mapping[str, object] | None = None,
) -> None:
    """Capture a product event without exporting request/user payloads or identifiers."""

    analytics = getattr(request.app.state, "analytics", None)
    if not isinstance(analytics, Analytics):
        return

    analytics.capture(
        event.value,
        properties=_safe_properties(event, properties),
    )
