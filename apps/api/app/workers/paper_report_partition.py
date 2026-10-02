"""Partition the persisted paper scoreboard into main and research groups."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from sentinel_agents.lab import SPECS


def partition_report(payload: dict[str, Any]) -> dict[str, Any]:
    strategies = payload.get("strategies")
    if not isinstance(strategies, list):
        raise ValueError("paper report strategies must be a list")

    main: list[dict[str, Any]] = []
    research: list[dict[str, Any]] = []
    for raw in strategies:
        if not isinstance(raw, dict):
            raise ValueError("paper report strategy entry must be an object")
        item = dict(raw)
        version = str(item.get("version", ""))
        spec = SPECS.get(version)
        group = spec.group if spec is not None else "unknown"
        item["group"] = group
        if group == "main":
            main.append(item)
        elif group == "research":
            research.append(item)

    activity_versions = {"v2.9", "v3.7", "v3.8", "v3.9"}
    activity = [item for item in research if item.get("version") in activity_versions]

    payload["strategies"] = [*main, *research]
    payload["main_strategies"] = main
    payload["research_strategies"] = research
    payload["activity_challengers"] = activity
    payload["leader"] = main[0]["version"] if main else None
    payload["research_leader"] = research[0]["version"] if research else None
    payload["activity_leader"] = activity[0]["version"] if activity else None
    payload["main_strategy_count"] = len(main)
    payload["research_strategy_count"] = len(research)
    payload["activity_challenger_count"] = len(activity)
    return payload


def partition_report_file(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("paper report root must be an object")
    partitioned = partition_report(payload)
    path.write_text(json.dumps(partitioned, indent=2, sort_keys=True), encoding="utf-8")
    return partitioned


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Partition Sentinel paper scoreboard")
    parser.add_argument("--input", required=True, type=Path)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    partition_report_file(args.input)


if __name__ == "__main__":
    main()
