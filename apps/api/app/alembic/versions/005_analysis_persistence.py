"""add canonical analysis persistence

Revision ID: 005
Revises: 004
Create Date: 2026-08-27 15:20:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "005"
down_revision: str | None = "004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "assets",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("asset_type", sa.String(32), nullable=False),
        sa.Column("display_name", sa.String(128), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("symbol", "asset_type", name="uq_assets_symbol_type"),
    )
    op.create_index("ix_assets_symbol", "assets", ["symbol"])
    op.create_index("ix_assets_is_enabled", "assets", ["is_enabled"])

    op.create_table(
        "analysis_jobs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("request_id", sa.String(64), nullable=False),
        sa.Column("correlation_id", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("owner_subject", sa.String(255), nullable=True),
        sa.Column("asset_id", sa.Integer(), sa.ForeignKey("assets.id"), nullable=True),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("asset_type", sa.String(32), nullable=False),
        sa.Column("timeframe", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.UniqueConstraint("request_id", name="uq_analysis_jobs_request_id"),
        sa.UniqueConstraint("idempotency_key", name="uq_analysis_jobs_idempotency_key"),
    )
    op.create_index("ix_analysis_jobs_request_id", "analysis_jobs", ["request_id"])
    op.create_index("ix_analysis_jobs_correlation_id", "analysis_jobs", ["correlation_id"])
    op.create_index("ix_analysis_jobs_owner_subject", "analysis_jobs", ["owner_subject"])
    op.create_index("ix_analysis_jobs_asset_id", "analysis_jobs", ["asset_id"])
    op.create_index("ix_analysis_jobs_symbol", "analysis_jobs", ["symbol"])
    op.create_index("ix_analysis_jobs_status", "analysis_jobs", ["status"])

    op.create_table(
        "agent_outputs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("analysis_jobs.id"), nullable=False),
        sa.Column("agent_name", sa.String(64), nullable=False),
        sa.Column("output_json", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("risk_score", sa.Integer(), nullable=False),
        sa.Column("data_quality", sa.String(16), nullable=False),
        sa.Column("model_version", sa.String(128), nullable=True),
        sa.Column("prompt_version", sa.String(128), nullable=True),
        sa.Column("cost_usd", sa.Float(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "confidence >= 0 AND confidence <= 1", name="ck_agent_outputs_confidence"
        ),
        sa.CheckConstraint(
            "risk_score >= 0 AND risk_score <= 100", name="ck_agent_outputs_risk"
        ),
    )
    op.create_index("ix_agent_outputs_job_id", "agent_outputs", ["job_id"])
    op.create_index("ix_agent_outputs_agent_name", "agent_outputs", ["agent_name"])
    op.create_index("ix_agent_outputs_data_quality", "agent_outputs", ["data_quality"])
    op.create_index("ix_agent_outputs_created_at", "agent_outputs", ["created_at"])

    op.create_table(
        "reports",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("analysis_jobs.id"), nullable=False),
        sa.Column("owner_subject", sa.String(255), nullable=True),
        sa.Column("asset_id", sa.Integer(), sa.ForeignKey("assets.id"), nullable=True),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("asset_type", sa.String(32), nullable=False),
        sa.Column("timeframe", sa.String(32), nullable=False),
        sa.Column("stance", sa.String(32), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("risk_score", sa.Integer(), nullable=False),
        sa.Column("data_status", sa.String(16), nullable=False),
        sa.Column("output_json", sa.JSON(), nullable=False),
        sa.Column("disclaimer", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("job_id", name="uq_reports_job_id"),
        sa.CheckConstraint(
            "confidence >= 0 AND confidence <= 1", name="ck_reports_confidence"
        ),
        sa.CheckConstraint(
            "risk_score >= 0 AND risk_score <= 100", name="ck_reports_risk"
        ),
    )
    op.create_index("ix_reports_job_id", "reports", ["job_id"])
    op.create_index("ix_reports_owner_subject", "reports", ["owner_subject"])
    op.create_index("ix_reports_asset_id", "reports", ["asset_id"])
    op.create_index("ix_reports_symbol", "reports", ["symbol"])
    op.create_index("ix_reports_stance", "reports", ["stance"])
    op.create_index("ix_reports_data_status", "reports", ["data_status"])
    op.create_index("ix_reports_created_at", "reports", ["created_at"])

    op.create_table(
        "signals",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("report_id", sa.Integer(), sa.ForeignKey("reports.id"), nullable=False),
        sa.Column("asset_id", sa.Integer(), sa.ForeignKey("assets.id"), nullable=True),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("stance", sa.String(32), nullable=False),
        sa.Column("timeframe", sa.String(32), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("risk_score", sa.Integer(), nullable=False),
        sa.Column("public_hash", sa.String(64), nullable=True),
        sa.Column("is_public", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("public_hash", name="uq_signals_public_hash"),
        sa.CheckConstraint(
            "confidence >= 0 AND confidence <= 1", name="ck_signals_confidence"
        ),
        sa.CheckConstraint(
            "risk_score >= 0 AND risk_score <= 100", name="ck_signals_risk"
        ),
    )
    op.create_index("ix_signals_report_id", "signals", ["report_id"])
    op.create_index("ix_signals_asset_id", "signals", ["asset_id"])
    op.create_index("ix_signals_symbol", "signals", ["symbol"])
    op.create_index("ix_signals_stance", "signals", ["stance"])
    op.create_index("ix_signals_is_public", "signals", ["is_public"])
    op.create_index("ix_signals_created_at", "signals", ["created_at"])

    op.create_table(
        "signal_outcomes",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("signal_id", sa.Integer(), sa.ForeignKey("signals.id"), nullable=False),
        sa.Column("horizon", sa.String(16), nullable=False),
        sa.Column("price_at_horizon", sa.Float(), nullable=True),
        sa.Column("return_pct", sa.Float(), nullable=True),
        sa.Column("outcome_status", sa.String(32), nullable=False),
        sa.Column("source", sa.String(128), nullable=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "signal_id", "horizon", name="uq_signal_outcomes_signal_horizon"
        ),
    )
    op.create_index("ix_signal_outcomes_signal_id", "signal_outcomes", ["signal_id"])
    op.create_index(
        "ix_signal_outcomes_outcome_status", "signal_outcomes", ["outcome_status"]
    )
    op.create_index("ix_signal_outcomes_created_at", "signal_outcomes", ["created_at"])

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("actor_subject", sa.String(255), nullable=True),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("object_type", sa.String(64), nullable=False),
        sa.Column("object_id", sa.String(128), nullable=False),
        sa.Column("correlation_id", sa.String(64), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("previous_hash", sa.String(64), nullable=True),
        sa.Column("record_hash", sa.String(64), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("record_hash", name="uq_audit_logs_record_hash"),
    )
    op.create_index("ix_audit_logs_actor_subject", "audit_logs", ["actor_subject"])
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"])
    op.create_index("ix_audit_logs_object_type", "audit_logs", ["object_type"])
    op.create_index("ix_audit_logs_object_id", "audit_logs", ["object_id"])
    op.create_index("ix_audit_logs_correlation_id", "audit_logs", ["correlation_id"])
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_audit_logs_created_at", table_name="audit_logs")
    op.drop_index("ix_audit_logs_correlation_id", table_name="audit_logs")
    op.drop_index("ix_audit_logs_object_id", table_name="audit_logs")
    op.drop_index("ix_audit_logs_object_type", table_name="audit_logs")
    op.drop_index("ix_audit_logs_action", table_name="audit_logs")
    op.drop_index("ix_audit_logs_actor_subject", table_name="audit_logs")
    op.drop_table("audit_logs")

    op.drop_index("ix_signal_outcomes_created_at", table_name="signal_outcomes")
    op.drop_index("ix_signal_outcomes_outcome_status", table_name="signal_outcomes")
    op.drop_index("ix_signal_outcomes_signal_id", table_name="signal_outcomes")
    op.drop_table("signal_outcomes")

    op.drop_index("ix_signals_created_at", table_name="signals")
    op.drop_index("ix_signals_is_public", table_name="signals")
    op.drop_index("ix_signals_stance", table_name="signals")
    op.drop_index("ix_signals_symbol", table_name="signals")
    op.drop_index("ix_signals_asset_id", table_name="signals")
    op.drop_index("ix_signals_report_id", table_name="signals")
    op.drop_table("signals")

    op.drop_index("ix_reports_created_at", table_name="reports")
    op.drop_index("ix_reports_data_status", table_name="reports")
    op.drop_index("ix_reports_stance", table_name="reports")
    op.drop_index("ix_reports_symbol", table_name="reports")
    op.drop_index("ix_reports_asset_id", table_name="reports")
    op.drop_index("ix_reports_owner_subject", table_name="reports")
    op.drop_index("ix_reports_job_id", table_name="reports")
    op.drop_table("reports")

    op.drop_index("ix_agent_outputs_created_at", table_name="agent_outputs")
    op.drop_index("ix_agent_outputs_data_quality", table_name="agent_outputs")
    op.drop_index("ix_agent_outputs_agent_name", table_name="agent_outputs")
    op.drop_index("ix_agent_outputs_job_id", table_name="agent_outputs")
    op.drop_table("agent_outputs")

    op.drop_index("ix_analysis_jobs_status", table_name="analysis_jobs")
    op.drop_index("ix_analysis_jobs_symbol", table_name="analysis_jobs")
    op.drop_index("ix_analysis_jobs_asset_id", table_name="analysis_jobs")
    op.drop_index("ix_analysis_jobs_owner_subject", table_name="analysis_jobs")
    op.drop_index("ix_analysis_jobs_correlation_id", table_name="analysis_jobs")
    op.drop_index("ix_analysis_jobs_request_id", table_name="analysis_jobs")
    op.drop_table("analysis_jobs")

    op.drop_index("ix_assets_is_enabled", table_name="assets")
    op.drop_index("ix_assets_symbol", table_name="assets")
    op.drop_table("assets")
