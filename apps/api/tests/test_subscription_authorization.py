"""Authorization tests for subscription management endpoints."""

from app.core.security import create_access_token
from httpx import AsyncClient


async def test_subscription_routes_require_the_configured_owner(async_client: AsyncClient) -> None:
    owner_token = create_access_token({"sub": "owner@localhost", "role": "owner"})
    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    created = await async_client.post(
        "/api/v1/subscription",
        params={"plan": "premium", "user_id": 7001},
        headers=owner_headers,
    )

    assert created.status_code == 200
    subscription_id = created.json()["subscription_id"]

    subscriber_token = create_access_token({"sub": "subscriber", "role": "subscriber"})
    subscriber_headers = {"Authorization": f"Bearer {subscriber_token}"}

    assert (
        await async_client.post(
            "/api/v1/subscription",
            params={"plan": "premium", "user_id": 7002},
            headers=subscriber_headers,
        )
    ).status_code == 403
    retrieved = await async_client.get(
        "/api/v1/subscription/7001",
        headers=subscriber_headers,
    )
    assert retrieved.status_code == 403

    updated = await async_client.put(
        f"/api/v1/subscription/{subscription_id}",
        params={"status": "canceled"},
        headers=subscriber_headers,
    )
    assert updated.status_code == 403
