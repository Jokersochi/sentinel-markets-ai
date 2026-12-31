"""Pilot worker intake and owner-visible validation progress."""

import hmac
import os
from asyncio import to_thread
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal, cast
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import get_current_owner
from app.core.config import Settings, get_settings
from app.core.security import decode_token
from app.db.session import get_db
from app.models.paper import (
    MarketMark,
    PilotDecision,
    PilotPostmortem,
    PilotRun,
)
from app.schemas.paper import (
    PilotRunCreate,
    PilotRunDetailResponse,
    PilotRunResponse,
    PilotStatusResponse,
)
from app.services.paper.execution import PaperTradingService
from app.services.paper.quotes import ConfiguredPaperQuoteProvider
from app.services.pilot_analysis import analyze_pilot_decision
from scripts.backup_postgres import create_backup

router = APIRouter(prefix="/pilot", tags=["pilot"])
MOSCOW = ZoneInfo("Europe/Moscow")
WINDOW_START = time(18, 30)
WINDOW_END = time(19, 10)


async def _pilot_actor(
    request: Request,
    authorization: str | None = Header(default=None),
    x_sentinel_actor: str | None = Header(default=None),
) -> tuple[Literal["OWNER", "PILOT_WORKER"], str]:
    settings: Settings = request.app.state.settings
    if authorization is None or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Not authenticated")
    token = authorization.removeprefix("Bearer ")
    if x_sentinel_actor == "PILOT_WORKER":
        expected = settings.pilot_internal_token
        if expected and hmac.compare_digest(token, expected):
            return "PILOT_WORKER", settings.paper_owner_id
        raise HTTPException(status_code=401, detail="Invalid pilot worker token")
    payload = decode_token(token, settings=settings)
    if payload is None:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    if payload.get("role") != "owner":
        raise HTTPException(status_code=403, detail="Owner access required")
    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject:
        raise HTTPException(status_code=401, detail="Owner JWT subject is required")
    if subject != settings.paper_owner_id:
        raise HTTPException(status_code=403, detail="Token does not belong to the configured owner")
    return "OWNER", subject


def _counts_toward_validation(
    *, actor: str, kind: str, scheduled_for: datetime | None, started_at: datetime
) -> bool:
    if actor != "PILOT_WORKER" or kind != "VALID_SCHEDULED" or scheduled_for is None:
        return False
    scheduled_local = _aware_utc(scheduled_for).astimezone(MOSCOW)
    started_local = started_at.astimezone(MOSCOW)
    return (
        scheduled_local.weekday() < 5
        and scheduled_local.date() == started_local.date()
        and WINDOW_START <= scheduled_local.time().replace(tzinfo=None) <= WINDOW_END
        and WINDOW_START <= started_local.time().replace(tzinfo=None) <= WINDOW_END
    )


