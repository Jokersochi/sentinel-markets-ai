"""Subscription management and entitlement endpoints."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.v1.auth import get_current_admin, get_current_subject
from app.db.session import get_db
from app.models.subscription import Subscription
from app.models.user import User
from app.schemas.entitlements import EntitlementsResponse
from app.services.entitlements import PAID_PLANS, EntitlementsService
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(tags=["subscription"])

DatabaseSession = Annotated[AsyncSession, Depends(get_db)]
CurrentSubject = Annotated[str, Depends(get_current_subject)]
AdminUser = Annotated[dict[str, Any], Depends(get_current_admin)]
ALLOWED_STATUSES = {"active", "canceled", "expired"}


@router.get("/entitlements", response_model=EntitlementsResponse)
async def get_entitlements(
    subject: CurrentSubject,
    db: DatabaseSession,
) -> EntitlementsResponse:
    """Return server-authoritative feature access for the authenticated subject."""
    return await EntitlementsService().resolve(db, subject=subject)


@router.post("/subscription")
async def create_subscription(
    plan: str,
    user_id: int,
    db: DatabaseSession,
    _admin: AdminUser,
) -> dict[str, Any]:
    """Create a subscription as an administrator."""
    normalized_plan = plan.strip().lower()
    if normalized_plan not in PAID_PLANS:
        raise HTTPException(status_code=400, detail="Unsupported subscription plan")

    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    subscription = Subscription(user_id=user_id, plan=normalized_plan)
    db.add(subscription)
    await db.commit()
    await db.refresh(subscription)
    return {"id": subscription.id, "plan": subscription.plan, "status": subscription.status}


@router.get("/subscription/{user_id}")
async def get_subscription(
    user_id: int,
    db: DatabaseSession,
    _admin: AdminUser,
) -> dict[str, Any]:
    """Return a user's latest subscription to an administrator."""
    subscription = await db.scalar(
        select(Subscription)
        .where(Subscription.user_id == user_id)
        .order_by(Subscription.id.desc())
    )
    if subscription is None:
        raise HTTPException(status_code=404, detail="Subscription not found")
    return {
        "id": subscription.id,
        "plan": subscription.plan,
        "status": subscription.status,
    }


@router.put("/subscription/{subscription_id}")
async def update_subscription(
    subscription_id: int,
    status_value: str,
    db: DatabaseSession,
    _admin: AdminUser,
) -> dict[str, Any]:
    """Update subscription status as an administrator."""
    normalized_status = status_value.strip().lower()
    if normalized_status not in ALLOWED_STATUSES:
        raise HTTPException(status_code=400, detail="Unsupported subscription status")

    subscription = await db.get(Subscription, subscription_id)
    if subscription is None:
        raise HTTPException(status_code=404, detail="Subscription not found")

    subscription.status = normalized_status
    await db.commit()
    return {
        "id": subscription.id,
        "status": subscription.status,
    }
