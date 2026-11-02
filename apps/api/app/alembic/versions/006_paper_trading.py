"""paper trading, risk, FIFO and audit ledger

Revision ID: 006
Revises: 005
Create Date: 2026-08-12 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from alembic.script import ScriptDirectory

revision: str = "006"
down_revision: str | None = "005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MONEY = sa.Numeric(20, 6)
QUANTITY = sa.Numeric(24, 10)

OWNER_TABLES = {
    "paper_risk_profiles",
    "paper_accounts",
    "paper_orders",
    "paper_fills",
    "paper_position_lots",
    "paper_market_marks",
    "paper_equity_snapshots",
    "paper_ledger_entries",
    "paper_risk_decisions",
    "paper_reconciliation_results",
    "paper_pilot_runs",
    "paper_pilot_decisions",
    "paper_pilot_postmortems",
}
RUNTIME_TABLES = {
    "paper_ledger_events",
    "paper_account_state",
    "paper_market_snapshots",
    "paper_runtime_runs",
}


def upgrade() -> None:
    # The legacy owner migration also used 002. Preserve its existing tables
    # and add only missing runtime tables, without changing existing data.
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    for expected in (OWNER_TABLES, RUNTIME_TABLES):
        present = existing & expected
        if present and present != expected:
            raise RuntimeError("Partial PAPER schema detected; reconcile from a backup first")
    if not (existing & RUNTIME_TABLES):
        migration_config = op.get_context().config
        if migration_config is None:
            raise RuntimeError("Alembic configuration is unavailable")
        runtime_revision = ScriptDirectory.from_config(migration_config).get_revision("002")
        if runtime_revision is None:
            raise RuntimeError("Upstream PAPER runtime migration 002 is unavailable")
        runtime_revision.module.upgrade()
    if existing >= OWNER_TABLES:
        return
    _create_owner_tables()


def _create_owner_tables() -> None:
    op.create_table(
        "paper_risk_profiles",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("initial_capital_usd", MONEY, nullable=False),
        sa.Column("daily_stop_usd", MONEY, nullable=False),
        sa.Column("max_drawdown_usd", MONEY, nullable=False),
        sa.Column("max_position_percent", sa.Numeric(7, 4), nullable=False),
        sa.Column("max_open_positions", sa.Integer(), nullable=False),
        sa.Column("commission_bps", sa.Numeric(9, 4), nullable=False),
        sa.Column("slippage_bps", sa.Numeric(9, 4), nullable=False),
        sa.Column("allow_short", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("allow_leverage", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("initial_capital_usd > 0", name="ck_risk_initial_capital_positive"),
        sa.CheckConstraint("daily_stop_usd > 0", name="ck_risk_daily_stop_positive"),
        sa.CheckConstraint("max_drawdown_usd > 0", name="ck_risk_drawdown_positive"),
        sa.CheckConstraint(
            "max_position_percent > 0 AND max_position_percent <= 100",
            name="ck_risk_position_percent",
        ),
        sa.CheckConstraint("max_open_positions > 0", name="ck_risk_open_positions_positive"),
        sa.CheckConstraint("commission_bps >= 0", name="ck_risk_commission_nonnegative"),
        sa.CheckConstraint("slippage_bps >= 0", name="ck_risk_slippage_nonnegative"),
        sa.UniqueConstraint("name", "version", name="uq_risk_profile_name_version"),
    )
    op.create_table(
        "paper_accounts",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("owner_id", sa.String(255), nullable=False),
        sa.Column(
            "risk_profile_id", sa.Integer(), sa.ForeignKey("paper_risk_profiles.id"), nullable=False
        ),
        sa.Column("execution_venue", sa.String(16), nullable=False, server_default="PAPER"),
        sa.Column("cash_usd", MONEY, nullable=False),
        sa.Column("high_water_equity_usd", MONEY, nullable=False),
        sa.Column("drawdown_kill_switch", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("kill_switch_reason", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("cash_usd >= 0", name="ck_paper_account_cash_nonnegative"),
        sa.CheckConstraint("execution_venue = 'PAPER'", name="ck_paper_account_venue"),
        sa.UniqueConstraint("owner_id"),
    )
    op.create_index("ix_paper_accounts_owner_id", "paper_accounts", ["owner_id"])
    op.create_table(
        "paper_orders",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("paper_accounts.id"), nullable=False),
        sa.Column("execution_venue", sa.String(16), nullable=False, server_default="PAPER"),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("side", sa.String(8), nullable=False),
        sa.Column("quantity", QUANTITY, nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="PENDING"),
        sa.Column("rejection_code", sa.String(80), nullable=True),
        sa.Column("rejection_reason", sa.String(500), nullable=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("execution_venue = 'PAPER'", name="ck_paper_order_venue"),
        sa.CheckConstraint("side IN ('BUY', 'SELL')", name="ck_paper_order_side"),
        sa.CheckConstraint(
            "status IN ('PENDING', 'FILLED', 'REJECTED', 'CANCELLED')",
            name="ck_paper_order_status",
        ),
        sa.CheckConstraint("quantity > 0", name="ck_paper_order_quantity_positive"),
        sa.UniqueConstraint("account_id", "idempotency_key", name="uq_paper_order_idempotency"),
    )
    op.create_index("ix_paper_orders_account_id", "paper_orders", ["account_id"])
    op.create_index("ix_paper_orders_symbol", "paper_orders", ["symbol"])
    op.create_table(
        "paper_fills",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("paper_orders.id"), nullable=False),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("paper_accounts.id"), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("side", sa.String(8), nullable=False),
        sa.Column("quantity", QUANTITY, nullable=False),
        sa.Column("market_price_usd", MONEY, nullable=False),
        sa.Column("execution_price_usd", MONEY, nullable=False),
        sa.Column("gross_usd", MONEY, nullable=False),
        sa.Column("commission_usd", MONEY, nullable=False),
        sa.Column("slippage_usd", MONEY, nullable=False),
        sa.Column("realized_pnl_usd", MONEY, nullable=False, server_default="0"),
        sa.Column("quote_source", sa.String(80), nullable=False),
        sa.Column("quote_as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("filled_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_paper_fill_quantity_positive"),
        sa.CheckConstraint("market_price_usd > 0", name="ck_paper_fill_market_price_positive"),
        sa.CheckConstraint(
            "execution_price_usd > 0", name="ck_paper_fill_execution_price_positive"
        ),
        sa.CheckConstraint("commission_usd >= 0", name="ck_paper_fill_commission_nonnegative"),
        sa.CheckConstraint("slippage_usd >= 0", name="ck_paper_fill_slippage_nonnegative"),
        sa.UniqueConstraint("order_id"),
    )
    op.create_index("ix_paper_fills_account_id", "paper_fills", ["account_id"])
    op.create_index("ix_paper_fills_symbol", "paper_fills", ["symbol"])
    op.create_table(
        "paper_position_lots",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("paper_accounts.id"), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("source_fill_id", sa.Integer(), sa.ForeignKey("paper_fills.id"), nullable=False),
        sa.Column("opened_quantity", QUANTITY, nullable=False),
        sa.Column("remaining_quantity", QUANTITY, nullable=False),
        sa.Column("unit_cost_usd", MONEY, nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("opened_quantity > 0", name="ck_position_lot_opened_positive"),
        sa.CheckConstraint("remaining_quantity >= 0", name="ck_position_lot_remaining_nonnegative"),
        sa.CheckConstraint(
            "remaining_quantity <= opened_quantity", name="ck_position_lot_remaining_bounded"
        ),
        sa.CheckConstraint("unit_cost_usd > 0", name="ck_position_lot_cost_positive"),
        sa.UniqueConstraint("source_fill_id"),
    )
    op.create_index("ix_paper_position_lots_account_id", "paper_position_lots", ["account_id"])
    op.create_index("ix_paper_position_lots_symbol", "paper_position_lots", ["symbol"])
    op.create_table(
        "paper_market_marks",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("paper_accounts.id"), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("price_usd", MONEY, nullable=False),
        sa.Column("source", sa.String(80), nullable=False),
        sa.Column("market_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("price_usd > 0", name="ck_market_mark_price_positive"),
        sa.UniqueConstraint("account_id", "symbol", name="uq_market_mark_account_symbol"),
    )
    op.create_index("ix_paper_market_marks_account_id", "paper_market_marks", ["account_id"])
    op.create_table(
        "paper_equity_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("paper_accounts.id"), nullable=False),
        sa.Column("cash_usd", MONEY, nullable=False),
        sa.Column("market_value_usd", MONEY, nullable=False),
        sa.Column("equity_usd", MONEY, nullable=False),
        sa.Column("reason", sa.String(80), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("cash_usd >= 0", name="ck_equity_cash_nonnegative"),
        sa.CheckConstraint("market_value_usd >= 0", name="ck_equity_market_value_nonnegative"),
        sa.CheckConstraint("equity_usd >= 0", name="ck_equity_value_nonnegative"),
    )
    op.create_index(
        "ix_equity_account_captured", "paper_equity_snapshots", ["account_id", "captured_at"]
    )
    op.create_table(
        "paper_ledger_entries",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("paper_accounts.id"), nullable=False),
        sa.Column("transaction_id", sa.String(80), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("account_code", sa.String(64), nullable=False),
        sa.Column("debit_usd", MONEY, nullable=False, server_default="0"),
        sa.Column("credit_usd", MONEY, nullable=False, server_default="0"),
        sa.Column("previous_hash", sa.String(64), nullable=False),
        sa.Column("entry_hash", sa.String(64), nullable=False),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("debit_usd >= 0", name="ck_ledger_debit_nonnegative"),
        sa.CheckConstraint("credit_usd >= 0", name="ck_ledger_credit_nonnegative"),
        sa.CheckConstraint(
            "(debit_usd = 0 AND credit_usd > 0) OR (credit_usd = 0 AND debit_usd > 0)",
            name="ck_ledger_single_sided",
        ),
        sa.UniqueConstraint("account_id", "sequence", name="uq_ledger_account_sequence"),
        sa.UniqueConstraint("entry_hash"),
    )
    op.create_index(
        "ix_ledger_transaction", "paper_ledger_entries", ["account_id", "transaction_id"]
    )
    op.create_table(
        "paper_risk_decisions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("paper_accounts.id"), nullable=False),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("paper_orders.id"), nullable=True),
        sa.Column("allowed", sa.Boolean(), nullable=False),
        sa.Column("code", sa.String(80), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("equity_usd", MONEY, nullable=False),
        sa.Column("daily_pnl_usd", MONEY, nullable=False),
        sa.Column("drawdown_usd", MONEY, nullable=False),
        sa.Column("projected_position_usd", MONEY, nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_paper_risk_decisions_account_id", "paper_risk_decisions", ["account_id"])
    op.create_table(
        "paper_reconciliation_results",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("paper_accounts.id"), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column("expected_cash_usd", MONEY, nullable=False),
        sa.Column("actual_cash_usd", MONEY, nullable=False),
        sa.Column("ledger_balanced", sa.Boolean(), nullable=False),
        sa.Column("ledger_chain_valid", sa.Boolean(), nullable=False),
        sa.Column("details", sa.Text(), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_paper_reconciliation_results_account_id",
        "paper_reconciliation_results",
        ["account_id"],
    )
    op.create_table(
        "paper_pilot_runs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("paper_accounts.id"), nullable=False),
        sa.Column("session_key", sa.String(100), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column(
            "counts_toward_validation", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "kind IN ('VALID_SCHEDULED', 'MANUAL_TEST', 'OBSERVATION_ONLY')",
            name="ck_pilot_run_kind",
        ),
        sa.CheckConstraint(
            "status IN ('STARTED', 'COMPLETED', 'FAILED')", name="ck_pilot_run_status"
        ),
        sa.UniqueConstraint("account_id", "session_key", name="uq_pilot_session_key"),
    )
    op.create_index("ix_paper_pilot_runs_account_id", "paper_pilot_runs", ["account_id"])
    op.create_table(
        "paper_pilot_decisions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("paper_pilot_runs.id"), nullable=False),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("paper_accounts.id"), nullable=False),
        sa.Column("action", sa.String(8), nullable=False),
        sa.Column("signal_quality", sa.String(32), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("analysis_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("action IN ('HOLD', 'BUY', 'SELL')", name="ck_pilot_decision_action"),
        sa.UniqueConstraint("run_id", name="uq_pilot_decision_run"),
    )
    op.create_index("ix_paper_pilot_decisions_run_id", "paper_pilot_decisions", ["run_id"])
    op.create_index("ix_paper_pilot_decisions_account_id", "paper_pilot_decisions", ["account_id"])
    op.create_table(
        "paper_pilot_postmortems",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("paper_pilot_runs.id"), nullable=False),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("paper_accounts.id"), nullable=False),
        sa.Column("reconciliation_ok", sa.Boolean(), nullable=False),
        sa.Column("summary", sa.String(500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("run_id", name="uq_pilot_postmortem_run"),
    )
    op.create_index("ix_paper_pilot_postmortems_run_id", "paper_pilot_postmortems", ["run_id"])
    op.create_index(
        "ix_paper_pilot_postmortems_account_id", "paper_pilot_postmortems", ["account_id"]
    )
    _create_immutability_triggers()


def _create_immutability_triggers() -> None:
    dialect = op.get_bind().dialect.name
    immutable = (
        "paper_fills",
        "paper_ledger_entries",
        "paper_equity_snapshots",
        "paper_reconciliation_results",
        "paper_risk_decisions",
        "paper_pilot_decisions",
        "paper_pilot_postmortems",
    )
    if dialect == "postgresql":
        op.execute(
            """
            CREATE FUNCTION reject_paper_audit_mutation() RETURNS trigger AS $$
            BEGIN
              RAISE EXCEPTION 'paper audit records are immutable';
            END;
            $$ LANGUAGE plpgsql
            """
        )
        for table in immutable:
            op.execute(
                f"CREATE TRIGGER trg_{table}_immutable BEFORE UPDATE OR DELETE ON {table} "
                "FOR EACH ROW EXECUTE FUNCTION reject_paper_audit_mutation()"
            )
        op.execute(
            """
            CREATE FUNCTION reject_completed_paper_order_mutation() RETURNS trigger AS $$
            BEGIN
              IF OLD.status <> 'PENDING' THEN
                RAISE EXCEPTION 'completed paper orders are immutable';
              END IF;
              RETURN NEW;
            END;
            $$ LANGUAGE plpgsql
            """
        )
        op.execute(
            "CREATE TRIGGER trg_paper_orders_completed_immutable BEFORE UPDATE OR DELETE "
            "ON paper_orders FOR EACH ROW EXECUTE FUNCTION reject_completed_paper_order_mutation()"
        )
    elif dialect == "sqlite":
        for table in immutable:
            for action in ("UPDATE", "DELETE"):
                op.execute(
                    f"CREATE TRIGGER trg_{table}_{action.lower()} BEFORE {action} ON {table} "
                    "BEGIN SELECT RAISE(ABORT, 'paper audit records are immutable'); END"
                )
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER trg_paper_orders_completed_{action.lower()} BEFORE {action} "
                "ON paper_orders WHEN OLD.status <> 'PENDING' "
                "BEGIN SELECT RAISE(ABORT, 'completed paper orders are immutable'); END"
            )


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "postgresql":
        op.execute("DROP FUNCTION IF EXISTS reject_completed_paper_order_mutation() CASCADE")
        op.execute("DROP FUNCTION IF EXISTS reject_paper_audit_mutation() CASCADE")
    for table in (
        "paper_pilot_postmortems",
        "paper_pilot_decisions",
        "paper_pilot_runs",
        "paper_reconciliation_results",
        "paper_risk_decisions",
        "paper_ledger_entries",
        "paper_equity_snapshots",
        "paper_market_marks",
        "paper_position_lots",
        "paper_fills",
        "paper_orders",
        "paper_accounts",
        "paper_risk_profiles",
    ):
        op.drop_table(table)
