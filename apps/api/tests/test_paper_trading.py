"""Risk, execution, FIFO, ledger and pilot contract tests."""

from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from app.api.v1.paper import router as paper_router
from app.api.v1.pilot import router as pilot_router
from app.core.config import Settings, get_settings
from app.core.security import create_access_token
from app.db.session import get_db
from app.models.paper import (
    LedgerEntry,
    PaperFill,
    PaperOrder,
    PilotDecision,
    PilotPostmortem,
    PilotRun,
)
from app.schemas.paper import PaperOrderCreate
from app.services.paper.execution import PaperTradingError, PaperTradingService
from app.services.paper.ledger import LedgerLine, append_transaction
from app.services.paper.quotes import QuoteSnapshot
from app.services.paper.risk import (
    OrderProjection,
    RiskLimits,
    RiskState,
    evaluate_order,
)
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

NOW = datetime(2026, 8, 12, 10, 0, tzinfo=UTC)


class StaticQuoteProvider:
    """Deterministic fresh quote source for atomic service tests."""

    def __init__(self, price: str = "100", source: str = "test-live") -> None:
        self.price = Decimal(price)
        self.source = source

    async def get_quote(self, symbol: str) -> QuoteSnapshot:
        return QuoteSnapshot(
            symbol=symbol,
            price_usd=self.price,
            source=self.source,
            market_at=NOW,
            received_at=NOW,
        )


class FailingQuoteProvider:
    """Provider failure must become an audited rejected order."""

    async def get_quote(self, symbol: str) -> QuoteSnapshot:
        raise RuntimeError(f"quote unavailable for {symbol}")


class SnapshotQuoteProvider:
    """Return an exact snapshot for quote-validation branch tests."""

    def __init__(self, quote: QuoteSnapshot) -> None:
        self.quote = quote

    async def get_quote(self, symbol: str) -> QuoteSnapshot:
        return self.quote


def _limits() -> RiskLimits:
    return RiskLimits(
        initial_capital_usd=Decimal("1000"),
        daily_stop_usd=Decimal("100"),
        max_drawdown_usd=Decimal("150"),
        max_position_percent=Decimal("20"),
        max_open_positions=3,
    )


def _state(**overrides: Any) -> RiskState:
    values: dict[str, Any] = {
        "cash_usd": Decimal("1000"),
        "equity_usd": Decimal("1000"),
        "daily_pnl_usd": Decimal("0"),
        "drawdown_usd": Decimal("0"),
        "current_position_quantity": Decimal("0"),
        "open_position_count": 0,
        "reconciliation_ok": True,
        "drawdown_kill_switch": False,
    }
    values.update(overrides)
    return RiskState(**values)


def _buy_projection(position: str = "200") -> OrderProjection:
    return OrderProjection(
        side="BUY",
        quantity=Decimal("1"),
        gross_usd=Decimal("100"),
        total_cash_required_usd=Decimal("100"),
        projected_position_usd=Decimal(position),
    )


def test_daily_stop_boundary_and_reduce_only() -> None:
    below = evaluate_order(
        limits=_limits(),
        state=_state(daily_pnl_usd=Decimal("-99.99")),
        projection=_buy_projection(),
    )
    at_limit = evaluate_order(
        limits=_limits(), state=_state(daily_pnl_usd=Decimal("-100")), projection=_buy_projection()
    )
    reduce_only = evaluate_order(
        limits=_limits(),
        state=_state(daily_pnl_usd=Decimal("-100"), current_position_quantity=Decimal("2")),
        projection=OrderProjection(
            side="SELL",
            quantity=Decimal("1"),
            gross_usd=Decimal("100"),
            total_cash_required_usd=Decimal("0"),
            projected_position_usd=Decimal("100"),
        ),
    )
    assert below.allowed is True
    assert (at_limit.allowed, at_limit.code) == (False, "DAILY_STOP")
    assert (reduce_only.allowed, reduce_only.code) == (True, "REDUCE_ONLY_ALLOWED")


