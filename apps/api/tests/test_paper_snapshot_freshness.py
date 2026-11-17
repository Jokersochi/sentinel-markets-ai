from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.workers.paper_snapshot_freshness import evaluate_snapshot

NOW = datetime(2026, 8, 27, 20, 8, tzinfo=UTC)


def _payload(*, generated_age: int, market_open: bool, quote_ages: list[int]) -> dict[str, object]:
    quotes = {
        f"ETF{index}": {
            "asset_class": "etf",
            "timestamp": (NOW - timedelta(seconds=age)).isoformat(),
        }
        for index, age in enumerate(quote_ages)
    }
    return {
        "schema_version": 1,
        "generated_at": (NOW - timedelta(seconds=generated_age)).isoformat(),
        "market_open": market_open,
        "quotes": quotes,
    }


def test_open_market_snapshot_requires_enough_fresh_equity_quotes() -> None:
    result = evaluate_snapshot(
        _payload(generated_age=30, market_open=True, quote_ages=[30] * 11 + [121]),
        now=NOW,
        max_age_seconds=120,
        min_fresh_equity_quotes=12,
    )
    assert not result.ready
    assert result.reason == "insufficient_fresh_equity_quotes"
    assert result.fresh_equity_quotes == 11


def test_open_market_snapshot_accepts_fresh_75_percent_coverage() -> None:
    result = evaluate_snapshot(
        _payload(generated_age=30, market_open=True, quote_ages=[30] * 12),
        now=NOW,
        max_age_seconds=120,
        min_fresh_equity_quotes=12,
    )
    assert result.ready
    assert result.reason == "fresh_open_market_snapshot"
    assert result.fresh_equity_quotes == 12


def test_alpaca_unknown_taxonomy_still_counts_as_equity_freshness() -> None:
    payload = _payload(generated_age=30, market_open=True, quote_ages=[])
    payload["source"] = "alpaca_iex"
    payload["quotes"] = {
        f"SYM{index}": {
            "asset_class": "unknown",
            "timestamp": (NOW - timedelta(seconds=30)).isoformat(),
        }
        for index in range(12)
    }

    result = evaluate_snapshot(
        payload,
        now=NOW,
        max_age_seconds=120,
        min_fresh_equity_quotes=12,
    )

    assert result.ready
    assert result.reason == "fresh_open_market_snapshot"
    assert result.fresh_equity_quotes == 12


def test_closed_market_snapshot_only_needs_fresh_generation() -> None:
    result = evaluate_snapshot(
        _payload(generated_age=30, market_open=False, quote_ages=[]),
        now=NOW,
        max_age_seconds=120,
        min_fresh_equity_quotes=12,
    )
    assert result.ready
    assert result.reason == "fresh_closed_market_snapshot"


def test_stale_snapshot_is_never_ready() -> None:
    result = evaluate_snapshot(
        _payload(generated_age=121, market_open=False, quote_ages=[]),
        now=NOW,
        max_age_seconds=120,
        min_fresh_equity_quotes=12,
    )
    assert not result.ready
    assert result.reason == "snapshot_stale"


def test_future_generated_at_cannot_bypass_snapshot_freshness() -> None:
    result = evaluate_snapshot(
        _payload(generated_age=-61, market_open=False, quote_ages=[]),
        now=NOW,
        max_age_seconds=120,
        min_fresh_equity_quotes=12,
    )
    assert not result.ready
    assert result.reason == "snapshot_from_future"
    assert result.generated_age_seconds == -61


def test_future_dated_quotes_cannot_satisfy_equity_coverage() -> None:
    result = evaluate_snapshot(
        _payload(generated_age=30, market_open=True, quote_ages=[30] * 11 + [-61]),
        now=NOW,
        max_age_seconds=120,
        min_fresh_equity_quotes=12,
    )
    assert not result.ready
    assert result.reason == "insufficient_fresh_equity_quotes"
    assert result.fresh_equity_quotes == 11


def test_clock_skew_up_to_60_seconds_is_tolerated() -> None:
    closed = evaluate_snapshot(
        _payload(generated_age=-60, market_open=False, quote_ages=[]),
        now=NOW,
        max_age_seconds=120,
        min_fresh_equity_quotes=12,
    )
    open_market = evaluate_snapshot(
        _payload(generated_age=30, market_open=True, quote_ages=[-60] * 12),
        now=NOW,
        max_age_seconds=120,
        min_fresh_equity_quotes=12,
    )
    assert closed.ready
    assert open_market.ready
    assert open_market.fresh_equity_quotes == 12
