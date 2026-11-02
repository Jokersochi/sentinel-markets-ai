"""Read-only Trust Ledger endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import get_current_subject
from app.db.session import get_db
from app.schemas.analysis import TrustLedgerResponse
from app.services.analysis_execution import TrustLedgerService

router = APIRouter(prefix="/audit", tags=["audit"])

DatabaseSession = Annotated[AsyncSession, Depends(get_db)]
OwnerSubject = Annotated[str, Depends(get_current_subject)]
LedgerLimit = Annotated[int, Query(ge=1, le=100)]
BeforeId = Annotated[int | None, Query(gt=0)]


@router.get("/events", response_model=TrustLedgerResponse)
async def audit_events(
    owner_subject: OwnerSubject,
    db: DatabaseSession,
    limit: LedgerLimit = 50,
    before_id: BeforeId = None,
) -> TrustLedgerResponse:
    """Return integrity-checked analysis audit events owned by the current subject."""
    return await TrustLedgerService.list_events(
        db,
        owner_subject=owner_subject,
        limit=limit,
        before_id=before_id,
    )
