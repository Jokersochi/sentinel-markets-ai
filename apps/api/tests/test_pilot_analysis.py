"""Tests for the API-facing pilot analysis adapter."""

from datetime import UTC, datetime

from app.services.pilot_analysis import analyze_pilot_decision
from sentinel_data.providers import MarketQuote


def test_adapter_defaults_to_hold_when_required_live_context_is_missing() -> None:
    now = datetime(2026, 8, 12, 16, 5, tzinfo=UTC)
    result = analyze_pilot_decision(
        symbol="BTC",
        quote=MarketQuote("BTC", 100_000.0, "coingecko", 2.0),
        quote_observed_at=now,
        headlines=None,
        news_observed_at=None,
        macro_snapshot=None,
        macro_observed_at=None,
        reconciliation_ok=True,
        daily_stop_active=False,
        drawdown_kill_switch=False,
        has_open_position=False,
        risk_observed_at=now,
        now=now,
    )

    assert result.action == "HOLD"
    assert result.quality == "UNAVAILABLE"
    assert result.analysis_json["paper_only"] is True
