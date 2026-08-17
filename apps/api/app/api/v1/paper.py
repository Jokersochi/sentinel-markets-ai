"""Read-only paper-trading runtime endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.schemas.paper import PaperLedgerResponse, PaperStatusResponse
from app.services.paper_ledger import PaperLedgerService
from app.services.paper_stats import PaperStatsService

router = APIRouter(prefix="/paper", tags=["paper"])

DatabaseSession = Annotated[AsyncSession, Depends(get_db)]
LedgerLimit = Annotated[int, Query(ge=1, le=100)]
BeforeSequence = Annotated[int | None, Query(gt=0)]


@router.get("/status", response_model=PaperStatusResponse)
async def paper_status(session: DatabaseSession) -> PaperStatusResponse:
    """Return current paper-only strategy state and the latest hourly run."""
    return await PaperStatsService().status(session)


@router.get("/ledger", response_model=PaperLedgerResponse)
async def paper_ledger(
    session: DatabaseSession,
    limit: LedgerLimit = 50,
    before_sequence: BeforeSequence = None,
) -> PaperLedgerResponse:
    """Return immutable paper-ledger events without reconstructing trading history."""
    return await PaperLedgerService().list_events(
        session,
        limit=limit,
        before_sequence=before_sequence,
    )
