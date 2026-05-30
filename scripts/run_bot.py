"""Run the Telegram bot locally with monorepo packages on the import path."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMPORT_PATHS = [
    ROOT / "apps" / "bot",
    ROOT / "packages" / "shared",
]


def main() -> None:
    """Start the Telegram bot entrypoint."""

    for path in reversed(IMPORT_PATHS):
        sys.path.insert(0, str(path))

    from bot.main import main as run_bot

    run_bot()


if __name__ == "__main__":
    main()
