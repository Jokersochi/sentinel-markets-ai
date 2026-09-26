"""Run the paper-pilot worker locally with its monorepo import root."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "worker"))

from worker.main import main  # noqa: E402, I001


if __name__ == "__main__":
    main()
