"""Atomic server-side paper execution and valuation service."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.core.config import Settings
from app.models.paper import (
    EquitySnapshot,
    LedgerEntry,
    MarketMark,
    PaperAccount,
    PaperFill,
    PaperOrder,
    PositionLot,
    ReconciliationResult,
    RiskDecision,
    RiskProfile,
)
from app.schemas.paper import (
    PaperAccountResponse,
    PaperOrderCreate,
    PaperOrderResponse,
    PaperPositionResponse,
    PaperStatisticsResponse,
    ReconciliationResponse,
    RiskResponse,
)
from app.services.paper.ledger import GENESIS_HASH, LedgerLine, append_transaction, entry_digest
from app.services.paper.money import TEN_THOUSAND, ZERO, money, quantity
from app.services.paper.quotes import PaperQuoteProvider, QuoteSnapshot
from app.services.paper.risk import (
    OrderProjection,
    RiskLimits,
    RiskState,
    evaluate_order,
)
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

MOSCOW = ZoneInfo("Europe/Moscow")
MAX_QUOTE_AGE = timedelta(seconds=60)


class PaperTradingError(Exception):
    """Expected domain error safe to return through the API."""

    def __init__(self, code: str, message: str, status_code: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class Valuation:
    cash_usd: Decimal
    market_value_usd: Decimal
    equity_usd: Decimal


@dataclass(frozen=True)
class PositionState:
    symbol: str
    quantity: Decimal
    cost_basis_usd: Decimal
    market_price_usd: Decimal


class PaperTradingService:
    """Own paper accounts and execute virtual orders in the caller transaction."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        quote_provider: PaperQuoteProvider,
        *,
        now: datetime | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._quote_provider = quote_provider
        self._fixed_now = now

    def _now(self) -> datetime:
        return self._fixed_now or datetime.now(UTC)

    async def _initialization_lock(self, key: str) -> None:
        """Serialize first-time creation until the caller commits or rolls back."""
        if self._session.get_bind().dialect.name == "postgresql":
            await self._session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": key},
            )

    async def _existing_account(self, owner_id: str) -> tuple[PaperAccount, RiskProfile] | None:
        existing = await self._session.scalar(
            select(PaperAccount).where(PaperAccount.owner_id == owner_id)
        )
        if existing is None:
            return None
        profile = await self._session.get(RiskProfile, existing.risk_profile_id)
        if profile is None:
            raise PaperTradingError("PROFILE_MISSING", "Paper risk profile is missing", 500)
        return existing, profile

    async def ensure_account(self, owner_id: str) -> tuple[PaperAccount, RiskProfile]:
        """Return an owner account, creating the configured profile/account once."""

        if not owner_id:
            raise PaperTradingError("OWNER_SUB_REQUIRED", "Owner JWT subject is required", 401)
        existing = await self._existing_account(owner_id)
        if existing is not None:
            return existing

        # Lock owners before profiles so different owners can safely share a new profile.
        await self._initialization_lock(f"sentinel:paper:account:{owner_id}")
        existing = await self._existing_account(owner_id)
        if existing is not None:
            return existing

        await self._initialization_lock(f"sentinel:paper:profile:{self._settings.paper_profile}:1")

        now = self._now()
        profile = await self._session.scalar(
            select(RiskProfile).where(
                RiskProfile.name == self._settings.paper_profile,
                RiskProfile.version == 1,
            )
        )
        if profile is None:
            profile = RiskProfile(
                name=self._settings.paper_profile,
                version=1,
                initial_capital_usd=money(self._settings.paper_initial_capital_usd),
                daily_stop_usd=money(self._settings.paper_daily_stop_usd),
                max_drawdown_usd=money(self._settings.paper_max_drawdown_usd),
                max_position_percent=self._settings.paper_max_position_percent,
                max_open_positions=self._settings.paper_max_open_positions,
                commission_bps=self._settings.paper_commission_bps,
                slippage_bps=self._settings.paper_slippage_bps,
                allow_short=False,
                allow_leverage=False,
                created_at=now,
            )
            self._session.add(profile)
            await self._session.flush()
        self._assert_config_matches_profile(profile)

        capital = money(profile.initial_capital_usd)
        account = PaperAccount(
            owner_id=owner_id,
            risk_profile_id=profile.id,
            execution_venue="PAPER",
            cash_usd=capital,
            high_water_equity_usd=capital,
            drawdown_kill_switch=False,
            created_at=now,
            updated_at=now,
        )
        self._session.add(account)
        await self._session.flush()
        await append_transaction(
            self._session,
            account_id=account.id,
            transaction_id=f"FUNDING:{account.id}",
            lines=[
                LedgerLine("PAPER_CASH", debit_usd=capital),
                LedgerLine("PAPER_CAPITAL", credit_usd=capital),
            ],
            description="Initial virtual capital",
            created_at=now,
        )
        self._session.add(
            EquitySnapshot(
                account_id=account.id,
                cash_usd=capital,
                market_value_usd=ZERO,
                equity_usd=capital,
                reason="ACCOUNT_CREATED",
                captured_at=now,
            )
        )
        await self._session.flush()
        return account, profile

    def _assert_config_matches_profile(self, profile: RiskProfile) -> None:
        configured = (
            money(self._settings.paper_initial_capital_usd),
            money(self._settings.paper_daily_stop_usd),
            money(self._settings.paper_max_drawdown_usd),
            self._settings.paper_max_position_percent,
            self._settings.paper_max_open_positions,
        )
        persisted = (
            money(profile.initial_capital_usd),
            money(profile.daily_stop_usd),
            money(profile.max_drawdown_usd),
            profile.max_position_percent,
            profile.max_open_positions,
        )
        if configured != persisted:
            raise PaperTradingError(
                "PROFILE_VERSION_CONFLICT",
                "Configured risk limits differ from persisted profile version",
                500,
            )

    async def execute_order(self, owner_id: str, request: PaperOrderCreate) -> PaperOrderResponse:
        """Fetch a server quote and atomically persist decision, fill, FIFO and ledger."""

        account, profile = await self.ensure_account(owner_id)
        locked_account = await self._session.scalar(
            select(PaperAccount).where(PaperAccount.id == account.id).with_for_update()
        )
        if locked_account is None:
            raise PaperTradingError("ACCOUNT_MISSING", "Paper account is missing", 500)
        account = locked_account
        duplicate = await self._session.scalar(
            select(PaperOrder).where(
                PaperOrder.account_id == account.id,
                PaperOrder.idempotency_key == request.idempotency_key,
            )
        )
        if duplicate is not None:
            if (
                duplicate.symbol != request.symbol
                or duplicate.side != request.side
                or quantity(duplicate.quantity) != quantity(request.quantity)
            ):
                raise PaperTradingError(
                    "IDEMPOTENCY_CONFLICT", "Idempotency key was used for another order", 409
                )
            return await self._order_response(duplicate)

        now = self._now()
        order = PaperOrder(
            account_id=account.id,
            execution_venue="PAPER",
            idempotency_key=request.idempotency_key,
            symbol=request.symbol,
            side=request.side,
            quantity=quantity(request.quantity),
            status="PENDING",
            requested_at=now,
        )
        self._session.add(order)
        await self._session.flush()

        try:
            quote = await self._quote_provider.get_quote(request.symbol)
            self._validate_quote(request.symbol, quote, now)
        except Exception:
            await self._reject_order(
                account, order, "QUOTE_UNAVAILABLE", "Fresh server quote is unavailable", now
            )
            return await self._order_response(order)

        await self._upsert_mark(account.id, quote)
        valuation = await self._valuation(account)
        daily_pnl = await self._daily_pnl(account, valuation, now)
        drawdown = money(max(account.high_water_equity_usd - valuation.equity_usd, ZERO))
        if drawdown >= profile.max_drawdown_usd and not account.drawdown_kill_switch:
            account.drawdown_kill_switch = True
            account.kill_switch_reason = "Maximum paper drawdown reached"
            account.updated_at = now
        latest_reconciliation = await self._latest_reconciliation(account.id)
        reconciliation_ok = latest_reconciliation.ok if latest_reconciliation else True
        position_quantity, open_count = await self._position_risk_state(account.id, request.symbol)

        slip_rate = profile.slippage_bps / TEN_THOUSAND
        execution_price = money(
            quote.price_usd * (Decimal("1") + slip_rate)
            if request.side == "BUY"
            else quote.price_usd * (Decimal("1") - slip_rate)
        )
        gross = money(execution_price * request.quantity)
        commission = money(gross * profile.commission_bps / TEN_THOUSAND)
        total_cash = money(gross + commission) if request.side == "BUY" else ZERO
        projected_position = money(
            (position_quantity + request.quantity) * execution_price
            if request.side == "BUY"
            else max(position_quantity - request.quantity, ZERO) * execution_price
        )
        outcome = evaluate_order(
            limits=self._limits(profile),
            state=RiskState(
                cash_usd=account.cash_usd,
                equity_usd=valuation.equity_usd,
                daily_pnl_usd=daily_pnl,
                drawdown_usd=drawdown,
                current_position_quantity=position_quantity,
                open_position_count=open_count,
                reconciliation_ok=reconciliation_ok,
                drawdown_kill_switch=account.drawdown_kill_switch,
            ),
            projection=OrderProjection(
                side=request.side,
                quantity=request.quantity,
                gross_usd=gross,
                total_cash_required_usd=total_cash,
                projected_position_usd=projected_position,
            ),
        )
        self._session.add(
            RiskDecision(
                account_id=account.id,
                order_id=order.id,
                allowed=outcome.allowed,
                code=outcome.code,
                reason=outcome.reason,
                equity_usd=valuation.equity_usd,
                daily_pnl_usd=daily_pnl,
                drawdown_usd=drawdown,
                projected_position_usd=projected_position,
                decided_at=now,
            )
        )
        if not outcome.allowed:
            await self._cancel_pending_orders_if_stopped(account, profile, daily_pnl, drawdown)
            await self._reject_order(account, order, outcome.code, outcome.reason, now)
            return await self._order_response(order)

        realized_pnl = ZERO
        cost_basis = ZERO
        if request.side == "BUY":
            account.cash_usd = money(account.cash_usd - gross - commission)
        else:
            cost_basis = await self._consume_fifo(account.id, request.symbol, request.quantity, now)
            account.cash_usd = money(account.cash_usd + gross - commission)
            realized_pnl = money(gross - commission - cost_basis)

        slippage = money(abs(execution_price - quote.price_usd) * request.quantity)
        fill = PaperFill(
            order_id=order.id,
            account_id=account.id,
            symbol=request.symbol,
            side=request.side,
            quantity=quantity(request.quantity),
            market_price_usd=money(quote.price_usd),
            execution_price_usd=execution_price,
            gross_usd=gross,
            commission_usd=commission,
            slippage_usd=slippage,
            realized_pnl_usd=realized_pnl,
            quote_source=quote.source,
            quote_as_of=quote.market_at,
            filled_at=now,
        )
        self._session.add(fill)
        await self._session.flush()
        if request.side == "BUY":
            unit_cost = money((gross + commission) / request.quantity)
            self._session.add(
                PositionLot(
                    account_id=account.id,
                    symbol=request.symbol,
                    source_fill_id=fill.id,
                    opened_quantity=quantity(request.quantity),
                    remaining_quantity=quantity(request.quantity),
                    unit_cost_usd=unit_cost,
                    opened_at=now,
                )
            )
        await self._append_fill_ledger(
            account=account,
            order=order,
            gross=gross,
            commission=commission,
            cost_basis=cost_basis,
            now=now,
        )
        order.status = "FILLED"
        order.completed_at = now
        account.updated_at = now
        await self._session.flush()
        post_valuation = await self._valuation(account)
        if post_valuation.equity_usd > account.high_water_equity_usd:
            account.high_water_equity_usd = post_valuation.equity_usd
        self._session.add(
            EquitySnapshot(
                account_id=account.id,
                cash_usd=post_valuation.cash_usd,
                market_value_usd=post_valuation.market_value_usd,
                equity_usd=post_valuation.equity_usd,
                reason=f"ORDER_{order.id}_FILLED",
                captured_at=now,
            )
        )
        await self.reconcile(owner_id, account=account)
        await self._session.flush()
        return await self._order_response(order)

    def _validate_quote(self, symbol: str, quote: QuoteSnapshot, now: datetime) -> None:
        market_at = _as_utc(quote.market_at)
        if quote.symbol.upper() != symbol.upper() or quote.price_usd <= ZERO:
            raise ValueError("Invalid quote")
        if market_at > now + timedelta(seconds=5) or now - market_at > MAX_QUOTE_AGE:
            raise ValueError("Stale quote")

    async def _reject_order(
        self,
        account: PaperAccount,
        order: PaperOrder,
        code: str,
        reason: str,
        now: datetime,
    ) -> None:
        order.status = "REJECTED"
        order.rejection_code = code
        order.rejection_reason = reason
        order.completed_at = now
        account.updated_at = now
        await self._session.flush()

    async def _upsert_mark(self, account_id: int, quote: QuoteSnapshot) -> None:
        mark = await self._session.scalar(
            select(MarketMark).where(
                MarketMark.account_id == account_id, MarketMark.symbol == quote.symbol
            )
        )
        if mark is None:
            self._session.add(
                MarketMark(
                    account_id=account_id,
                    symbol=quote.symbol,
                    price_usd=money(quote.price_usd),
                    source=quote.source,
                    market_at=quote.market_at,
                    received_at=quote.received_at,
                )
            )
        else:
            mark.price_usd = money(quote.price_usd)
            mark.source = quote.source
            mark.market_at = quote.market_at
            mark.received_at = quote.received_at
        await self._session.flush()

    async def _position_risk_state(self, account_id: int, symbol: str) -> tuple[Decimal, int]:
        current = await self._session.scalar(
            select(func.coalesce(func.sum(PositionLot.remaining_quantity), 0)).where(
                PositionLot.account_id == account_id,
                PositionLot.symbol == symbol,
                PositionLot.remaining_quantity > 0,
            )
        )
        open_symbols = await self._session.scalar(
            select(func.count(func.distinct(PositionLot.symbol))).where(
                PositionLot.account_id == account_id, PositionLot.remaining_quantity > 0
            )
        )
        return quantity(Decimal(current or 0)), int(open_symbols or 0)

    async def _consume_fifo(
        self, account_id: int, symbol: str, sell_quantity: Decimal, now: datetime
    ) -> Decimal:
        lots = (
            await self._session.execute(
                select(PositionLot)
                .where(
                    PositionLot.account_id == account_id,
                    PositionLot.symbol == symbol,
                    PositionLot.remaining_quantity > 0,
                )
                .order_by(PositionLot.opened_at, PositionLot.id)
                .with_for_update()
            )
        ).scalars()
        remaining = quantity(sell_quantity)
        cost_basis = ZERO
        for lot in lots:
            consumed = min(lot.remaining_quantity, remaining)
            cost_basis = money(cost_basis + consumed * lot.unit_cost_usd)
            lot.remaining_quantity = quantity(lot.remaining_quantity - consumed)
            if lot.remaining_quantity == ZERO:
                lot.closed_at = now
            remaining = quantity(remaining - consumed)
            if remaining == ZERO:
                break
        if remaining != ZERO:
            raise PaperTradingError("SHORT_NOT_ALLOWED", "Sell exceeds the open long position")
        return cost_basis

    async def _append_fill_ledger(
        self,
        *,
        account: PaperAccount,
        order: PaperOrder,
        gross: Decimal,
        commission: Decimal,
        cost_basis: Decimal,
        now: datetime,
    ) -> None:
        if order.side == "BUY":
            lines = [LedgerLine("PAPER_POSITION", debit_usd=gross)]
            if commission > ZERO:
                lines.append(LedgerLine("COMMISSION_EXPENSE", debit_usd=commission))
            lines.append(LedgerLine("PAPER_CASH", credit_usd=money(gross + commission)))
        else:
            net = money(gross - commission)
            lines = [LedgerLine("PAPER_CASH", debit_usd=net)]
            if commission > ZERO:
                lines.append(LedgerLine("COMMISSION_EXPENSE", debit_usd=commission))
            if gross >= cost_basis:
                lines.append(LedgerLine("PAPER_POSITION", credit_usd=cost_basis))
                gain = money(gross - cost_basis)
                if gain > ZERO:
                    lines.append(LedgerLine("REALIZED_GAIN", credit_usd=gain))
            else:
                loss = money(cost_basis - gross)
                lines.extend(
                    [
                        LedgerLine("REALIZED_LOSS", debit_usd=loss),
                        LedgerLine("PAPER_POSITION", credit_usd=cost_basis),
                    ]
                )
        await append_transaction(
            self._session,
            account_id=account.id,
            transaction_id=f"ORDER:{order.id}",
            lines=lines,
            description=f"{order.side} {order.quantity} {order.symbol}",
            created_at=now,
        )

    async def _cancel_pending_orders_if_stopped(
        self,
        account: PaperAccount,
        profile: RiskProfile,
        daily_pnl: Decimal,
        drawdown: Decimal,
    ) -> None:
        if daily_pnl > -profile.daily_stop_usd and drawdown < profile.max_drawdown_usd:
            return
        await self._session.execute(
            update(PaperOrder)
            .where(
                PaperOrder.account_id == account.id,
                PaperOrder.status == "PENDING",
            )
            .values(
                status="CANCELLED",
                rejection_code="RISK_STOP",
                rejection_reason="Cancelled by server-side paper risk stop",
                completed_at=self._now(),
            )
        )

    async def _daily_pnl(
        self, account: PaperAccount, valuation: Valuation, now: datetime
    ) -> Decimal:
        local_now = now.astimezone(MOSCOW)
        local_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        start_utc = local_start.astimezone(UTC)
        opening = await self._session.scalar(
            select(EquitySnapshot)
            .where(
                EquitySnapshot.account_id == account.id,
                EquitySnapshot.captured_at >= start_utc,
                EquitySnapshot.captured_at <= now,
            )
            .order_by(EquitySnapshot.captured_at, EquitySnapshot.id)
            .limit(1)
        )
        if opening is None:
            opening = EquitySnapshot(
                account_id=account.id,
                cash_usd=valuation.cash_usd,
                market_value_usd=valuation.market_value_usd,
                equity_usd=valuation.equity_usd,
                reason="MOSCOW_DAY_OPEN",
                captured_at=now,
            )
            self._session.add(opening)
            await self._session.flush()
        return money(valuation.equity_usd - opening.equity_usd)

    async def _positions(self, account: PaperAccount) -> list[PositionState]:
        rows = (
            await self._session.execute(
                select(
                    PositionLot.symbol,
                    func.sum(PositionLot.remaining_quantity),
                    func.sum(PositionLot.remaining_quantity * PositionLot.unit_cost_usd),
                    MarketMark.price_usd,
                )
                .join(
                    MarketMark,
                    (MarketMark.account_id == PositionLot.account_id)
                    & (MarketMark.symbol == PositionLot.symbol),
                )
                .where(
                    PositionLot.account_id == account.id,
                    PositionLot.remaining_quantity > 0,
                )
                .group_by(PositionLot.symbol, MarketMark.price_usd)
                .order_by(PositionLot.symbol)
            )
        ).all()
        return [
            PositionState(
                symbol=str(row[0]),
                quantity=quantity(Decimal(row[1])),
                cost_basis_usd=money(Decimal(row[2])),
                market_price_usd=money(Decimal(row[3])),
            )
            for row in rows
        ]

    async def _valuation(self, account: PaperAccount) -> Valuation:
        positions = await self._positions(account)
        market_value = money(
            sum((item.quantity * item.market_price_usd for item in positions), ZERO)
        )
        return Valuation(
            cash_usd=money(account.cash_usd),
            market_value_usd=market_value,
            equity_usd=money(account.cash_usd + market_value),
        )

    async def account(self, owner_id: str) -> PaperAccountResponse:
        account, profile = await self.ensure_account(owner_id)
        valuation = await self._valuation(account)
        return PaperAccountResponse(
            profile=profile.name,
            initial_capital_usd=float(profile.initial_capital_usd),
            cash_usd=float(valuation.cash_usd),
            market_value_usd=float(valuation.market_value_usd),
            equity_usd=float(valuation.equity_usd),
            high_water_mark_usd=float(account.high_water_equity_usd),
        )

    async def risk(self, owner_id: str) -> RiskResponse:
        account, profile = await self.ensure_account(owner_id)
        valuation = await self._valuation(account)
        daily_pnl = await self._daily_pnl(account, valuation, self._now())
        drawdown = money(max(account.high_water_equity_usd - valuation.equity_usd, ZERO))
        return RiskResponse(
            profile=profile.name,
            initial_capital_usd=float(profile.initial_capital_usd),
            daily_stop_usd=float(profile.daily_stop_usd),
            max_drawdown_usd=float(profile.max_drawdown_usd),
            max_position_usd=float(self._limits(profile).max_position_usd),
            max_open_positions=profile.max_open_positions,
            daily_loss_usd=float(max(-daily_pnl, ZERO)),
            drawdown_usd=float(drawdown),
            daily_stop_active=daily_pnl <= -profile.daily_stop_usd,
            drawdown_kill_switch=(
                account.drawdown_kill_switch or drawdown >= profile.max_drawdown_usd
            ),
        )

    async def positions(self, owner_id: str) -> list[PaperPositionResponse]:
        account, _ = await self.ensure_account(owner_id)
        valuation = await self._valuation(account)
        result: list[PaperPositionResponse] = []
        for item in await self._positions(account):
            market_value = money(item.quantity * item.market_price_usd)
            result.append(
                PaperPositionResponse(
                    symbol=item.symbol,
                    quantity=float(item.quantity),
                    average_cost_usd=float(item.cost_basis_usd / item.quantity),
                    market_price_usd=float(item.market_price_usd),
                    market_value_usd=float(market_value),
                    unrealized_pnl_usd=float(market_value - item.cost_basis_usd),
                    exposure_percent=(
                        float(market_value / valuation.equity_usd * 100)
                        if valuation.equity_usd > ZERO
                        else 0.0
                    ),
                )
            )
        return result

    async def orders(self, owner_id: str) -> list[PaperOrderResponse]:
        account, _ = await self.ensure_account(owner_id)
        orders = (
            await self._session.execute(
                select(PaperOrder)
                .where(PaperOrder.account_id == account.id)
                .order_by(PaperOrder.requested_at.desc(), PaperOrder.id.desc())
            )
        ).scalars()
        return [await self._order_response(order) for order in orders]

    async def _order_response(self, order: PaperOrder) -> PaperOrderResponse:
        fill = await self._session.scalar(select(PaperFill).where(PaperFill.order_id == order.id))
        return PaperOrderResponse(
            id=order.id,
            idempotency_key=order.idempotency_key,
            symbol=order.symbol,
            side=order.side,  # type: ignore[arg-type]
            quantity=float(order.quantity),
            status=order.status,  # type: ignore[arg-type]
            rejection_code=order.rejection_code,
            rejection_reason=order.rejection_reason,
            market_price_usd=float(fill.market_price_usd) if fill else None,
            execution_price_usd=float(fill.execution_price_usd) if fill else None,
            commission_usd=float(fill.commission_usd) if fill else None,
            slippage_usd=float(fill.slippage_usd) if fill else None,
            realized_pnl_usd=float(fill.realized_pnl_usd) if fill else None,
            requested_at=order.requested_at,
            completed_at=order.completed_at,
        )

    async def statistics(self, owner_id: str) -> PaperStatisticsResponse:
        account, profile = await self.ensure_account(owner_id)
        valuation = await self._valuation(account)
        fills = (
            (
                await self._session.execute(
                    select(PaperFill).where(PaperFill.account_id == account.id)
                )
            )
            .scalars()
            .all()
        )
        positions = await self._positions(account)
        realized = money(sum((fill.realized_pnl_usd for fill in fills), ZERO))
        commissions = money(sum((fill.commission_usd for fill in fills), ZERO))
        slippage = money(sum((fill.slippage_usd for fill in fills), ZERO))
        unrealized = money(
            sum(
                (item.quantity * item.market_price_usd - item.cost_basis_usd for item in positions),
                ZERO,
            )
        )
        sell_pnls = [fill.realized_pnl_usd for fill in fills if fill.side == "SELL"]
        wins = [pnl for pnl in sell_pnls if pnl > ZERO]
        losses = [pnl for pnl in sell_pnls if pnl < ZERO]
        gross_profit = sum(wins, ZERO)
        gross_loss = abs(sum(losses, ZERO))
        daily_pnl = await self._daily_pnl(account, valuation, self._now())
        drawdown = money(max(account.high_water_equity_usd - valuation.equity_usd, ZERO))
        latest_recon = await self._latest_reconciliation(account.id)
        closed = len(sell_pnls)
        return PaperStatisticsResponse(
            initial_capital_usd=float(profile.initial_capital_usd),
            cash_usd=float(valuation.cash_usd),
            market_value_usd=float(valuation.market_value_usd),
            equity_usd=float(valuation.equity_usd),
            realized_pnl_usd=float(realized),
            unrealized_pnl_usd=float(unrealized),
            net_pnl_usd=float(valuation.equity_usd - profile.initial_capital_usd),
            commissions_usd=float(commissions),
            slippage_usd=float(slippage),
            daily_pnl_usd=float(daily_pnl),
            daily_stop_usd=float(profile.daily_stop_usd),
            drawdown_usd=float(drawdown),
            max_drawdown_usd=float(profile.max_drawdown_usd),
            high_water_mark_usd=float(account.high_water_equity_usd),
            closed_trades=closed,
            wins=len(wins),
            losses=len(losses),
            win_rate_percent=(len(wins) / closed * 100 if closed else 0.0),
            profit_factor=(float(gross_profit / gross_loss) if gross_loss > ZERO else None),
            expectancy_usd=(float(sum(sell_pnls, ZERO) / closed) if closed else None),
            reconciliation_ok=latest_recon.ok if latest_recon else True,
        )

    async def ledger(self, owner_id: str) -> list[LedgerEntry]:
        account, _ = await self.ensure_account(owner_id)
        return list(
            (
                await self._session.execute(
                    select(LedgerEntry)
                    .where(LedgerEntry.account_id == account.id)
                    .order_by(LedgerEntry.sequence)
                )
            ).scalars()
        )

    async def reconcile(
        self, owner_id: str, *, account: PaperAccount | None = None
    ) -> ReconciliationResponse:
        if account is None:
            account, profile = await self.ensure_account(owner_id)
        else:
            loaded_profile = await self._session.get(RiskProfile, account.risk_profile_id)
            if loaded_profile is None:
                raise PaperTradingError("PROFILE_MISSING", "Paper risk profile is missing", 500)
            profile = loaded_profile
        fills = (
            (
                await self._session.execute(
                    select(PaperFill)
                    .where(PaperFill.account_id == account.id)
                    .order_by(PaperFill.id)
                )
            )
            .scalars()
            .all()
        )
        expected_cash = money(profile.initial_capital_usd)
        for fill in fills:
            if fill.side == "BUY":
                expected_cash = money(expected_cash - fill.gross_usd - fill.commission_usd)
            else:
                expected_cash = money(expected_cash + fill.gross_usd - fill.commission_usd)

        entries = await self.ledger(owner_id)
        transaction_totals: dict[str, tuple[Decimal, Decimal]] = {}
        previous_hash = GENESIS_HASH
        expected_sequence = 1
        chain_valid = True
        for entry in entries:
            debit, credit = transaction_totals.get(entry.transaction_id, (ZERO, ZERO))
            transaction_totals[entry.transaction_id] = (
                money(debit + entry.debit_usd),
                money(credit + entry.credit_usd),
            )
            expected_hash = entry_digest(
                previous_hash=previous_hash,
                transaction_id=entry.transaction_id,
                sequence=entry.sequence,
                account_code=entry.account_code,
                debit_usd=entry.debit_usd,
                credit_usd=entry.credit_usd,
                created_at=_as_utc(entry.created_at),
            )
            if (
                entry.sequence != expected_sequence
                or entry.previous_hash != previous_hash
                or entry.entry_hash != expected_hash
            ):
                chain_valid = False
            previous_hash = entry.entry_hash
            expected_sequence += 1
        balanced = all(debit == credit for debit, credit in transaction_totals.values())
        cash_matches = expected_cash == money(account.cash_usd)
        ok = balanced and chain_valid and cash_matches
        details = json.dumps(
            {
                "cash_matches": cash_matches,
                "transactions": len(transaction_totals),
                "fills": len(fills),
            },
            separators=(",", ":"),
        )
        now = self._now()
        result = ReconciliationResult(
            account_id=account.id,
            ok=ok,
            expected_cash_usd=expected_cash,
            actual_cash_usd=money(account.cash_usd),
            ledger_balanced=balanced,
            ledger_chain_valid=chain_valid,
            details=details,
            checked_at=now,
        )
        self._session.add(result)
        await self._session.flush()
        return ReconciliationResponse(
            ok=ok,
            expected_cash_usd=float(expected_cash),
            actual_cash_usd=float(account.cash_usd),
            ledger_balanced=balanced,
            ledger_chain_valid=chain_valid,
            details=details,
            checked_at=now,
        )

    async def latest_reconciliation(self, owner_id: str) -> ReconciliationResponse:
        account, _ = await self.ensure_account(owner_id)
        result = await self._latest_reconciliation(account.id)
        if result is None:
            return await self.reconcile(owner_id, account=account)
        return ReconciliationResponse(
            ok=result.ok,
            expected_cash_usd=float(result.expected_cash_usd),
            actual_cash_usd=float(result.actual_cash_usd),
            ledger_balanced=result.ledger_balanced,
            ledger_chain_valid=result.ledger_chain_valid,
            details=result.details,
            checked_at=result.checked_at,
        )

    async def _latest_reconciliation(self, account_id: int) -> ReconciliationResult | None:
        result = await self._session.scalar(
            select(ReconciliationResult)
            .where(ReconciliationResult.account_id == account_id)
            .order_by(ReconciliationResult.checked_at.desc(), ReconciliationResult.id.desc())
            .limit(1)
        )
        return result

    @staticmethod
    def _limits(profile: RiskProfile) -> RiskLimits:
        return RiskLimits(
            initial_capital_usd=profile.initial_capital_usd,
            daily_stop_usd=profile.daily_stop_usd,
            max_drawdown_usd=profile.max_drawdown_usd,
            max_position_percent=profile.max_position_percent,
            max_open_positions=profile.max_open_positions,
        )


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
