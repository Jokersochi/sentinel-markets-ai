"""Deterministic, fail-closed intelligence for the paper pilot.

This module produces analysis evidence only. It deliberately has no broker,
order, account, or execution dependencies.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from sentinel_data.providers import MacroSnapshot, MarketQuote, NewsItem

Action = Literal["HOLD", "BUY", "SELL"]
SignalQuality = Literal["A", "B", "C", "UNAVAILABLE"]

DEMO_SOURCES = frozenset({"demo", "mock", "fixture", "test"})
POSITIVE_NEWS_TERMS = frozenset(
    {"advance", "beat", "growth", "improve", "optimism", "rally", "rise", "strong"}
)
NEGATIVE_NEWS_TERMS = frozenset(
    {"crisis", "decline", "downgrade", "fall", "loss", "risk", "selloff", "weak"}
)


class Availability(StrEnum):
    """Whether evidence is safe to use in an automated paper decision."""

    LIVE = "LIVE"
    STALE = "STALE"
    DEMO = "DEMO"
    UNAVAILABLE = "UNAVAILABLE"


class Freshness(StrEnum):
    """Human-readable freshness state for audit output."""

    FRESH = "FRESH"
    STALE = "STALE"
    UNKNOWN = "UNKNOWN"


class Signal(StrEnum):
    """Normalized evidence direction."""

    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"
    CLEAR = "CLEAR"
    REDUCE_ONLY = "REDUCE_ONLY"
    BLOCKED = "BLOCKED"


@dataclass(frozen=True)
class TimedEvidence:
    """Timestamp attached outside legacy provider value objects."""

    observed_at: datetime | None


@dataclass(frozen=True)
class PriceInput(TimedEvidence):
    """Existing market quote plus its provider observation time."""

    quote: MarketQuote | None


@dataclass(frozen=True)
class NewsInput(TimedEvidence):
    """Existing news values plus the time the provider observed them."""

    items: Sequence[NewsItem] | None


@dataclass(frozen=True)
class MacroInput(TimedEvidence):
    """Existing macro value plus its provider observation time."""

    snapshot: MacroSnapshot | None


@dataclass(frozen=True)
class RiskInput(TimedEvidence):
    """Server-owned paper risk state used only to constrain synthesis."""

    reconciliation_ok: bool
    daily_stop_active: bool
    drawdown_kill_switch: bool
    has_open_position: bool
    source: str = "server-risk"


@dataclass(frozen=True)
class AgentEvidence:
    """Auditable output shared by all five intelligence agents."""

    agent: str
    source: str
    observed_at: datetime | None
    age_seconds: float | None
    freshness: Freshness
    availability: Availability
    signal: Signal
    confidence: float
    summary: str

    def as_json(self) -> dict[str, object]:
        """Return a JSON-serializable audit representation."""

        return {
            "agent": self.agent,
            "source": self.source,
            "observed_at": self.observed_at.isoformat() if self.observed_at else None,
            "age_seconds": self.age_seconds,
            "freshness": self.freshness.value,
            "availability": self.availability.value,
            "signal": self.signal.value,
            "confidence": self.confidence,
            "summary": self.summary,
        }


@dataclass(frozen=True)
class PilotIntelligenceDecision:
    """Paper-only synthesis result; it never executes an order."""

    action: Action
    quality: SignalQuality
    reason: str
    source: str
    observed_at: datetime
    freshness: Freshness
    availability: Availability
    analysis: dict[str, object]


class PriceAgent:
    """Evaluate direction from a live, timestamped quote."""

    def __init__(self, max_age_seconds: int = 60) -> None:
        self._max_age_seconds = max_age_seconds

    def analyze(self, value: PriceInput, *, now: datetime) -> AgentEvidence:
        quote = value.quote
        if quote is None:
            return _unavailable("price", "none", "Live price evidence is unavailable")
        status = _status(quote.source, value.observed_at, now, self._max_age_seconds)
        if quote.price <= 0:
            return _unavailable("price", quote.source, "Provider returned a non-positive price")
        signal = Signal.NEUTRAL
        confidence = 0.60
        if quote.change_percent_24h >= 1.0:
            signal = Signal.BULLISH
            confidence = min(0.90, 0.70 + quote.change_percent_24h / 100)
        elif quote.change_percent_24h <= -1.0:
            signal = Signal.BEARISH
            confidence = min(0.90, 0.70 + abs(quote.change_percent_24h) / 100)
        return _evidence(
            agent="price",
            source=quote.source,
            observed_at=value.observed_at,
            status=status,
            signal=signal,
            confidence=confidence,
            summary=f"{quote.symbol} 24h change is {quote.change_percent_24h:.2f}%",
        )


class NewsAgent:
    """Score live headlines with a small deterministic vocabulary."""

    def __init__(self, max_age_seconds: int = 900) -> None:
        self._max_age_seconds = max_age_seconds

    def analyze(self, value: NewsInput, *, now: datetime) -> AgentEvidence:
        items = list(value.items or [])
        if not items:
            return _unavailable("news", "none", "Live news evidence is unavailable")
        sources = {item.source.strip().lower() for item in items}
        source = ",".join(sorted(sources))
        status = _status(source, value.observed_at, now, self._max_age_seconds, sources=sources)
        positive = _term_hits(items, POSITIVE_NEWS_TERMS)
        negative = _term_hits(items, NEGATIVE_NEWS_TERMS)
        signal = Signal.NEUTRAL
        if positive >= 2 and positive > negative:
            signal = Signal.BULLISH
        elif negative >= 2 and negative > positive:
            signal = Signal.BEARISH
        confidence = min(0.85, 0.55 + abs(positive - negative) * 0.08)
        return _evidence(
            agent="news",
            source=source,
            observed_at=value.observed_at,
            status=status,
            signal=signal,
            confidence=confidence,
            summary=f"Scored {len(items)} headlines: positive={positive}, negative={negative}",
        )


class MacroAgent:
    """Apply conservative deterministic thresholds to live macro context."""

    def __init__(self, max_age_seconds: int = 3600) -> None:
        self._max_age_seconds = max_age_seconds

    def analyze(self, value: MacroInput, *, now: datetime) -> AgentEvidence:
        snapshot = value.snapshot
        if snapshot is None:
            return _unavailable("macro", "none", "Live macro evidence is unavailable")
        status = _status(snapshot.source, value.observed_at, now, self._max_age_seconds)
        if snapshot.dxy <= 0 or snapshot.us10y < 0 or snapshot.vix <= 0:
            return _unavailable("macro", snapshot.source, "Macro snapshot contains invalid values")
        signal = Signal.NEUTRAL
        confidence = 0.60
        if snapshot.vix <= 20 and snapshot.dxy <= 107 and snapshot.us10y <= 5:
            signal = Signal.BULLISH
            confidence = 0.76
        elif snapshot.vix >= 30 or snapshot.dxy >= 112 or snapshot.us10y >= 5.5:
            signal = Signal.BEARISH
            confidence = 0.78
        return _evidence(
            agent="macro",
            source=snapshot.source,
            observed_at=value.observed_at,
            status=status,
            signal=signal,
            confidence=confidence,
            summary=(f"DXY={snapshot.dxy:.2f}, US10Y={snapshot.us10y:.2f}, VIX={snapshot.vix:.2f}"),
        )


class RiskAgent:
    """Represent server-side controls without making an order decision."""

    def __init__(self, max_age_seconds: int = 30) -> None:
        self._max_age_seconds = max_age_seconds

    def analyze(self, value: RiskInput, *, now: datetime) -> AgentEvidence:
        status = _status(value.source, value.observed_at, now, self._max_age_seconds)
        signal = Signal.CLEAR
        summary = "Paper risk controls permit a new position"
        if not value.reconciliation_ok:
            signal = Signal.BLOCKED
            summary = "Reconciliation blocks risk-increasing decisions"
        elif value.daily_stop_active or value.drawdown_kill_switch:
            signal = Signal.REDUCE_ONLY if value.has_open_position else Signal.BLOCKED
            summary = "Paper risk limits allow only exposure reduction"
        return _evidence(
            agent="risk",
            source=value.source,
            observed_at=value.observed_at,
            status=status,
            signal=signal,
            confidence=1.0,
            summary=summary,
        )


class SynthesisAgent:
    """Fail closed unless every required input is live and fresh."""

    def analyze(
        self,
        *,
        symbol: str,
        evidence: Sequence[AgentEvidence],
        has_open_position: bool,
        now: datetime,
    ) -> PilotIntelligenceDecision:
        evidence_by_agent = {item.agent: item for item in evidence}
        required = ("price", "news", "macro", "risk")
        unsafe = [
            name
            for name in required
            if name not in evidence_by_agent
            or evidence_by_agent[name].availability is not Availability.LIVE
            or evidence_by_agent[name].freshness is not Freshness.FRESH
        ]
        analysis = {
            "symbol": symbol.upper(),
            "paper_only": True,
            "generated_at": _as_utc(now).isoformat(),
            "evidence": {item.agent: item.as_json() for item in evidence},
            "disclaimer": "System-generated paper analysis; not personalized financial advice.",
        }
        if unsafe:
            analysis["synthesis"] = _synthesis_json(
                now, Availability.UNAVAILABLE, Freshness.UNKNOWN
            )
            return PilotIntelligenceDecision(
                action="HOLD",
                quality="UNAVAILABLE",
                reason="Required live/fresh evidence is unavailable: " + ", ".join(unsafe),
                source="deterministic-consensus",
                observed_at=_as_utc(now),
                freshness=Freshness.UNKNOWN,
                availability=Availability.UNAVAILABLE,
                analysis=analysis,
            )

        price = evidence_by_agent["price"].signal
        news = evidence_by_agent["news"].signal
        macro = evidence_by_agent["macro"].signal
        risk = evidence_by_agent["risk"].signal
        directional = (price, news, macro)
        analysis["synthesis"] = _synthesis_json(now, Availability.LIVE, Freshness.FRESH)
        if risk is Signal.CLEAR and directional == (
            Signal.BULLISH,
            Signal.BULLISH,
            Signal.BULLISH,
        ):
            return PilotIntelligenceDecision(
                action="BUY",
                quality=_directional_quality(evidence),
                reason="All required live/fresh evidence is conservatively bullish",
                source="deterministic-consensus",
                observed_at=_as_utc(now),
                freshness=Freshness.FRESH,
                availability=Availability.LIVE,
                analysis=analysis,
            )
        if (
            has_open_position
            and risk in {Signal.CLEAR, Signal.REDUCE_ONLY}
            and directional
            == (
                Signal.BEARISH,
                Signal.BEARISH,
                Signal.BEARISH,
            )
        ):
            return PilotIntelligenceDecision(
                action="SELL",
                quality=_directional_quality(evidence),
                reason="All required live/fresh evidence is conservatively bearish",
                source="deterministic-consensus",
                observed_at=_as_utc(now),
                freshness=Freshness.FRESH,
                availability=Availability.LIVE,
                analysis=analysis,
            )
        reason = (
            "Server-side paper risk controls block a directional decision"
            if risk is Signal.BLOCKED
            else "Live evidence is mixed or does not meet conservative consensus"
        )
        return PilotIntelligenceDecision(
            action="HOLD",
            quality="C",
            reason=reason,
            source="deterministic-consensus",
            observed_at=_as_utc(now),
            freshness=Freshness.FRESH,
            availability=Availability.LIVE,
            analysis=analysis,
        )


class PilotIntelligenceOrchestrator:
    """Run Price, News, Macro, Risk, and Synthesis agents deterministically."""

    def __init__(self) -> None:
        self._price = PriceAgent()
        self._news = NewsAgent()
        self._macro = MacroAgent()
        self._risk = RiskAgent()
        self._synthesis = SynthesisAgent()

    def analyze(
        self,
        *,
        symbol: str,
        price: PriceInput,
        news: NewsInput,
        macro: MacroInput,
        risk: RiskInput,
        now: datetime | None = None,
    ) -> PilotIntelligenceDecision:
        """Return evidence and a paper-only action without executing it."""

        evaluated_at = _as_utc(now or datetime.now(UTC))
        evidence = (
            self._price.analyze(price, now=evaluated_at),
            self._news.analyze(news, now=evaluated_at),
            self._macro.analyze(macro, now=evaluated_at),
            self._risk.analyze(risk, now=evaluated_at),
        )
        return self._synthesis.analyze(
            symbol=symbol,
            evidence=evidence,
            has_open_position=risk.has_open_position,
            now=evaluated_at,
        )


def _term_hits(items: Sequence[NewsItem], terms: frozenset[str]) -> int:
    words = " ".join(item.title.lower() for item in items).replace("-", " ").split()
    return sum(word.strip(".,:;!?()[]{}\"'") in terms for word in words)


def _status(
    source: str,
    observed_at: datetime | None,
    now: datetime,
    max_age_seconds: int,
    *,
    sources: set[str] | None = None,
) -> tuple[Availability, Freshness, float | None]:
    normalized_sources = sources or {part.strip().lower() for part in source.split(",")}
    if not normalized_sources or "" in normalized_sources:
        return Availability.UNAVAILABLE, Freshness.UNKNOWN, None
    if normalized_sources & DEMO_SOURCES:
        return Availability.DEMO, Freshness.UNKNOWN, None
    if observed_at is None:
        return Availability.UNAVAILABLE, Freshness.UNKNOWN, None
    age_seconds = (_as_utc(now) - _as_utc(observed_at)).total_seconds()
    if age_seconds < -5 or age_seconds > max_age_seconds:
        return Availability.STALE, Freshness.STALE, age_seconds
    return Availability.LIVE, Freshness.FRESH, max(age_seconds, 0.0)


def _evidence(
    *,
    agent: str,
    source: str,
    observed_at: datetime | None,
    status: tuple[Availability, Freshness, float | None],
    signal: Signal,
    confidence: float,
    summary: str,
) -> AgentEvidence:
    availability, freshness, age_seconds = status
    return AgentEvidence(
        agent=agent,
        source=source,
        observed_at=_as_utc(observed_at) if observed_at else None,
        age_seconds=age_seconds,
        freshness=freshness,
        availability=availability,
        signal=signal,
        confidence=round(confidence, 4),
        summary=summary,
    )


def _unavailable(agent: str, source: str, summary: str) -> AgentEvidence:
    return AgentEvidence(
        agent=agent,
        source=source,
        observed_at=None,
        age_seconds=None,
        freshness=Freshness.UNKNOWN,
        availability=Availability.UNAVAILABLE,
        signal=Signal.NEUTRAL,
        confidence=0.0,
        summary=summary,
    )


def _directional_quality(evidence: Sequence[AgentEvidence]) -> SignalQuality:
    confidence = min(item.confidence for item in evidence)
    return "A" if confidence >= 0.75 else "B"


def _synthesis_json(
    observed_at: datetime, availability: Availability, freshness: Freshness
) -> dict[str, object]:
    return {
        "agent": "synthesis",
        "source": "deterministic-consensus",
        "observed_at": _as_utc(observed_at).isoformat(),
        "age_seconds": 0.0,
        "freshness": freshness.value,
        "availability": availability.value,
    }


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
