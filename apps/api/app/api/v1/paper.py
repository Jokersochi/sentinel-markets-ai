"""Read-only paper-trading runtime endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.schemas.paper import PaperStatusResponse
from app.services.paper_stats import PaperStatsService

router = APIRouter(prefix="/paper", tags=["paper"])


@router.get("/status", response_model=PaperStatusResponse)
async def paper_status(session: Annotated[AsyncSession, Depends(get_db)]) -> PaperStatusResponse:
    """Return current paper-only strategy state and the latest hourly run."""
    return await PaperStatsService().status(session)
