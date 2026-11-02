"""API-layer adapter for fail-closed paper pilot intelligence."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sentinel_agents import (
    MacroInput,
    NewsInput,
    PilotIntelligenceOrchestrator,
    PriceInput,
    RiskInput,
)
from sentinel_data.providers import MacroSnapshot, MarketQuote, NewsItem


@dataclass(frozen=True)
class PilotAnalysisResult:
    """Fields suitable for an auditable PilotDecision record."""

    action: str
    quality: str
    reason: str
    analysis_json: dict[str, object]


def analyze_pilot_decision(
    *,
    symbol: str,
    quote: MarketQuote | None,
    quote_observed_at: datetime | None,
    headlines: Sequence[NewsItem] | None,
    news_observed_at: datetime | None,
    macro_snapshot: MacroSnapshot | None,
    macro_observed_at: datetime | None,
    reconciliation_ok: bool,
    daily_stop_active: bool,
    drawdown_kill_switch: bool,
    has_open_position: bool,
    risk_observed_at: datetime | None,
    now: datetime | None = None,
) -> PilotAnalysisResult:
    """Return a deterministic paper-only analysis without placing an order."""

    decision = PilotIntelligenceOrchestrator().analyze(
        symbol=symbol,
        price=PriceInput(quote=quote, observed_at=quote_observed_at),
        news=NewsInput(items=headlines, observed_at=news_observed_at),
        macro=MacroInput(snapshot=macro_snapshot, observed_at=macro_observed_at),
        risk=RiskInput(
            reconciliation_ok=reconciliation_ok,
            daily_stop_active=daily_stop_active,
            drawdown_kill_switch=drawdown_kill_switch,
            has_open_position=has_open_position,
            observed_at=risk_observed_at,
        ),
        now=now,
    )
    return PilotAnalysisResult(
        action=decision.action,
        quality=decision.quality,
        reason=decision.reason,
        analysis_json=decision.analysis,
    )
