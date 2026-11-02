"""Portable Alembic smoke test for the paper-trading migration."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text


def test_paper_migration_upgrades_and_downgrades_sqlite(tmp_path: Path) -> None:
    database = tmp_path / "paper-migration.db"
    config = Config("apps/api/alembic.ini")
    config.set_main_option("script_location", str(Path("apps/api/app/alembic").resolve()))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database.as_posix()}")

    command.upgrade(config, "head")
    engine = create_engine(f"sqlite:///{database.as_posix()}")
    tables = set(inspect(engine).get_table_names())
    assert {
        "paper_accounts",
        "paper_orders",
        "paper_fills",
        "paper_ledger_entries",
        "paper_pilot_decisions",
        "paper_pilot_postmortems",
    } <= tables

    command.downgrade(config, "base")
    assert "paper_accounts" not in set(inspect(engine).get_table_names())
    engine.dispose()


def test_legacy_owner_revision_preserves_data_and_adds_runtime(tmp_path: Path) -> None:
    database = tmp_path / "legacy.db"
    config = Config("apps/api/alembic.ini")
    config.set_main_option("script_location", str(Path("apps/api/app/alembic").resolve()))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database.as_posix()}")
    command.upgrade(config, "001")
    script = ScriptDirectory.from_config(config)
    revision = script.get_revision("006")
    assert revision is not None
    engine = create_engine(f"sqlite:///{database.as_posix()}")
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            revision.module._create_owner_tables()
        connection.execute(
            text(
                "INSERT INTO paper_risk_profiles "
                "(id, name, version, initial_capital_usd, daily_stop_usd, max_drawdown_usd, "
                "max_position_percent, max_open_positions, commission_bps, "
                "slippage_bps, created_at) "
                "VALUES (1, 'legacy', 1, 1000, 100, 150, 20, 3, 10, 10, '2026-01-01')"
            )
        )
        connection.execute(text("UPDATE alembic_version SET version_num = '002'"))

    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert (
            connection.scalar(text("SELECT name FROM paper_risk_profiles WHERE id = 1")) == "legacy"
        )
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "006"
    assert set(inspect(engine).get_table_names()) >= revision.module.RUNTIME_TABLES
    engine.dispose()


def test_partial_owner_schema_stops_without_removing_data(tmp_path: Path) -> None:
    database = tmp_path / "partial.db"
    config = Config("apps/api/alembic.ini")
    config.set_main_option("script_location", str(Path("apps/api/app/alembic").resolve()))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database.as_posix()}")
    command.upgrade(config, "005")
    engine = create_engine(f"sqlite:///{database.as_posix()}")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE paper_accounts (id INTEGER PRIMARY KEY)"))
        connection.execute(text("INSERT INTO paper_accounts VALUES (7)"))
    with pytest.raises(RuntimeError, match="Partial PAPER schema"):
        command.upgrade(config, "head")
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT id FROM paper_accounts")) == 7
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "005"
    engine.dispose()