def test_drawdown_position_and_open_position_boundaries() -> None:
    before_drawdown = evaluate_order(
        limits=_limits(), state=_state(drawdown_usd=Decimal("149.99")), projection=_buy_projection()
    )
    at_drawdown = evaluate_order(
        limits=_limits(), state=_state(drawdown_usd=Decimal("150")), projection=_buy_projection()
    )
    exact_position = evaluate_order(
        limits=_limits(), state=_state(), projection=_buy_projection("200")
    )
    above_position = evaluate_order(
        limits=_limits(), state=_state(), projection=_buy_projection("200.01")
    )
    fourth_position = evaluate_order(
        limits=_limits(), state=_state(open_position_count=3), projection=_buy_projection()
    )
    assert before_drawdown.allowed is True
    assert (at_drawdown.allowed, at_drawdown.code) == (False, "DRAWDOWN_KILL_SWITCH")
    assert exact_position.allowed is True
    assert (above_position.allowed, above_position.code) == (False, "POSITION_LIMIT")
    assert (fourth_position.allowed, fourth_position.code) == (False, "OPEN_POSITION_LIMIT")


def test_remaining_risk_rejection_branches() -> None:
    invalid_quantity = evaluate_order(
        limits=_limits(),
        state=_state(),
        projection=OrderProjection(
            side="BUY",
            quantity=Decimal("0"),
            gross_usd=Decimal("0"),
            total_cash_required_usd=Decimal("0"),
            projected_position_usd=Decimal("0"),
        ),
    )
    short = evaluate_order(
        limits=_limits(),
        state=_state(current_position_quantity=Decimal("1")),
        projection=OrderProjection(
            side="SELL",
            quantity=Decimal("2"),
            gross_usd=Decimal("200"),
            total_cash_required_usd=Decimal("0"),
            projected_position_usd=Decimal("0"),
        ),
    )
    reconciliation = evaluate_order(
        limits=_limits(), state=_state(reconciliation_ok=False), projection=_buy_projection()
    )
    insufficient_cash = evaluate_order(
        limits=_limits(),
        state=_state(cash_usd=Decimal("99")),
        projection=_buy_projection(),
    )

    assert (invalid_quantity.allowed, invalid_quantity.code) == (False, "INVALID_QUANTITY")
    assert (short.allowed, short.code) == (False, "SHORT_NOT_ALLOWED")
    assert (reconciliation.allowed, reconciliation.code) == (False, "RECONCILIATION_BLOCK")
    assert (insufficient_cash.allowed, insufficient_cash.code) == (False, "INSUFFICIENT_CASH")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "lines",
    [
        [LedgerLine("PAPER_CASH", debit_usd=Decimal("1"))],
        [LedgerLine("PAPER_CASH")],
    ],
)
async def test_ledger_rejects_unbalanced_or_zero_transactions(
    db_session: AsyncSession, lines: list[LedgerLine]
) -> None:
    with pytest.raises(ValueError, match="equal positive"):
        await append_transaction(
            db_session,
            account_id=1,
            transaction_id="INVALID",
            lines=lines,
            description="must not persist",
            created_at=NOW,
        )


@pytest.mark.asyncio
async def test_order_is_idempotent_and_reconciled(db_session: AsyncSession) -> None:
    settings = Settings(environment="test")
    service = PaperTradingService(db_session, settings, StaticQuoteProvider(), now=NOW)
    request = PaperOrderCreate(
        symbol="BTC",
        side="BUY",
        quantity=Decimal("1"),
        execution_mode="PAPER",
        idempotency_key="buy-btc-0001",
    )
    first = await service.execute_order("owner@localhost", request)
    second = await service.execute_order("owner@localhost", request)

    assert first.status == "FILLED"
    assert second.id == first.id
    assert await db_session.scalar(select(func.count(PaperOrder.id))) == 1
    assert await db_session.scalar(select(func.count(PaperFill.id))) == 1
    reconciliation = await service.latest_reconciliation("owner@localhost")
    assert reconciliation.ok is True
    assert reconciliation.expected_cash_usd == pytest.approx(899.7999)


