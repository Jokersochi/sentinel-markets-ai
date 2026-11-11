"""Read-only, post-policy forward cohort comparison for PAPER research.

Only matched immutable entry/exit events inside the same UTC run window count.
Neither this report nor its stress scenarios replay strategy decisions or mutate a ledger.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from math import isfinite
from typing import Any

from sentinel_agents.runtime.models import MarketObservation

VERSIONS = ("v3.5", "v2.1", "v2.5", "v2.7")
CUTOFF_UTC = datetime(2026, 11, 3, 0, 23, 11, tzinfo=UTC)
MIN_CLOSED_TRADES = 100
CLOSE_TYPES = frozenset({"SIGNAL_CLOSE", "STOP_CLOSE", "RISK_PROTECTION_CLOSE"})


def compare_forward_cohort(
    events: Sequence[dict[str, Any]],
    histories: Mapping[str, Sequence[MarketObservation]],
    run_starts: Sequence[datetime],
) -> dict[str, Any]:
    """Compare only post-cooldown cycles, matched entries and immutable net exits."""

    runs = sorted(_utc(value) for value in run_starts if _utc(value) > CUTOFF_UTC)
    if not runs:
        return {
            "status": "NO_POST_POLICY_RUNS",
            "promotion_ready": False,
            "source": "immutable_paper_ledger_and_runtime_runs",
            "policy_cutover_utc": CUTOFF_UTC.isoformat(),
            "reason": "No completed runtime observation after the v3.5 cooldown merge.",
        }

    start, end = runs[0], runs[-1]
    active: dict[tuple[str, str], dict[str, Any]] = {}
    matched: dict[str, list[dict[str, Any]]] = {version: [] for version in VERSIONS}
    excluded: dict[str, dict[str, int]] = {
        version: {
            "close_without_open": 0,
            "pre_window_entry": 0,
            "invalid_close": 0,
            "duplicate_open": 0,
        }
        for version in VERSIONS
    }
    cooldown_blocks = 0

    for event in events:
        version = str(event.get("version", ""))
        if version not in VERSIONS:
            continue
        timestamp = _utc(event["timestamp"])
        if timestamp > end:
            continue
        payload = event.get("payload")
        if not isinstance(payload, dict):
            continue
        event_type = str(event.get("event_type", ""))
        if version == "v3.5" and event_type == "ENTRY_COOLDOWN_BLOCKED":
            if start <= timestamp:
                cooldown_blocks += 1
            continue

        symbol = payload.get("symbol")
        if not isinstance(symbol, str) or not symbol:
            continue
        key = (version, symbol)
        if event_type == "OPEN":
            if key in active:
                excluded[version]["duplicate_open"] += 1
            active[key] = event
            continue
        if event_type not in CLOSE_TYPES:
            continue
        entry = active.pop(key, None)
        if timestamp < start:
            continue
        if entry is None:
            excluded[version]["close_without_open"] += 1
            continue
        entry_time = _utc(entry["timestamp"])
        if entry_time < start:
            excluded[version]["pre_window_entry"] += 1
            continue
        net = _finite(payload.get("realized_pnl"))
        if net is None:
            excluded[version]["invalid_close"] += 1
            continue
        fees = _finite(payload.get("total_fees"))
        if fees is None:
            entry_fee = _finite(payload.get("entry_fee"))
            exit_fee = _finite(payload.get("exit_fee"))
            if entry_fee is not None and exit_fee is not None:
                fees = entry_fee + exit_fee

        entry_payload = entry.get("payload")
        if not isinstance(entry_payload, dict):
            excluded[version]["invalid_close"] += 1
            continue
        delayed = _delayed_net(
            entry_payload, payload, entry_time, timestamp, histories.get(symbol, ())
        )
        matched[version].append(
            {
                "net": net,
                "fees": fees,
                "delayed_net": delayed,
                "entry_regime": entry_payload.get("entry_regime"),
                "entry_timestamp": entry_time.isoformat(),
                "close_timestamp": timestamp.isoformat(),
            }
        )

    cohort: dict[str, dict[str, Any]] = {}
    for version in VERSIONS:
        trades = matched[version]
        profits = sum(float(trade["net"]) for trade in trades if trade["net"] > 0)
        losses = -sum(float(trade["net"]) for trade in trades if trade["net"] < 0)
        total = sum(float(trade["net"]) for trade in trades)
        known_fees = [float(t["fees"]) for t in trades if t["fees"] is not None]
        delayed_values = [
            float(t["delayed_net"]) for t in trades if t["delayed_net"] is not None
        ]
        regimes = sorted(
            {
                str(t["entry_regime"])
                for t in trades
                if isinstance(t["entry_regime"], str) and t["entry_regime"]
            }
        )
        cohort[version] = {
            "closed_trades": len(trades),
            "realized_net_pnl_usd": total,
            "profit_factor": profits / losses if losses > 0 else None,
            "gross_profit_usd": profits,
            "gross_loss_usd": losses,
            "wins": sum(t["net"] > 0 for t in trades),
            "losses": sum(t["net"] < 0 for t in trades),
            "cost_x2_pnl_usd": total - sum(known_fees) if len(known_fees) == len(trades) else None,
            "cost_x2_eligible_trades": len(known_fees),
            "delay_pnl_usd": (
                sum(delayed_values) if len(delayed_values) == len(trades) else None
            ),
            "delay_eligible_trades": len(delayed_values),
            "entry_regimes": regimes,
            "excluded_events": excluded[version],
            "unclosed_in_window": sum(
                key[0] == version and _utc(event["timestamp"]) >= start
                for key, event in active.items()
            ),
        }

    v35 = cohort["v3.5"]
    random = cohort["v2.7"]
    reasons: list[str] = []
    if v35["closed_trades"] < MIN_CLOSED_TRADES:
        reasons.append("insufficient_post_policy_closed_trades")
    if v35["realized_net_pnl_usd"] <= 0:
        reasons.append("not_positive_vs_cash")
    if random["closed_trades"] == 0:
        reasons.append("random_comparator_has_no_matched_closes")
    elif v35["realized_net_pnl_usd"] <= random["realized_net_pnl_usd"]:
        reasons.append("not_positive_vs_random")
    if v35["cost_x2_pnl_usd"] is None or v35["cost_x2_pnl_usd"] <= 0:
        reasons.append("cost_x2_not_positive_or_incomplete")
    if v35["delay_pnl_usd"] is None or v35["delay_pnl_usd"] <= 0:
        reasons.append("delay_not_positive_or_incomplete")
    if len(v35["entry_regimes"]) < 2:
        reasons.append("insufficient_regime_coverage")
    if any(v35["excluded_events"].values()):
        reasons.append("v35_ledger_reconciliation_incomplete")
    if not reasons:
        reasons.append("requires_independent_drawdown_and_uncertainty_review")

    return {
        "status": "OBSERVED_INSUFFICIENT" if reasons else "OBSERVED",
        "source": "immutable_paper_ledger_and_runtime_runs",
        "policy_cutover_utc": CUTOFF_UTC.isoformat(),
        "cohort_start_utc": start.isoformat(),
        "cohort_end_utc": end.isoformat(),
        "shared_runtime_cycles": len(runs),
        "versions": cohort,
        "cash_baseline_realized_pnl_usd": 0.0,
        "v35_cooldown_block_events": cooldown_blocks,
        "promotion_ready": False,
        "promotion_blockers": reasons,
        "minimum_closed_trades_predeclared": MIN_CLOSED_TRADES,
        "coverage": (
            "Same persisted runtime cycles and UTC window; only trades opened and "
            "closed after the cutover count. Different strategy entry timing, holding "
            "periods and market exposure remain material. Open positions and closes "
            "of pre-window entries are excluded, not estimated."
        ),
        "stress_method": (
            "COSTx2 subtracts one additional recorded round-trip commission amount. "
            "DELAY substitutes the first later observed bid/ask for both entry and exit "
            "at fixed quantity and commission; it is diagnostic, not replayed execution. "
            "Incomplete stress inputs remain null."
        ),
        "safety": "PAPER-only read model. No promotion, order routing, backfill or ledger changes.",
    }


def _delayed_net(
    entry: dict[str, Any],
    close: dict[str, Any],
    entry_at: datetime,
    close_at: datetime,
    history: Sequence[MarketObservation],
) -> float | None:
    side = entry.get("side")
    quantity = _finite(entry.get("quantity"))
    fees = _finite(close.get("total_fees"))
    if fees is None:
        entry_fee = _finite(close.get("entry_fee"))
        exit_fee = _finite(close.get("exit_fee"))
        if entry_fee is not None and exit_fee is not None:
            fees = entry_fee + exit_fee
    if side not in {"long", "short"} or quantity is None or quantity <= 0 or fees is None:
        return None
    entry_quote = next((obs for obs in history if _utc(obs.captured_at) > entry_at), None)
    close_quote = next((obs for obs in history if _utc(obs.captured_at) > close_at), None)
    if entry_quote is None or close_quote is None:
        return None
    if side == "long":
        return quantity * (close_quote.bid - entry_quote.ask) - fees
    return quantity * (entry_quote.bid - close_quote.ask) - fees


def _utc(value: object) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _finite(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if isfinite(number) else None
