"""Server-authoritative entitlement response schemas."""

from datetime import datetime

from app.schemas.base import BaseSchema


class EntitlementsResponse(BaseSchema):
    """Feature access derived from a bound authenticated subject."""

    plan: str
    features: list[str]
    status: str
    expires_at: datetime | None
    as_of: datetime