@pytest.mark.asyncio
async def test_order_views_and_idempotency_conflict(db_session: AsyncSession) -> None:
    service = PaperTradingService(
        db_session, Settings(environment="test"), StaticQuoteProvider(), now=NOW
    )
    request = PaperOrderCreate(
        symbol="BTC",
        side="BUY",
        quantity=Decimal("1"),
        execution_mode="PAPER",
        idempotency_key="buy-btc-views",
    )
    await service.execute_order("owner@localhost", request)

    account = await service.account("owner@localhost")
    risk = await service.risk("owner@localhost")
    positions = await service.positions("owner@localhost")
    orders = await service.orders("owner@localhost")

    assert account.equity_usd == pytest.approx(999.7999)
    assert risk.real_trading_allowed is False
    assert len(positions) == 1
    assert positions[0].symbol == "BTC"
    assert len(orders) == 1
    with pytest.raises(PaperTradingError, match="another order") as conflict:
        await service.execute_order(
            "owner@localhost",
            request.model_copy(update={"quantity": Decimal("2")}),
        )
    assert conflict.value.status_code == 409


@pytest.mark.asyncio
async def test_unavailable_quote_is_rejected_and_audited(db_session: AsyncSession) -> None:
    service = PaperTradingService(
        db_session, Settings(environment="test"), FailingQuoteProvider(), now=NOW
    )
    result = await service.execute_order(
        "owner@localhost",
        PaperOrderCreate(
            symbol="BTC",
            side="BUY",
            quantity=Decimal("1"),
            execution_mode="PAPER",
            idempotency_key="quote-failure-1",
        ),
    )

    assert result.status == "REJECTED"
    assert result.rejection_code == "QUOTE_UNAVAILABLE"
    assert await db_session.scalar(select(func.count(PaperFill.id))) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "quote",
    [
        QuoteSnapshot("ETH", Decimal("100"), "test-live", NOW, NOW),
        QuoteSnapshot("BTC", Decimal("100"), "test-live", NOW - timedelta(minutes=2), NOW),
    ],
)
async def test_invalid_or_stale_quote_is_rejected(
    db_session: AsyncSession, quote: QuoteSnapshot
) -> None:
    service = PaperTradingService(
        db_session, Settings(environment="test"), SnapshotQuoteProvider(quote), now=NOW
    )
    result = await service.execute_order(
        "owner@localhost",
        PaperOrderCreate(
            symbol="BTC",
            side="BUY",
            quantity=Decimal("1"),
            execution_mode="PAPER",
            idempotency_key=f"invalid-quote-{quote.symbol}-{quote.market_at.minute}",
        ),
    )

    assert result.status == "REJECTED"
    assert result.rejection_code == "QUOTE_UNAVAILABLE"


@pytest.mark.asyncio
async def test_execution_risk_rejection_is_persisted(db_session: AsyncSession) -> None:
    service = PaperTradingService(
        db_session, Settings(environment="test"), StaticQuoteProvider("100"), now=NOW
    )
    result = await service.execute_order(
        "owner@localhost",
        PaperOrderCreate(
            symbol="BTC",
            side="BUY",
            quantity=Decimal("3"),
            execution_mode="PAPER",
            idempotency_key="position-limit-reject",
        ),
    )

    assert result.status == "REJECTED"
    assert result.rejection_code == "POSITION_LIMIT"


