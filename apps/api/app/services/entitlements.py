"""Server-authoritative entitlement resolution."""

from datetime import UTC, datetime

from app.models.subscription import Subscription
from app.models.user import User
from app.schemas.entitlements import EntitlementsResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

FREE_FEATURES = ["brief", "analysis", "price", "paper_status"]
PAID_FEATURES = [*FREE_FEATURES, "watchlist", "paper_ledger"]
PAID_PLANS = {"premium", "pro", "founder", "business"}


class EntitlementsService:
    """Resolve feature access from verified subject to server persistence."""

    async def resolve(self, session: AsyncSession, *, subject: str) -> EntitlementsResponse:
        now = datetime.now(UTC)
        user = await session.scalar(
            select(User).where(
                User.auth_subject == subject,
                User.is_active.is_(True),
            )
        )
        if user is None:
            return _free_entitlements(now)

        subscription = await session.scalar(
            select(Subscription)
            .where(
                Subscription.user_id == user.id,
                Subscription.status == "active",
            )
            .order_by(Subscription.id.desc())
        )
        if subscription is None:
            return _free_entitlements(now)

        expires_at = _as_utc(subscription.expires_at)
        if expires_at is not None and expires_at <= now:
            return _free_entitlements(now)

        plan = subscription.plan.strip().lower()
        if plan not in PAID_PLANS:
            return _free_entitlements(now)

        return EntitlementsResponse(
            plan=plan,
            features=PAID_FEATURES,
            status="active",
            expires_at=expires_at,
            as_of=now,
        )


def _free_entitlements(now: datetime) -> EntitlementsResponse:
    return EntitlementsResponse(
        plan="free",
        features=FREE_FEATURES,
        status="active",
        expires_at=None,
        as_of=now,
    )


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
