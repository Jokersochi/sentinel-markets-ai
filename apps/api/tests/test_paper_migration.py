"""Portable Alembic smoke test for the paper-trading migration."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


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