@pytest.mark.asyncio
async def test_fifo_statistics_and_double_entry_ledger(db_session: AsyncSession) -> None:
    settings = Settings(environment="test")
    buy_service = PaperTradingService(db_session, settings, StaticQuoteProvider("100"), now=NOW)
    await buy_service.execute_order(
        "owner@localhost",
        PaperOrderCreate(
            symbol="BTC",
            side="BUY",
            quantity=Decimal("1"),
            execution_mode="PAPER",
            idempotency_key="buy-btc-fifo",
        ),
    )
    sell_service = PaperTradingService(db_session, settings, StaticQuoteProvider("110"), now=NOW)
    sell = await sell_service.execute_order(
        "owner@localhost",
        PaperOrderCreate(
            symbol="BTC",
            side="SELL",
            quantity=Decimal("1"),
            execution_mode="PAPER",
            idempotency_key="sell-btc-fifo",
        ),
    )
    statistics = await sell_service.statistics("owner@localhost")
    entries = await sell_service.ledger("owner@localhost")

    assert sell.status == "FILLED"
    assert sell.realized_pnl_usd == pytest.approx(9.58001)
    assert statistics.closed_trades == 1
    assert statistics.wins == 1
    assert statistics.net_pnl_usd == pytest.approx(9.58001)
    for transaction_id in {entry.transaction_id for entry in entries}:
        lines = [entry for entry in entries if entry.transaction_id == transaction_id]
        assert sum((entry.debit_usd for entry in lines), Decimal()) == sum(
            (entry.credit_usd for entry in lines), Decimal()
        )


@pytest.mark.asyncio
async def test_fifo_loss_uses_balanced_realized_loss_ledger(db_session: AsyncSession) -> None:
    settings = Settings(environment="test")
    buy_service = PaperTradingService(db_session, settings, StaticQuoteProvider("100"), now=NOW)
    await buy_service.execute_order(
        "owner@localhost",
        PaperOrderCreate(
            symbol="ETH",
            side="BUY",
            quantity=Decimal("1"),
            execution_mode="PAPER",
            idempotency_key="buy-eth-loss",
        ),
    )
    sell_service = PaperTradingService(db_session, settings, StaticQuoteProvider("90"), now=NOW)
    sell = await sell_service.execute_order(
        "owner@localhost",
        PaperOrderCreate(
            symbol="ETH",
            side="SELL",
            quantity=Decimal("1"),
            execution_mode="PAPER",
            idempotency_key="sell-eth-loss",
        ),
    )
    entries = await sell_service.ledger("owner@localhost")

    assert sell.realized_pnl_usd is not None
    assert sell.realized_pnl_usd < 0
    assert any(entry.account_code == "REALIZED_LOSS" for entry in entries)
    reconciliation = await sell_service.latest_reconciliation("owner@localhost")
    assert reconciliation.ok is True


@pytest.mark.asyncio
async def test_zero_cost_round_trip_and_initial_reconciliation(db_session: AsyncSession) -> None:
    settings = Settings(
        environment="test", paper_commission_bps=Decimal("0"), paper_slippage_bps=Decimal("0")
    )
    service = PaperTradingService(db_session, settings, StaticQuoteProvider("100"), now=NOW)
    initial = await service.latest_reconciliation("owner@localhost")
    assert initial.ok is True

    await service.execute_order(
        "owner@localhost",
        PaperOrderCreate(
            symbol="SOL",
            side="BUY",
            quantity=Decimal("1"),
            execution_mode="PAPER",
            idempotency_key="buy-sol-zero-cost",
        ),
    )
    sell = await service.execute_order(
        "owner@localhost",
        PaperOrderCreate(
            symbol="SOL",
            side="SELL",
            quantity=Decimal("1"),
            execution_mode="PAPER",
            idempotency_key="sell-sol-zero-cost",
        ),
    )

    assert sell.realized_pnl_usd == 0
    assert (await service.latest_reconciliation("owner@localhost")).ok is True


