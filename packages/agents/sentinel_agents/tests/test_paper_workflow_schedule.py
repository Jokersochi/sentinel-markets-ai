"""Guard the ordered, off-peak hourly PAPER workflow schedules.

These checks are configuration-only; they do not trigger actions or mutate ledgers.
"""

from __future__ import annotations

import re
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[4]


def _workflow_schedule(path: str) -> tuple[int, str]:
    source = (_REPO_ROOT / ".github" / "workflows" / path).read_text(encoding="utf-8")
    matches = re.findall(r'^    - cron: "([0-9]{1,2}) \\* \\* \\* \\*"$',
                         source, flags=re.MULTILINE)
    assert len(matches) == 1, f"expected one hourly UTC schedule in {path}"
    return int(matches[0]), source


def test_paper_market_snapshot_runs_before_paper_pilot_off_peak() -> None:
    snapshot_minute, snapshot = _workflow_schedule("paper-market-snapshot.yml")
    pilot_minute, pilot = _workflow_schedule("paper-pilot.yml")
    assert (snapshot_minute, pilot_minute) == (34, 35)
    assert "  workflow_dispatch:" in snapshot
    assert "  workflow_dispatch:" in pilot


def test_pilot_keeps_fail_closed_snapshot_handoff_and_ledger_publish() -> None:
    _, pilot = _workflow_schedule("paper-pilot.yml")
    assert 'PAPER_SNAPSHOT_HANDOFF_MAX_AGE_SECONDS: "120"' in pilot
    assert "PAPER_SNAPSHOT_SYNC_STATUS=stale_fail_closed" in pilot
    assert "Restore latest paper state" in pilot
    assert "Verify ledger and build state summary" in pilot
    assert "Publish latest paper state" in pilot
