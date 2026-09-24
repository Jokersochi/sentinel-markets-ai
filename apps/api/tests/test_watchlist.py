"""Authenticated watchlist API tests."""

from datetime import timedelta
from typing import Any

from app.core.analytics import Analytics
from app.core.security import create_access_token
from fastapi import FastAPI
from httpx import AsyncClient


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


def auth_headers(subject: str) -> dict[str, str]:
    token = create_access_token(
        {"sub": subject, "role": "subscriber"},
        timedelta(minutes=5),
    )
    return {"Authorization": f"Bearer {token}"}


async def test_watchlist_requires_authentication(async_client: AsyncClient) -> None:
    response = await async_client.get("/api/v1/watchlist")

    assert response.status_code == 401


async def test_watchlist_requires_valid_subject(async_client: AsyncClient) -> None:
    token = create_access_token({"role": "subscriber"}, timedelta(minutes=5))

    response = await async_client.get(
        "/api/v1/watchlist",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401


async def test_watchlist_add_is_normalized_and_idempotent(async_client: AsyncClient) -> None:
    headers = auth_headers("user-alpha")

    first = await async_client.put("/api/v1/watchlist/btc", headers=headers)
    second = await async_client.put("/api/v1/watchlist/BTC", headers=headers)
    listing = await async_client.get("/api/v1/watchlist", headers=headers)

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["symbol"] == "BTC"
    assert first.json()["asset_type"] == "crypto"
    assert listing.status_code == 200
    assert [item["symbol"] for item in listing.json()["items"]] == ["BTC"]
    assert "as_of" in listing.json()


async def test_watchlist_rejects_unsupported_symbol(async_client: AsyncClient) -> None:
    response = await async_client.put(
        "/api/v1/watchlist/DOGE",
        headers=auth_headers("user-alpha"),
    )

    assert response.status_code == 404


async def test_watchlist_is_isolated_by_authenticated_subject(async_client: AsyncClient) -> None:
    alpha_headers = auth_headers("user-alpha")
    beta_headers = auth_headers("user-beta")

    assert (
        await async_client.put("/api/v1/watchlist/BTC", headers=alpha_headers)
    ).status_code == 200
    assert (
        await async_client.put("/api/v1/watchlist/ETH", headers=beta_headers)
    ).status_code == 200

    alpha = await async_client.get("/api/v1/watchlist", headers=alpha_headers)
    beta = await async_client.get("/api/v1/watchlist", headers=beta_headers)

    assert [item["symbol"] for item in alpha.json()["items"]] == ["BTC"]
    assert [item["symbol"] for item in beta.json()["items"]] == ["ETH"]

    delete_other = await async_client.delete(
        "/api/v1/watchlist/ETH",
        headers=alpha_headers,
    )
    beta_after = await async_client.get("/api/v1/watchlist", headers=beta_headers)

    assert delete_other.status_code == 204
    assert [item["symbol"] for item in beta_after.json()["items"]] == ["ETH"]


async def test_watchlist_owner_can_delete_own_item(async_client: AsyncClient) -> None:
    headers = auth_headers("user-alpha")
    await async_client.put("/api/v1/watchlist/BTC", headers=headers)

    deleted = await async_client.delete("/api/v1/watchlist/BTC", headers=headers)
    listing = await async_client.get("/api/v1/watchlist", headers=headers)

    assert deleted.status_code == 204
    assert listing.json()["items"] == []


async def test_watchlist_removal_event_requires_existing_row(
    async_client: AsyncClient,
    test_app: FastAPI,
) -> None:
    client = FakePostHogClient()
    test_app.state.analytics = Analytics(client=client, environment="test", version="1.2.3")
    headers = auth_headers("user-alpha")

    first_noop = await async_client.delete("/api/v1/watchlist/BTC", headers=headers)
    added = await async_client.put("/api/v1/watchlist/BTC", headers=headers)
    deleted = await async_client.delete("/api/v1/watchlist/BTC", headers=headers)
    second_noop = await async_client.delete("/api/v1/watchlist/BTC", headers=headers)

    assert first_noop.status_code == 204
    assert added.status_code == 200
    assert deleted.status_code == 204
    assert second_noop.status_code == 204

    removal_events = [
        event for event, _kwargs in client.events if event == "watchlist_item_removed"
    ]
    assert removal_events == ["watchlist_item_removed"]
