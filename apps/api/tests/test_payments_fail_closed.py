"""Fail-closed payment boundary tests."""

from datetime import timedelta

from app.core.security import create_access_token
from app.models.subscription import Subscription
from app.models.user import User
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


def auth_headers(subject: str) -> dict[str, str]:
    token = create_access_token(
        {"sub": subject, "role": "subscriber"},
        timedelta(minutes=5),
    )
    return {"Authorization": f"Bearer {token}"}


async def test_payment_creation_requires_authentication(async_client: AsyncClient) -> None:
    response = await async_client.post(
        "/api/v1/payments/create",
        params={"plan": "premium", "amount": 100.0},
    )

    assert response.status_code == 401


async def test_payment_creation_fails_closed_without_fabricated_checkout(
    async_client: AsyncClient,
) -> None:
    response = await async_client.post(
        "/api/v1/payments/create",
        params={"plan": "premium", "amount": 100.0},
        headers=auth_headers("payment-user"),
    )

    assert response.status_code == 503
    body = response.json()
    assert body["error"]["code"] == "http_error"
    assert "disabled" in body["error"]["message"].lower()
    assert "payment_id" not in body
    assert "confirmation_url" not in body


async def test_payment_webhook_fails_closed_without_subscription_mutation(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    user = User(auth_subject="payment-user", is_active=True)
    db_session.add(user)
    await db_session.flush()
    subscription = Subscription(
        user_id=user.id,
        plan="premium",
        status="canceled",
    )
    db_session.add(subscription)
    await db_session.flush()

    response = await async_client.post(
        "/api/v1/payments/webhook",
        json={
            "event": "payment.succeeded",
            "object": {
                "status": "succeeded",
                "metadata": {"user_id": user.id, "plan": "premium"},
            },
        },
        headers={"X-Signature": "unverified-provider-signature"},
    )
    await db_session.refresh(subscription)

    assert response.status_code == 503
    assert subscription.status == "canceled"
