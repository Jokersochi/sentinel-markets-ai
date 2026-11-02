from datetime import UTC, datetime
from pathlib import Path

from scripts.backup_postgres import _database_command, backup_filename, sha256_file


def test_backup_filename_is_utc_and_sortable() -> None:
    now = datetime(2026, 8, 12, 21, 30, tzinfo=UTC)

    assert backup_filename(now) == "sentinel-paper-20260812T213000Z.dump"


def test_database_command_keeps_password_out_of_process_arguments() -> None:
    command, environment = _database_command(
        "postgresql+asyncpg://sentinel:secret@postgres:5432/sentinel_markets"
    )

    assert "secret" not in " ".join(command)
    assert environment["PGPASSWORD"] == "secret"
    assert command[-1] == "sentinel_markets"


def test_sha256_file(tmp_path: Path) -> None:
    source = tmp_path / "backup.dump"
    source.write_bytes(b"sentinel-paper")

    assert sha256_file(source) == "702c9cea67e0989942842c9bf80b6ded3dd1dad5229917955c5717afa2616cba"
