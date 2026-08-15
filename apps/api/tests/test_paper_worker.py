from pathlib import Path

from sqlalchemy import create_engine, inspect

from app.core.config import Settings
from app.workers.paper_runtime import build_runtime


def test_build_runtime_can_initialize_sqlite_pilot_schema(tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'paper-pilot.db'}"
    settings = Settings(database_url=database_url, cors_origins=["https://example.test"])

    _, ledger, store = build_runtime(settings, create_schema=True)
    engine = create_engine(database_url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert {
            "paper_ledger_events",
            "paper_account_state",
            "paper_market_snapshots",
            "paper_runtime_runs",
        } <= tables
    finally:
        engine.dispose()
        ledger.close()
        store.close()
