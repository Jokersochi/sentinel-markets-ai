"""Subscription authorization and subject-scoped entitlement tests."""

from datetime import UTC, datetime, timedelta

from app.core.security import create_access_token
from app.models.subscription import Subscription
from app.models.user import User
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


def auth_headers(subject: str, *, role: str = "subscriber") -> dict[str, str]:
    token = create_access_token(
        {"sub": subject, "role": role},
        timedelta(minutes=5),
    )
    return {"Authorization": f"Bearer {token}"}


async def test_entitlements_require_authentication(async_client: AsyncClient) -> None:
    response = await async_client.get("/api/v1/entitlements")

    assert response.status_code == 401


async def test_unbound_subject_fails_closed_to_free(async_client: AsyncClient) -> None:
    response = await async_client.get(
        "/api/v1/entitlements",
        headers=auth_headers("subject-unbound"),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["plan"] == "free"
    assert body["status"] == "active"
    assert body["expires_at"] is None
    assert "watchlist" not in body["features"]


async def test_bound_active_subscription_controls_entitlements(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    user = User(auth_subject="subject-paid", is_active=True)
    db_session.add(user)
    await db_session.flush()
    db_session.add(
        Subscription(
            user_id=user.id,
            plan="premium",
            status="active",
            expires_at=datetime.now(UTC) + timedelta(days=30),
        )
    )
    await db_session.flush()

    response = await async_client.get(
        "/api/v1/entitlements",
        headers=auth_headers("subject-paid"),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["plan"] == "premium"
    assert "watchlist" in body["features"]
    assert "paper_ledger" in body["features"]
    assert body["expires_at"] is not None


async def test_expired_subscription_fails_closed_to_free(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    user = User(auth_subject="subject-expired", is_active=True)
    db_session.add(user)
    await db_session.flush()
    db_session.add(
        Subscription(
            user_id=user.id,
            plan="premium",
            status="active",
            expires_at=datetime.now(UTC) - timedelta(minutes=1),
        )
    )
    await db_session.flush()

    response = await async_client.get(
        "/api/v1/entitlements",
        headers=auth_headers("subject-expired"),
    )

    assert response.status_code == 200
    assert response.json()["plan"] == "free"


async def test_subscription_management_rejects_non_admin(async_client: AsyncClient) -> None:
    headers = auth_headers("ordinary-user")

    create_response = await async_client.post(
        "/api/v1/subscription?plan=premium&user_id=1",
        headers=headers,
    )
    read_response = await async_client.get("/api/v1/subscription/1", headers=headers)
    update_response = await async_client.put(
        "/api/v1/subscription/1?status=active",
        headers=headers,
    )

    assert create_response.status_code == 403
    assert read_response.status_code == 403
    assert update_response.status_code == 403


async def test_owner_can_create_subscription_for_bound_user(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    user = User(auth_subject="subject-admin-created", is_active=True)
    db_session.add(user)
    await db_session.flush()

    created = await async_client.post(
        f"/api/v1/subscription?plan=premium&user_id={user.id}",
        headers=auth_headers("owner@localhost", role="owner"),
    )
    entitlement = await async_client.get(
        "/api/v1/entitlements",
        headers=auth_headers("subject-admin-created"),
    )

    assert created.status_code == 200
    assert created.json()["plan"] == "premium"
    assert entitlement.status_code == 200
    assert entitlement.json()["plan"] == "premium"
