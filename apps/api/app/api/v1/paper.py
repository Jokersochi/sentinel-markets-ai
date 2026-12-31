"""Owner-only paper account, execution and audit endpoints."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import get_current_owner
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.paper import (
    LedgerEntryResponse,
    PaperAccountResponse,
    PaperLedgerResponse,
    PaperOrderCreate,
    PaperOrderResponse,
    PaperPositionResponse,
    PaperStatisticsResponse,
    PaperStatusResponse,
    ReconciliationResponse,
    RiskResponse,
)
from app.services.paper.execution import PaperTradingError, PaperTradingService
from app.services.paper.quotes import ConfiguredPaperQuoteProvider
from app.services.paper_ledger import PaperLedgerService
from app.services.paper_stats import PaperStatsService

router = APIRouter(prefix="/paper", tags=["paper"])
OwnerDependency = Annotated[dict[str, Any], Depends(get_current_owner)]
SessionDependency = Annotated[AsyncSession, Depends(get_db)]
SettingsDependency = Annotated[Settings, Depends(get_settings)]


def _owner_id(owner: dict[str, Any]) -> str:
    subject = owner.get("sub")
    if not isinstance(subject, str) or not subject:
        raise HTTPException(status_code=401, detail="Owner JWT subject is required")
    return subject


def _service(session: AsyncSession, settings: Settings) -> PaperTradingService:
    return PaperTradingService(session, settings, ConfiguredPaperQuoteProvider(settings))


@router.get("/account", response_model=PaperAccountResponse)
async def paper_account(
    owner: OwnerDependency,
    session: SessionDependency,
    settings: SettingsDependency,
) -> PaperAccountResponse:
    """Return the owner's virtual account valuation."""

    return await _service(session, settings).account(_owner_id(owner))


@router.get("/risk", response_model=RiskResponse)
async def paper_risk(
    owner: OwnerDependency,
    session: SessionDependency,
    settings: SettingsDependency,
) -> RiskResponse:
    """Return the effective server-side limits and stop state."""

    return await _service(session, settings).risk(_owner_id(owner))


@router.post("/orders", response_model=PaperOrderResponse, status_code=201)
async def create_paper_order(
    payload: PaperOrderCreate,
    owner: OwnerDependency,
    session: SessionDependency,
    settings: SettingsDependency,
) -> PaperOrderResponse:
    """Submit and immediately execute one PAPER order from a server quote."""

    try:
        return await _service(session, settings).execute_order(_owner_id(owner), payload)
    except PaperTradingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/orders", response_model=list[PaperOrderResponse])
async def list_paper_orders(
    owner: OwnerDependency,
    session: SessionDependency,
    settings: SettingsDependency,
) -> list[PaperOrderResponse]:
    """List virtual order history, including auditable rejections."""

    return await _service(session, settings).orders(_owner_id(owner))


@router.get("/positions", response_model=list[PaperPositionResponse])
async def paper_positions(
    owner: OwnerDependency,
    session: SessionDependency,
    settings: SettingsDependency,
) -> list[PaperPositionResponse]:
    """Return FIFO-derived open positions."""

    return await _service(session, settings).positions(_owner_id(owner))


@router.get("/statistics", response_model=PaperStatisticsResponse)
async def paper_statistics(
    owner: OwnerDependency,
    session: SessionDependency,
    settings: SettingsDependency,
) -> PaperStatisticsResponse:
    """Return fill-derived paper performance without demo values."""

    return await _service(session, settings).statistics(_owner_id(owner))


@router.get("/account/ledger", response_model=list[LedgerEntryResponse])
async def paper_account_ledger(
    owner: OwnerDependency,
    session: SessionDependency,
    settings: SettingsDependency,
) -> list[LedgerEntryResponse]:
    """Return immutable hash-chained ledger lines."""

    entries = await _service(session, settings).ledger(_owner_id(owner))
    return [
        LedgerEntryResponse(
            sequence=entry.sequence,
            transaction_id=entry.transaction_id,
            account_code=entry.account_code,
            debit_usd=float(entry.debit_usd),
            credit_usd=float(entry.credit_usd),
            previous_hash=entry.previous_hash,
            entry_hash=entry.entry_hash,
            description=entry.description,
            created_at=entry.created_at,
        )
        for entry in entries
    ]


@router.get("/reconciliation", response_model=ReconciliationResponse)
async def paper_reconciliation(
    owner: OwnerDependency,
    session: SessionDependency,
    settings: SettingsDependency,
) -> ReconciliationResponse:
    """Return the latest persisted accounting consistency check."""

    return await _service(session, settings).latest_reconciliation(_owner_id(owner))


DatabaseSession = Annotated[AsyncSession, Depends(get_db)]
LedgerLimit = Annotated[int, Query(ge=1, le=100)]
BeforeSequence = Annotated[int | None, Query(gt=0)]


@router.get("/status", response_model=PaperStatusResponse)
async def paper_status(session: DatabaseSession, _owner: OwnerDependency) -> PaperStatusResponse:
    """Return current paper-only strategy state and the latest hourly run."""
    return await PaperStatsService().status(session)


@router.get("/ledger", response_model=PaperLedgerResponse)
async def paper_ledger(
    session: DatabaseSession,
    _owner: OwnerDependency,
    limit: LedgerLimit = 50,
    before_sequence: BeforeSequence = None,
) -> PaperLedgerResponse:
    """Return immutable paper-ledger events without reconstructing trading history."""
    return await PaperLedgerService().list_events(
        session,
        limit=limit,
        before_sequence=before_sequence,
    )