@pytest.mark.asyncio
async def test_owner_subject_is_required(db_session: AsyncSession) -> None:
    service = PaperTradingService(db_session, Settings(environment="test"), StaticQuoteProvider())
    assert service._now().tzinfo is not None
    with pytest.raises(PaperTradingError) as missing_owner:
        await service.ensure_account("")
    assert missing_owner.value.code == "OWNER_SUB_REQUIRED"


@pytest.mark.asyncio
async def test_fill_and_ledger_are_rolled_back_together(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = PaperTradingService(
        db_session, Settings(environment="test"), StaticQuoteProvider(), now=NOW
    )
    await service.ensure_account("owner@localhost")
    await db_session.commit()

    async def fail_ledger(*args: Any, **kwargs: Any) -> list[LedgerEntry]:
        raise RuntimeError("simulated ledger failure")

    monkeypatch.setattr("app.services.paper.execution.append_transaction", fail_ledger)
    with pytest.raises(RuntimeError, match="ledger failure"):
        await service.execute_order(
            "owner@localhost",
            PaperOrderCreate(
                symbol="BTC",
                side="BUY",
                quantity=Decimal("1"),
                execution_mode="PAPER",
                idempotency_key="atomic-buy-1",
            ),
        )
    await db_session.rollback()
    assert await db_session.scalar(select(func.count(PaperOrder.id))) == 0
    assert await db_session.scalar(select(func.count(PaperFill.id))) == 0
    assert await db_session.scalar(select(func.count(LedgerEntry.id))) == 2


@pytest.mark.asyncio
async def test_owner_api_and_worker_pilot_contract(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PAPER_BACKUP_DIR", raising=False)
    settings = Settings(environment="test", pilot_internal_token="pilot-test-token")
    app = FastAPI()
    app.state.settings = settings
    app.include_router(paper_router, prefix="/api/v1")
    app.include_router(pilot_router, prefix="/api/v1")

    async def override_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_settings] = lambda: settings
    transport = ASGITransport(app=app)
    owner_token = create_access_token({"sub": settings.paper_owner_id, "role": "owner"})
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        risk = await client.get(
            "/api/v1/paper/risk", headers={"Authorization": f"Bearer {owner_token}"}
        )
        assert risk.status_code == 200
        assert risk.json()["profile"] == "PAPER_AGGRESSIVE_1000"
        assert risk.json()["initial_capital_usd"] == 1000.0
        assert risk.json()["real_trading_allowed"] is False

        body = {
            "execution_mode": "PAPER",
            "session_kind": "OBSERVATION_ONLY",
            "scheduled_for": None,
            "counts_toward_validation": True,
        }
        headers = {
            "Authorization": "Bearer pilot-test-token",
            "X-Sentinel-Actor": "PILOT_WORKER",
            "Idempotency-Key": "worker-20260812",
        }
        first = await client.post("/api/v1/pilot/run", json=body, headers=headers)
        second = await client.post("/api/v1/pilot/run", json=body, headers=headers)
        status = await client.get(
            "/api/v1/pilot", headers={"Authorization": f"Bearer {owner_token}"}
        )

    assert first.status_code == 200
    assert first.json()["status"] == "COMPLETED"
    assert second.json() == first.json()
    assert status.status_code == 200
    assert status.json()["runs"][0]["decision_action"] == "HOLD"
    assert status.json()["runs"][0]["decision_quality"] == "UNAVAILABLE"
    assert status.json()["runs"][0]["decision_analysis"]["paper_only"] is True
    assert await db_session.scalar(select(func.count(PilotRun.id))) == 1
    assert await db_session.scalar(select(func.count(PilotDecision.id))) == 1
    assert await db_session.scalar(select(func.count(PilotPostmortem.id))) == 1
    run = await db_session.scalar(select(PilotRun))
    assert run is not None
    assert run.counts_toward_validation is False
    decision = await db_session.scalar(select(PilotDecision))
    assert decision is not None
    assert decision.analysis_json["paper_only"] is True
