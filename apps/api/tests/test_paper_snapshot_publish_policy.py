from __future__ import annotations

import pytest

from scripts.refresh_paper_market_snapshot import _snapshot_publishable


def _payload(*, market_open: bool, quote_count: int) -> dict[str, object]:
    return {
        "market_open": market_open,
        "quotes": {f"SYM{index}": {"bid": 1.0, "ask": 1.01} for index in range(quote_count)},
        "observability": {},
    }


def test_closed_market_snapshot_can_publish_without_quotes() -> None:
    payload = _payload(market_open=False, quote_count=0)

    assert _snapshot_publishable(
        payload,
        expected_count=16,
        min_coverage_fraction=0.75,
    )


def test_open_market_partial_snapshot_publishes_above_coverage_floor() -> None:
    payload = _payload(market_open=True, quote_count=14)

    assert _snapshot_publishable(
        payload,
        expected_count=16,
        min_coverage_fraction=0.75,
    )
    observability = payload["observability"]
    assert isinstance(observability, dict)
    assert observability["coverage_fraction"] == pytest.approx(0.875)
    assert observability["minimum_required_symbols"] == 12


def test_open_market_partial_snapshot_fails_below_coverage_floor() -> None:
    payload = _payload(market_open=True, quote_count=11)

    assert not _snapshot_publishable(
        payload,
        expected_count=16,
        min_coverage_fraction=0.75,
    )


def test_invalid_coverage_floor_is_rejected() -> None:
    payload = _payload(market_open=True, quote_count=16)

    with pytest.raises(ValueError, match="min_coverage_fraction"):
        _snapshot_publishable(
            payload,
            expected_count=16,
            min_coverage_fraction=0.0,
        )
