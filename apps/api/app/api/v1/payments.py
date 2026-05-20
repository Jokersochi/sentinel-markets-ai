"""YooKassa payment integration and webhook handling."""

import hashlib
import hmac
import json
import logging
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import get_db

logger = logging.getLogger(__name__)
router = APIRouter(tags=["payments"])

settings = get_settings()
db_dependency = Depends(get_db)


def verify_yookassa_signature(body: bytes, signature: str) -> bool:
    """Verify YooKassa webhook signature.

    Args:
        body: Raw request body bytes.
        signature: Signature header from YooKassa.

    Returns:
        True if signature is valid, False otherwise.
    """
    secret_key: str | None = getattr(settings, "yookassa_secret_key", None)
    if not secret_key:
        logger.warning("YOOKASSA_SECRET_KEY not configured")
        return False
    expected = hmac.new(
        secret_key.encode("utf-8"),
        body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


@router.post("/payments/webhook")
async def yookassa_webhook(
    request: Request,
    db: AsyncSession = db_dependency,
) -> dict[str, Any]:
    """Handle YooKassa payment webhook notifications.

    Verifies the signature and updates subscription status
    based on the payment event type.
    """
    body = await request.body()
    signature = request.headers.get("X-Signature", "")

    if not verify_yookassa_signature(body, signature):
        logger.warning("Invalid YooKassa webhook signature")
        raise HTTPException(status_code=400, detail="Invalid signature")

    try:
        payload = json.loads(body.decode("utf-8"))
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON") from None

    event_type = payload.get("event")
    payment_data = payload.get("object", {})
    status = payment_data.get("status")
    metadata = payment_data.get("metadata", {})
    user_id = metadata.get("user_id")

    if not user_id:
        logger.warning("Webhook missing user_id in metadata")
        return {"status": "ignored"}

    logger.info(f"Payment webhook: event={event_type}, status={status}, user_id={user_id}")

    if event_type == "payment.succeeded" and status == "succeeded":
        plan = metadata.get("plan", "premium")
        expires_at = datetime.utcnow() + timedelta(days=30)
        subscription = await db.execute(
            text("SELECT * FROM subscriptions WHERE user_id = :user_id"),
            {"user_id": user_id},
        )
        row = subscription.first()
        if row:
            await db.execute(
                text(
                    "UPDATE subscriptions SET status = :status, plan = :plan, "
                    "expires_at = :expires_at WHERE user_id = :user_id"
                ),
                {
                    "status": "active",
                    "plan": plan,
                    "expires_at": expires_at,
                    "user_id": user_id,
                },
            )
        else:
            await db.execute(
                text(
                    "INSERT INTO subscriptions (user_id, plan, status, expires_at) "
                    "VALUES (:user_id, :plan, 'active', :expires_at)"
                ),
                {"user_id": user_id, "plan": plan, "expires_at": expires_at},
            )
        await db.commit()
        logger.info(f"Subscription activated for user_id={user_id}")

    elif event_type in ("payment.canceled", "payment.failed"):
        await db.execute(
            text("UPDATE subscriptions SET status = 'canceled' WHERE user_id = :user_id"),
            {"user_id": user_id},
        )
        await db.commit()
        logger.info(f"Subscription canceled for user_id={user_id}")

    return {"status": "ok"}


@router.post("/payments/create")
async def create_payment(
    user_id: int,
    plan: str,
    amount: float,
    db: AsyncSession = db_dependency,
) -> dict[str, Any]:
    """Create a new YooKassa payment (placeholder for actual integration).

    In production, this would call YooKassa API to create a payment
    and return the confirmation URL.
    """
    shop_id = getattr(settings, "yookassa_shop_id", None)
    if not shop_id:
        raise HTTPException(status_code=500, detail="YooKassa not configured")

    payment_id = f"pay_{user_id}_{int(datetime.utcnow().timestamp())}"
    confirmation_url = f"https://yookassa.ru/checkout/confirm/{payment_id}"

    logger.info(f"Created payment {payment_id} for user_id={user_id}, plan={plan}")

    return {
        "payment_id": payment_id,
        "confirmation_url": confirmation_url,
        "status": "pending",
    }
