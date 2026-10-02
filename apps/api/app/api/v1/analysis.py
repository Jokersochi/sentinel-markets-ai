"""Authenticated server-authoritative analysis endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sentinel_data.mock import UnknownSymbolError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import get_current_subject
from app.db.session import get_db
from app.schemas.analysis import AnalysisHistoryResponse, AnalysisRunResponse
from app.services.analysis_execution import (
    AnalysisExecutionService,
    AnalysisHistoryService,
    AnalysisInProgressError,
    IdempotencyConflictError,
)

router = APIRouter(prefix="/analysis", tags=["analysis"])

DatabaseSession = Annotated[AsyncSession, Depends(get_db)]
OwnerSubject = Annotated[str, Depends(get_current_subject)]
IdempotencyKey = Annotated[
    str,
    Header(alias="Idempotency-Key", min_length=8, max_length=128),
]
HistoryLimit = Annotated[int, Query(ge=1, le=100)]
BeforeId = Annotated[int | None, Query(gt=0)]


@router.post("/{symbol:path}", response_model=AnalysisRunResponse)
async def run_analysis(
    symbol: str,
    request: Request,
    idempotency_key: IdempotencyKey,
    owner_subject: OwnerSubject,
    db: DatabaseSession,
) -> AnalysisRunResponse:
    """Run one idempotent analysis and persist its report plus audit chain."""
    try:
        return await AnalysisExecutionService().execute(
            db,
            owner_subject=owner_subject,
            symbol=symbol,
            idempotency_key=idempotency_key,
            correlation_id=getattr(request.state, "correlation_id", None),
        )
    except UnknownSymbolError as exc:
        raise HTTPException(status_code=404, detail=f"Unknown symbol: {exc}") from exc
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except AnalysisInProgressError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/history", response_model=AnalysisHistoryResponse)
async def analysis_history(
    owner_subject: OwnerSubject,
    db: DatabaseSession,
    limit: HistoryLimit = 50,
    before_id: BeforeId = None,
) -> AnalysisHistoryResponse:
    """Return immutable completed reports owned by the authenticated subject."""
    return await AnalysisHistoryService.list_reports(
        db,
        owner_subject=owner_subject,
        limit=limit,
        before_id=before_id,
    )
