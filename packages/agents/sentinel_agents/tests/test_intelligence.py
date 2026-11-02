"""Safety-focused tests for paper pilot intelligence."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from sentinel_agents import (
    Availability,
    MacroInput,
    NewsInput,
    PilotIntelligenceOrchestrator,
    PriceInput,
    RiskInput,
)
from sentinel_data.providers import MacroSnapshot, MarketQuote, NewsItem

NOW = datetime(2026, 8, 12, 16, 5, tzinfo=UTC)


def _price(change: float, *, source: str = "finnhub", age: int = 5) -> PriceInput:
    return PriceInput(
        quote=MarketQuote("AAPL", 200.0, source, change),
        observed_at=NOW - timedelta(seconds=age),
    )


def _news(*titles: str, source: str = "reuters", age: int = 30) -> NewsInput:
    return NewsInput(
        items=[NewsItem(title, source) for title in titles],
        observed_at=NOW - timedelta(seconds=age),
    )


def _macro(*, bearish: bool = False, source: str = "fred", age: int = 60) -> MacroInput:
    snapshot = (
        MacroSnapshot(dxy=113.0, us10y=5.6, vix=32.0, source=source)
        if bearish
        else MacroSnapshot(dxy=104.0, us10y=4.2, vix=18.0, source=source)
    )
    return MacroInput(snapshot=snapshot, observed_at=NOW - timedelta(seconds=age))


def _risk(
    *,
    has_position: bool = False,
    daily_stop: bool = False,
    kill_switch: bool = False,
    reconciliation_ok: bool = True,
) -> RiskInput:
    return RiskInput(
        reconciliation_ok=reconciliation_ok,
        daily_stop_active=daily_stop,
        drawdown_kill_switch=kill_switch,
        has_open_position=has_position,
        observed_at=NOW - timedelta(seconds=1),
    )


def test_demo_evidence_fails_closed_to_unavailable_hold() -> None:
    result = PilotIntelligenceOrchestrator().analyze(
        symbol="AAPL",
        price=_price(5.0, source="mock"),
        news=_news("Strong rally growth", "Optimism rise", source="demo"),
        macro=_macro(source="mock"),
        risk=_risk(),
        now=NOW,
    )

    assert result.action == "HOLD"
    assert result.quality == "UNAVAILABLE"
    assert result.availability is Availability.UNAVAILABLE
    synthesis = result.analysis["synthesis"]
    assert isinstance(synthesis, dict)
    assert synthesis["source"] == "deterministic-consensus"
    assert result.analysis["paper_only"] is True
    evidence = result.analysis["evidence"]
    assert isinstance(evidence, dict)
    assert evidence["price"]["availability"] == Availability.DEMO.value


@pytest.mark.parametrize(
    ("price", "news", "macro"),
    [
        (PriceInput(quote=None, observed_at=None), _news("Strong rally growth"), _macro()),
        (_price(5.0, age=61), _news("Strong rally growth"), _macro()),
        (_price(5.0), NewsInput(items=None, observed_at=None), _macro()),
        (_price(5.0), _news("Strong rally growth"), MacroInput(None, None)),
    ],
)
def test_missing_or_stale_required_evidence_fails_closed(
    price: PriceInput, news: NewsInput, macro: MacroInput
) -> None:
    result = PilotIntelligenceOrchestrator().analyze(
        symbol="AAPL", price=price, news=news, macro=macro, risk=_risk(), now=NOW
    )

    assert result.action == "HOLD"
    assert result.quality == "UNAVAILABLE"


def test_unanimous_fresh_live_bullish_evidence_can_produce_buy() -> None:
    result = PilotIntelligenceOrchestrator().analyze(
        symbol="AAPL",
        price=_price(5.0),
        news=_news("Strong growth rally", "Optimism rise improve"),
        macro=_macro(),
        risk=_risk(),
        now=NOW,
    )

    assert result.action == "BUY"
    assert result.quality == "A"
    assert result.availability is Availability.LIVE
    assert "paper" in str(result.analysis["disclaimer"]).lower()
    json.dumps(result.analysis)


def test_unanimous_fresh_live_bearish_evidence_can_reduce_position() -> None:
    result = PilotIntelligenceOrchestrator().analyze(
        symbol="AAPL",
        price=_price(-5.0),
        news=_news("Weak decline selloff", "Risk downgrade fall"),
        macro=_macro(bearish=True),
        risk=_risk(has_position=True, daily_stop=True),
        now=NOW,
    )

    assert result.action == "SELL"
    assert result.quality == "A"


def test_sell_is_never_emitted_without_an_open_position() -> None:
    result = PilotIntelligenceOrchestrator().analyze(
        symbol="AAPL",
        price=_price(-5.0),
        news=_news("Weak decline selloff", "Risk downgrade fall"),
        macro=_macro(bearish=True),
        risk=_risk(),
        now=NOW,
    )

    assert result.action == "HOLD"
    assert result.quality == "C"


def test_reconciliation_block_prevents_directional_action() -> None:
    result = PilotIntelligenceOrchestrator().analyze(
        symbol="AAPL",
        price=_price(5.0),
        news=_news("Strong growth rally", "Optimism rise improve"),
        macro=_macro(),
        risk=_risk(reconciliation_ok=False),
        now=NOW,
    )

    assert result.action == "HOLD"
    assert result.quality == "C"
    assert "risk" in result.reason.lower()
