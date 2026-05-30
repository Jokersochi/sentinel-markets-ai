"""Subscription management endpoints."""

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import get_current_user
from app.db.session import get_db
from app.models.subscription import Subscription
from app.schemas.payments import SubscriptionResponse

router = APIRouter(tags=["subscription"])

db_dependency = Depends(get_db)
auth_dependency = Depends(get_current_user)


@router.post("/subscription", response_model=SubscriptionResponse)
async def create_subscription(
    plan: Literal["free", "starter", "premium"],
    user_id: int,
    db: AsyncSession = db_dependency,
    _current_user: dict[str, Any] = auth_dependency,
) -> SubscriptionResponse:
    """Create a new subscription."""
    subscription = Subscription(user_id=user_id, plan=plan)
    db.add(subscription)
    await db.commit()
    await db.refresh(subscription)
    return SubscriptionResponse(
        subscription_id=subscription.id,
        user_id=str(user_id),
        plan=subscription.plan,
        status=subscription.status,
    )


@router.get("/subscription/{user_id}", response_model=SubscriptionResponse)
async def get_subscription(
    user_id: int,
    db: AsyncSession = db_dependency,
    _current_user: dict[str, Any] = auth_dependency,
) -> SubscriptionResponse:
    """Get subscription for a user."""
    result = await db.execute(
        text("SELECT * FROM subscriptions WHERE user_id = :user_id"),
        {"user_id": user_id},
    )
    row = result.first()
    if not row:
        raise HTTPException(status_code=404, detail="Subscription not found")
    return SubscriptionResponse(
        subscription_id=row.id,
        user_id=str(row.user_id),
        plan=row.plan,
        status=row.status,
    )


@router.put("/subscription/{subscription_id}", response_model=SubscriptionResponse)
async def update_subscription(
    subscription_id: int,
    status: Literal["active", "canceled", "expired"],
    db: AsyncSession = db_dependency,
    _current_user: dict[str, Any] = auth_dependency,
) -> SubscriptionResponse:
    """Update subscription status."""
    result = await db.execute(
        text("SELECT * FROM subscriptions WHERE id = :subscription_id"),
        {"subscription_id": subscription_id},
    )
    row = result.first()
    if not row:
        raise HTTPException(status_code=404, detail="Subscription not found")
    await db.execute(
        text("UPDATE subscriptions SET status = :status WHERE id = :subscription_id"),
        {"status": status, "subscription_id": subscription_id},
    )
    await db.commit()
    return SubscriptionResponse(
        subscription_id=row.id,
        user_id=str(row.user_id),
        plan=row.plan,
        status=status,
    )
