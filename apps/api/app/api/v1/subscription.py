"""Subscription management endpoints."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import get_current_owner, get_current_subject
from app.db.session import get_db
from app.models.subscription import Subscription
from app.schemas.entitlements import EntitlementsResponse
from app.schemas.payments import SubscriptionResponse
from app.services.entitlements import EntitlementsService

router = APIRouter(tags=["subscription"])

OwnerDependency = Annotated[dict[str, Any], Depends(get_current_owner)]
db_dependency = Depends(get_db)


@router.get("/entitlements", response_model=EntitlementsResponse)
async def get_entitlements(
    subject: Annotated[str, Depends(get_current_subject)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> EntitlementsResponse:
    """Return server-authoritative feature access for the authenticated subject."""
    return await EntitlementsService().resolve(db, subject=subject)


@router.post("/subscription", response_model=SubscriptionResponse)
async def create_subscription(
    plan: Literal["free", "starter", "premium"],
    user_id: int,
    _owner: OwnerDependency,
    db: AsyncSession = db_dependency,
) -> SubscriptionResponse:
    """Create a new subscription."""
    subscription = Subscription(user_id=user_id, plan=plan)
    db.add(subscription)
    await db.flush()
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
    _owner: OwnerDependency,
    db: AsyncSession = db_dependency,
) -> SubscriptionResponse:
    """Get subscription for a user."""
    result = await db.execute(select(Subscription).where(Subscription.user_id == user_id))
    subscription = result.scalars().first()
    if subscription is None:
        raise HTTPException(status_code=404, detail="Subscription not found")
    return SubscriptionResponse(
        subscription_id=subscription.id,
        user_id=str(subscription.user_id),
        plan=subscription.plan,
        status=subscription.status,
    )


@router.put("/subscription/{subscription_id}", response_model=SubscriptionResponse)
async def update_subscription(
    subscription_id: int,
    status: Literal["active", "canceled", "expired"],
    _owner: OwnerDependency,
    db: AsyncSession = db_dependency,
) -> SubscriptionResponse:
    """Update subscription status."""
    result = await db.execute(select(Subscription).where(Subscription.id == subscription_id))
    subscription = result.scalars().first()
    if subscription is None:
        raise HTTPException(status_code=404, detail="Subscription not found")
    await db.execute(
        update(Subscription).where(Subscription.id == subscription_id).values(status=status)
    )
    await db.flush()
    return SubscriptionResponse(
        subscription_id=subscription.id,
        user_id=str(subscription.user_id),
        plan=subscription.plan,
        status=status,
    )
