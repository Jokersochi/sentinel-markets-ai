"""Run the API locally with monorepo packages on the import path."""

from __future__ import annotations

import sys
from argparse import ArgumentParser, Namespace
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
IMPORT_PATHS = [
    ROOT,
    ROOT / "apps" / "api",
    ROOT / "apps" / "bot",
    ROOT / "packages" / "agents",
    ROOT / "packages" / "data_providers",
    ROOT / "packages" / "shared",
]


def parse_args() -> Namespace:
    parser = ArgumentParser(description="Run the Sentinel Markets AI API locally.")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", default=8000, type=int)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    load_dotenv(ROOT / ".env", override=False)

    for path in reversed(IMPORT_PATHS):
        sys.path.insert(0, str(path))

    uvicorn.run(
        "app.main:create_app",
        factory=True,
        host=args.host,
        port=args.port,
    )


if __name__ == "__main__":
    main()
