"""Create and verify an append-only PostgreSQL paper database backup."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote, urlsplit


def backup_filename(now: datetime) -> str:
    """Return a sortable UTC backup filename."""
    return f"sentinel-paper-{now.astimezone(UTC):%Y%m%dT%H%M%SZ}.dump"


def sha256_file(path: Path) -> str:
    """Hash a backup without loading it into memory."""
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _database_command(database_url: str) -> tuple[list[str], dict[str, str]]:
    normalized = database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    parsed = urlsplit(normalized)
    if parsed.scheme not in {"postgres", "postgresql"} or not parsed.hostname:
        raise ValueError("DATABASE_URL must be a PostgreSQL URL")
    database = parsed.path.lstrip("/")
    if not database:
        raise ValueError("DATABASE_URL must include a database name")
    command = [
        "pg_dump",
        "--format=custom",
        "--no-owner",
        "--no-acl",
        "--host",
        parsed.hostname,
        "--port",
        str(parsed.port or 5432),
        "--username",
        unquote(parsed.username or ""),
        "--dbname",
        unquote(database),
    ]
    environment = os.environ.copy()
    if parsed.password:
        environment["PGPASSWORD"] = unquote(parsed.password)
    return command, environment


def create_backup(*, database_url: str, backup_dir: Path, now: datetime) -> dict[str, object]:
    """Run pg_dump, verify its archive and atomically publish it."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    destination = backup_dir / backup_filename(now)
    temporary = destination.with_suffix(".dump.tmp")
    command, environment = _database_command(database_url)
    try:
        subprocess.run(
            [*command, "--file", str(temporary)],
            env=environment,
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            ["pg_restore", "--list", str(temporary)],
            env=environment,
            check=True,
            capture_output=True,
            text=True,
        )
        digest = sha256_file(temporary)
        temporary.replace(destination)
        checksum_path = destination.with_suffix(".dump.sha256")
        checksum_path.write_text(f"{digest}  {destination.name}\n", encoding="utf-8")
        return {
            "status": "verified",
            "path": str(destination),
            "sha256": digest,
            "bytes": destination.stat().st_size,
            "created_at": now.astimezone(UTC).isoformat(),
        }
    finally:
        temporary.unlink(missing_ok=True)


def main() -> None:
    """CLI entrypoint; never logs credentials."""
    database_url = os.getenv("DATABASE_URL", "")
    if not database_url:
        raise SystemExit("DATABASE_URL is required")
    backup_dir = Path(os.getenv("PAPER_BACKUP_DIR", "backups")).resolve()
    result = create_backup(database_url=database_url, backup_dir=backup_dir, now=datetime.now(UTC))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