@router.post("/run", response_model=PilotRunResponse)
async def create_pilot_run(
    payload: PilotRunCreate,
    actor_context: Annotated[tuple[Literal["OWNER", "PILOT_WORKER"], str], Depends(_pilot_actor)],
    session: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> PilotRunResponse:
    """Idempotently record a worker attempt; the server owns validation semantics."""

    if idempotency_key is None or not 8 <= len(idempotency_key) <= 100:
        raise HTTPException(status_code=422, detail="A valid Idempotency-Key is required")
    actor, owner_id = actor_context
    paper_service = PaperTradingService(session, settings, ConfiguredPaperQuoteProvider(settings))
    account, _ = await paper_service.ensure_account(owner_id)
    existing = await session.scalar(
        select(PilotRun).where(
            PilotRun.account_id == account.id, PilotRun.session_key == idempotency_key
        )
    )
    if existing is not None and existing.status != "STARTED":
        return PilotRunResponse(run_id=str(existing.id), status=existing.status)  # type: ignore[arg-type]

    started_at = datetime.now(UTC)
    kind = payload.session_kind if actor == "PILOT_WORKER" else "MANUAL_TEST"
    scheduled_for = payload.scheduled_for if actor == "PILOT_WORKER" else None
    counts = _counts_toward_validation(
        actor=actor,
        kind=kind,
        scheduled_for=scheduled_for,
        started_at=started_at,
    )
    if existing is None:
        run = PilotRun(
            account_id=account.id,
            session_key=idempotency_key,
            kind=kind,
            status="STARTED",
            counts_toward_validation=counts,
            scheduled_for=scheduled_for,
            started_at=started_at,
        )
        session.add(run)
        await session.flush()
    else:
        run = existing

    reconciliation = await paper_service.reconcile(owner_id, account=account)
    completed_at = datetime.now(UTC)
    risk_state = await paper_service.risk(owner_id)
    positions = await paper_service.positions(owner_id)
    analysis = analyze_pilot_decision(
        symbol="PILOT",
        quote=None,
        quote_observed_at=None,
        headlines=None,
        news_observed_at=None,
        macro_snapshot=None,
        macro_observed_at=None,
        reconciliation_ok=reconciliation.ok,
        daily_stop_active=risk_state.daily_stop_active,
        drawdown_kill_switch=risk_state.drawdown_kill_switch,
        has_open_position=bool(positions),
        risk_observed_at=completed_at,
        now=completed_at,
    )
    run.completed_at = completed_at
    decision = await session.scalar(select(PilotDecision).where(PilotDecision.run_id == run.id))
    if decision is None:
        session.add(
            PilotDecision(
                run_id=run.id,
                account_id=account.id,
                action=analysis.action,
                signal_quality=analysis.quality,
                reason=analysis.reason,
                analysis_json=analysis.analysis_json,
                created_at=completed_at,
            )
        )
    postmortem = await session.scalar(
        select(PilotPostmortem).where(PilotPostmortem.run_id == run.id)
    )
    if postmortem is None:
        session.add(
            PilotPostmortem(
                run_id=run.id,
                account_id=account.id,
                reconciliation_ok=reconciliation.ok,
                summary=(
                    "Operational HOLD completed; reconciliation passed"
                    if reconciliation.ok
                    else "Operational HOLD failed reconciliation"
                ),
                created_at=completed_at,
            )
        )
    if reconciliation.ok:
        run.status = "COMPLETED"
        if run.counts_toward_validation:
            fresh_mark_count = await session.scalar(
                select(func.count(MarketMark.id)).where(
                    MarketMark.account_id == account.id,
                    MarketMark.market_at >= started_at - timedelta(seconds=60),
                    ~MarketMark.source.in_(("demo", "mock")),
                )
            )
            if not fresh_mark_count:
                run.kind = "OBSERVATION_ONLY"
                run.counts_toward_validation = False
    else:
        run.status = "FAILED"
        run.counts_toward_validation = False
        run.error = "Paper reconciliation failed"
    await session.flush()
    await session.commit()
    backup_dir = os.getenv("PAPER_BACKUP_DIR")
    if run.status == "COMPLETED" and backup_dir:
        try:
            await to_thread(
                create_backup,
                database_url=settings.database_url,
                backup_dir=Path(backup_dir),
                now=completed_at,
            )
        except Exception as exc:
            run.status = "FAILED"
            run.counts_toward_validation = False
            run.error = f"Verified backup failed: {type(exc).__name__}"
            await session.commit()
    return PilotRunResponse(run_id=str(run.id), status=run.status)  # type: ignore[arg-type]


@router.get("", response_model=PilotStatusResponse)
async def pilot_status(
    owner: Annotated[dict[str, Any], Depends(get_current_owner)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> PilotStatusResponse:
    """Return progress based only on completed, server-validated sessions."""

    subject = owner.get("sub")
    if not isinstance(subject, str) or not subject:
        raise HTTPException(status_code=401, detail="Owner JWT subject is required")
    from app.models.paper import PaperAccount

    account = await session.scalar(select(PaperAccount).where(PaperAccount.owner_id == subject))
    if account is None:
        return PilotStatusResponse(valid_sessions=0, total_attempts=0, runs=[])
    runs = list(
        (
            await session.execute(
                select(PilotRun)
                .where(PilotRun.account_id == account.id)
                .order_by(PilotRun.started_at.desc(), PilotRun.id.desc())
                .limit(100)
            )
        ).scalars()
    )
    run_ids = [run.id for run in runs]
    decisions = {
        decision.run_id: decision
        for decision in (
            await session.execute(select(PilotDecision).where(PilotDecision.run_id.in_(run_ids)))
        ).scalars()
    }
    postmortems = {
        postmortem.run_id: postmortem
        for postmortem in (
            await session.execute(
                select(PilotPostmortem).where(PilotPostmortem.run_id.in_(run_ids))
            )
        ).scalars()
    }
    valid = await session.scalar(
        select(func.count(PilotRun.id)).where(
            PilotRun.account_id == account.id,
            PilotRun.status == "COMPLETED",
            PilotRun.counts_toward_validation.is_(True),
        )
    )
    return PilotStatusResponse(
        valid_sessions=int(valid or 0),
        total_attempts=len(runs),
        runs=[
            PilotRunDetailResponse(
                run_id=str(run.id),
                session_key=run.session_key,
                kind=run.kind,  # type: ignore[arg-type]
                status=run.status,  # type: ignore[arg-type]
                counts_toward_validation=run.counts_toward_validation,
                scheduled_for=run.scheduled_for,
                started_at=run.started_at,
                completed_at=run.completed_at,
                error=run.error,
                decision_action=(decisions[run.id].action if run.id in decisions else None),  # type: ignore[arg-type]
                decision_quality=(
                    cast(
                        Literal["A", "B", "C", "UNAVAILABLE"],
                        decisions[run.id].signal_quality,
                    )
                    if run.id in decisions
                    else None
                ),
                decision_reason=decisions[run.id].reason if run.id in decisions else None,
                decision_analysis=(
                    decisions[run.id].analysis_json if run.id in decisions else None
                ),
                postmortem_summary=(postmortems[run.id].summary if run.id in postmortems else None),
            )
            for run in runs
        ],
    )


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
