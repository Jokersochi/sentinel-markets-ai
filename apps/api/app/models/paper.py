"""Persistent paper-trading models.

The execution venue is deliberately constrained to PAPER.  These tables never
contain broker credentials or live-order identifiers.
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

MONEY = Numeric(20, 6)
QUANTITY = Numeric(24, 10)


class RiskProfile(Base):
    """Immutable versioned risk limits used by a paper account."""

    __tablename__ = "paper_risk_profiles"
    __table_args__ = (
        CheckConstraint("initial_capital_usd > 0", name="ck_risk_initial_capital_positive"),
        CheckConstraint("daily_stop_usd > 0", name="ck_risk_daily_stop_positive"),
        CheckConstraint("max_drawdown_usd > 0", name="ck_risk_drawdown_positive"),
        CheckConstraint(
            "max_position_percent > 0 AND max_position_percent <= 100",
            name="ck_risk_position_percent",
        ),
        CheckConstraint("max_open_positions > 0", name="ck_risk_open_positions_positive"),
        CheckConstraint("commission_bps >= 0", name="ck_risk_commission_nonnegative"),
        CheckConstraint("slippage_bps >= 0", name="ck_risk_slippage_nonnegative"),
        UniqueConstraint("name", "version", name="uq_risk_profile_name_version"),
    )

    name: Mapped[str] = mapped_column(String(80))
    version: Mapped[int] = mapped_column(Integer, default=1)
    initial_capital_usd: Mapped[Decimal] = mapped_column(MONEY)
    daily_stop_usd: Mapped[Decimal] = mapped_column(MONEY)
    max_drawdown_usd: Mapped[Decimal] = mapped_column(MONEY)
    max_position_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4))
    max_open_positions: Mapped[int] = mapped_column(Integer)
    commission_bps: Mapped[Decimal] = mapped_column(Numeric(9, 4), default=Decimal("10"))
    slippage_bps: Mapped[Decimal] = mapped_column(Numeric(9, 4), default=Decimal("10"))
    allow_short: Mapped[bool] = mapped_column(Boolean, default=False)
    allow_leverage: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PaperAccount(Base):
    """Owner-scoped virtual cash account."""

    __tablename__ = "paper_accounts"
    __table_args__ = (
        CheckConstraint("cash_usd >= 0", name="ck_paper_account_cash_nonnegative"),
        CheckConstraint("execution_venue = 'PAPER'", name="ck_paper_account_venue"),
    )

    owner_id: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    risk_profile_id: Mapped[int] = mapped_column(ForeignKey("paper_risk_profiles.id"))
    execution_venue: Mapped[str] = mapped_column(String(16), default="PAPER")
    cash_usd: Mapped[Decimal] = mapped_column(MONEY)
    high_water_equity_usd: Mapped[Decimal] = mapped_column(MONEY)
    drawdown_kill_switch: Mapped[bool] = mapped_column(Boolean, default=False)
    kill_switch_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PaperOrder(Base):
    """Owner order intent. Filled orders are immutable at the database layer."""

    __tablename__ = "paper_orders"
    __table_args__ = (
        CheckConstraint("execution_venue = 'PAPER'", name="ck_paper_order_venue"),
        CheckConstraint("side IN ('BUY', 'SELL')", name="ck_paper_order_side"),
        CheckConstraint(
            "status IN ('PENDING', 'FILLED', 'REJECTED', 'CANCELLED')",
            name="ck_paper_order_status",
        ),
        CheckConstraint("quantity > 0", name="ck_paper_order_quantity_positive"),
        UniqueConstraint("account_id", "idempotency_key", name="uq_paper_order_idempotency"),
    )

    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id"), index=True)
    execution_venue: Mapped[str] = mapped_column(String(16), default="PAPER")
    idempotency_key: Mapped[str] = mapped_column(String(128))
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    side: Mapped[str] = mapped_column(String(8))
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    status: Mapped[str] = mapped_column(String(16), default="PENDING")
    rejection_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PaperFill(Base):
    """Immutable virtual execution result."""

    __tablename__ = "paper_fills"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_paper_fill_quantity_positive"),
        CheckConstraint("market_price_usd > 0", name="ck_paper_fill_market_price_positive"),
        CheckConstraint("execution_price_usd > 0", name="ck_paper_fill_execution_price_positive"),
        CheckConstraint("commission_usd >= 0", name="ck_paper_fill_commission_nonnegative"),
        CheckConstraint("slippage_usd >= 0", name="ck_paper_fill_slippage_nonnegative"),
    )

    order_id: Mapped[int] = mapped_column(ForeignKey("paper_orders.id"), unique=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id"), index=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    side: Mapped[str] = mapped_column(String(8))
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    market_price_usd: Mapped[Decimal] = mapped_column(MONEY)
    execution_price_usd: Mapped[Decimal] = mapped_column(MONEY)
    gross_usd: Mapped[Decimal] = mapped_column(MONEY)
    commission_usd: Mapped[Decimal] = mapped_column(MONEY)
    slippage_usd: Mapped[Decimal] = mapped_column(MONEY)
    realized_pnl_usd: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    quote_source: Mapped[str] = mapped_column(String(80))
    quote_as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    filled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PositionLot(Base):
    """FIFO inventory lot. Remaining quantity is the only mutable field."""

    __tablename__ = "paper_position_lots"
    __table_args__ = (
        CheckConstraint("opened_quantity > 0", name="ck_position_lot_opened_positive"),
        CheckConstraint("remaining_quantity >= 0", name="ck_position_lot_remaining_nonnegative"),
        CheckConstraint(
            "remaining_quantity <= opened_quantity", name="ck_position_lot_remaining_bounded"
        ),
        CheckConstraint("unit_cost_usd > 0", name="ck_position_lot_cost_positive"),
    )

    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id"), index=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    source_fill_id: Mapped[int] = mapped_column(ForeignKey("paper_fills.id"), unique=True)
    opened_quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    remaining_quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    unit_cost_usd: Mapped[Decimal] = mapped_column(MONEY)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MarketMark(Base):
    """Last server-observed price used for mark-to-market calculations."""

    __tablename__ = "paper_market_marks"
    __table_args__ = (
        CheckConstraint("price_usd > 0", name="ck_market_mark_price_positive"),
        UniqueConstraint("account_id", "symbol", name="uq_market_mark_account_symbol"),
    )

    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id"), index=True)
    symbol: Mapped[str] = mapped_column(String(32))
    price_usd: Mapped[Decimal] = mapped_column(MONEY)
    source: Mapped[str] = mapped_column(String(80))
    market_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EquitySnapshot(Base):
    """Immutable account valuation used for daily loss and drawdown."""

    __tablename__ = "paper_equity_snapshots"
    __table_args__ = (
        CheckConstraint("cash_usd >= 0", name="ck_equity_cash_nonnegative"),
        CheckConstraint("market_value_usd >= 0", name="ck_equity_market_value_nonnegative"),
        CheckConstraint("equity_usd >= 0", name="ck_equity_value_nonnegative"),
        Index("ix_equity_account_captured", "account_id", "captured_at"),
    )

    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id"))
    cash_usd: Mapped[Decimal] = mapped_column(MONEY)
    market_value_usd: Mapped[Decimal] = mapped_column(MONEY)
    equity_usd: Mapped[Decimal] = mapped_column(MONEY)
    reason: Mapped[str] = mapped_column(String(80))
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LedgerEntry(Base):
    """Immutable hash-chained debit/credit line."""

    __tablename__ = "paper_ledger_entries"
    __table_args__ = (
        CheckConstraint("debit_usd >= 0", name="ck_ledger_debit_nonnegative"),
        CheckConstraint("credit_usd >= 0", name="ck_ledger_credit_nonnegative"),
        CheckConstraint(
            "(debit_usd = 0 AND credit_usd > 0) OR (credit_usd = 0 AND debit_usd > 0)",
            name="ck_ledger_single_sided",
        ),
        UniqueConstraint("account_id", "sequence", name="uq_ledger_account_sequence"),
        Index("ix_ledger_transaction", "account_id", "transaction_id"),
    )

    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id"))
    transaction_id: Mapped[str] = mapped_column(String(80))
    sequence: Mapped[int] = mapped_column(Integer)
    account_code: Mapped[str] = mapped_column(String(64))
    debit_usd: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    credit_usd: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    previous_hash: Mapped[str] = mapped_column(String(64))
    entry_hash: Mapped[str] = mapped_column(String(64), unique=True)
    description: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RiskDecision(Base):
    """Auditable outcome from every server-side pre-trade risk check."""

    __tablename__ = "paper_risk_decisions"

    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id"), index=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("paper_orders.id"), nullable=True)
    allowed: Mapped[bool] = mapped_column(Boolean)
    code: Mapped[str] = mapped_column(String(80))
    reason: Mapped[str] = mapped_column(String(500))
    equity_usd: Mapped[Decimal] = mapped_column(MONEY)
    daily_pnl_usd: Mapped[Decimal] = mapped_column(MONEY)
    drawdown_usd: Mapped[Decimal] = mapped_column(MONEY)
    projected_position_usd: Mapped[Decimal] = mapped_column(MONEY)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ReconciliationResult(Base):
    """Immutable comparison of account, positions, fills and ledger."""

    __tablename__ = "paper_reconciliation_results"

    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id"), index=True)
    ok: Mapped[bool] = mapped_column(Boolean)
    expected_cash_usd: Mapped[Decimal] = mapped_column(MONEY)
    actual_cash_usd: Mapped[Decimal] = mapped_column(MONEY)
    ledger_balanced: Mapped[bool] = mapped_column(Boolean)
    ledger_chain_valid: Mapped[bool] = mapped_column(Boolean)
    details: Mapped[str] = mapped_column(Text)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PilotRun(Base):
    """Auditable worker attempt; only VALID_SCHEDULED may count."""

    __tablename__ = "paper_pilot_runs"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('VALID_SCHEDULED', 'MANUAL_TEST', 'OBSERVATION_ONLY')",
            name="ck_pilot_run_kind",
        ),
        CheckConstraint("status IN ('STARTED', 'COMPLETED', 'FAILED')", name="ck_pilot_run_status"),
        UniqueConstraint("account_id", "session_key", name="uq_pilot_session_key"),
    )

    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id"), index=True)
    session_key: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))
    counts_toward_validation: Mapped[bool] = mapped_column(Boolean, default=False)
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class PilotDecision(Base):
    """Immutable evidence for the action taken by a pilot run."""

    __tablename__ = "paper_pilot_decisions"
    __table_args__ = (
        CheckConstraint("action IN ('HOLD', 'BUY', 'SELL')", name="ck_pilot_decision_action"),
        UniqueConstraint("run_id", name="uq_pilot_decision_run"),
    )

    run_id: Mapped[int] = mapped_column(ForeignKey("paper_pilot_runs.id"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id"), index=True)
    action: Mapped[str] = mapped_column(String(8))
    signal_quality: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str] = mapped_column(String(500))
    analysis_json: Mapped[dict[str, object]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PilotPostmortem(Base):
    """Immutable operational assessment emitted at pilot completion."""

    __tablename__ = "paper_pilot_postmortems"
    __table_args__ = (UniqueConstraint("run_id", name="uq_pilot_postmortem_run"),)

    run_id: Mapped[int] = mapped_column(ForeignKey("paper_pilot_runs.id"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id"), index=True)
    reconciliation_ok: Mapped[bool] = mapped_column(Boolean)
    summary: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
