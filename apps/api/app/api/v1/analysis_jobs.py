"""Authenticated endpoint for persisted demo analysis jobs."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import get_current_subject
from app.db.session import get_db
from app.schemas.analysis_jobs import AnalysisJobCreateRequest, AnalysisJobResponse
from app.services.analysis_job_handler import (
    AnalysisJobConflict,
    AnalysisJobHandler,
    UnsupportedAnalysisAsset,
    UnsupportedAnalysisTimeframe,
)

router = APIRouter(tags=["analysis-jobs"])

OwnerSubject = Annotated[str, Depends(get_current_subject)]
DatabaseSession = Annotated[AsyncSession, Depends(get_db)]


@router.post("/analysis/jobs", response_model=AnalysisJobResponse)
async def submit_analysis_job(
    payload: AnalysisJobCreateRequest,
    request: Request,
    owner_subject: OwnerSubject,
    db: DatabaseSession,
    idempotency_key: Annotated[
        str,
        Header(alias="Idempotency-Key", min_length=8, max_length=128),
    ],
) -> AnalysisJobResponse:
    """Execute a fixture-only pipeline and persist all job outputs transactionally."""
    if not request.app.state.settings.demo_mode:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Analysis jobs are available only when DEMO_MODE is enabled",
        )
    if not idempotency_key.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Idempotency-Key must not be blank",
        )
    correlation_id = getattr(request.state, "correlation_id", None)
    if not isinstance(correlation_id, str) or not 1 <= len(correlation_id) <= 64:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="X-Correlation-ID must be between 1 and 64 characters",
        )

    try:
        execution = await AnalysisJobHandler().submit(
            db,
            owner_subject=owner_subject,
            correlation_id=correlation_id,
            symbol=payload.symbol,
            timeframe=payload.timeframe,
            idempotency_key=idempotency_key,
        )
    except UnsupportedAnalysisAsset as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unsupported demo symbol: {exc}",
        ) from exc
    except UnsupportedAnalysisTimeframe as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unsupported demo timeframe: {exc}",
        ) from exc
    except AnalysisJobConflict as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    job = execution.job
    if job.status == "completed":
        terminal_status: Literal["completed", "blocked"] = "completed"
    elif job.status == "blocked":
        terminal_status = "blocked"
    else:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Analysis job did not reach a terminal state",
        )
    return AnalysisJobResponse(
        job_id=job.id,
        request_id=job.request_id,
        correlation_id=job.correlation_id,
        status=terminal_status,
        mode="demo",
        report=execution.report,
        error_code=job.error_code,
    )
