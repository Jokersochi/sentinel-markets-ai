"""Deterministic analysis pipeline for user-facing market intelligence.

This module deliberately does not import PAPER execution/runtime code. It turns a small,
explicit analysis context into strict ``AgentOutput`` values and one ``ReportOutput``.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from statistics import fmean

from sentinel_shared.disclaimers import ANALYTICS_DISCLAIMER

from sentinel_agents.schemas import (
    AgentOutput,
    AgentSignal,
    AssetType,
    DataQuality,
    DataStatus,
    EventRisk,
    EvidenceItem,
    QualityLabel,
    ReportOutput,
    ReportStance,
)


@dataclass(frozen=True)
class AnalysisContext:
    """Provider-neutral inputs required by the deterministic analysis agents."""

    asset: str
    asset_type: AssetType
    price: float
    change_percent_24h: float
    headlines: tuple[str, ...]
    dxy: float
    us10y: float
    vix: float
    source: str
    timeframe: str = "1d"
    data_status: DataStatus = "fixture"


_ASSET_TYPES: dict[str, AssetType] = {
    "BTC": "crypto",
    "ETH": "crypto",
    "SOL": "crypto",
    "SPY": "etf",
    "QQQ": "etf",
    "NVDA": "stock",
    "AAPL": "stock",
    "XAU/USD": "commodity",
    "WTI": "commodity",
    "EUR/USD": "forex",
}

_BASE_RISK: dict[AssetType, int] = {
    "crypto": 68,
    "stock": 52,
    "etf": 38,
    "commodity": 48,
    "forex": 36,
    "macro": 42,
    "unknown": 58,
}

_DATA_QUALITY_SCORE: dict[DataStatus, float] = {
    "current": 0.80,
    "fixture": 0.50,
    "stale": 0.30,
    "unavailable": 0.10,
}

_CONFIDENCE_CAP: dict[DataStatus, float] = {
    "current": 0.65,
    "fixture": 0.55,
    "stale": 0.45,
    "unavailable": 0.25,
}

_DATA_QUALITY_LABEL: dict[DataStatus, DataQuality] = {
    "current": "high",
    "fixture": "medium",
    "stale": "low",
    "unavailable": "low",
}


class ComplianceGuard:
    """Fail closed when report prose crosses product/compliance boundaries."""

    _forbidden_patterns: tuple[tuple[re.Pattern[str], str], ...] = (
        (re.compile(r"\b(?:buy|sell)\b", re.IGNORECASE), "direct trading command"),
        (re.compile(r"\bgo\s+(?:long|short)\b", re.IGNORECASE), "position command"),
        (
            re.compile(
                r"\bguarantee(?:d|s)?\b.{0,40}\b(?:profit|return|gain)s?\b",
                re.IGNORECASE,
            ),
            "guaranteed outcome claim",
        ),
        (
            re.compile(
                r"\b(?:profit|return|gain)s?\b.{0,40}\bguarantee(?:d|s)?\b",
                re.IGNORECASE,
            ),
            "guaranteed outcome claim",
        ),
    )

    @classmethod
    def validate(cls, report: ReportOutput) -> ReportOutput:
        """Validate all potentially user-visible prose and return the original report."""

        if report.disclaimer != ANALYTICS_DISCLAIMER:
            raise ValueError("report must use the canonical analytics disclaimer")

        for text in cls._user_facing_text(report):
            for pattern, reason in cls._forbidden_patterns:
                if pattern.search(text):
                    raise ValueError(f"unsafe user-facing report text: {reason}")
        return report

    @staticmethod
    def _user_facing_text(report: ReportOutput) -> tuple[str, ...]:
        text: list[str] = [
            report.summary,
            *report.bullish_case,
            *report.bearish_case,
            *report.key_risks,
            *report.what_to_watch,
        ]
        for output in report.agent_outputs:
            text.extend(
                [
                    output.summary,
                    *output.bullish_factors,
                    *output.bearish_factors,
                    *output.neutral_factors,
                    *output.risks,
                    *output.limitations,
                ]
            )
        return tuple(text)


class PriceAgent:
    """Assess only observed 24h fixture price direction and magnitude."""

    name = "price_agent"

    def analyze(self, context: AnalysisContext) -> AgentOutput:
        change = context.change_percent_24h
        signal: AgentSignal
        if change >= 1.0:
            signal = "bullish"
        elif change <= -1.0:
            signal = "bearish"
        else:
            signal = "neutral"

        confidence = min(0.65, 0.35 + min(abs(change) * 0.10, 0.30))
        risk_score = _risk_score(context)
        factor = f"24h fixture change is {change:+.2f}% from {context.source}."
        return AgentOutput(
            agent_name=self.name,
            asset=context.asset,
            asset_type=context.asset_type,
            timeframe=context.timeframe,
            signal=signal,
            confidence=round(confidence, 3),
            risk_score=risk_score,
            summary="Price momentum is evaluated from the supplied fixture snapshot only.",
            bullish_factors=[factor] if signal == "bullish" else [],
            bearish_factors=[factor] if signal == "bearish" else [],
            neutral_factors=[factor] if signal == "neutral" else [],
            risks=["A one-day move can reverse and does not establish a durable trend."],
            evidence=[
                EvidenceItem(
                    kind="price_24h_change",
                    source=context.source,
                    value=f"{change:+.4f}% @ {context.price:.8g}",
                )
            ],
            data_quality=_DATA_QUALITY_LABEL[context.data_status],
            limitations=["Fixture data is deterministic and is not a live market observation."],
            model_version="deterministic-v1",
            prompt_version="none",
        )


class NewsAgent:
    """Treat generic demo headlines as context rather than symbol-specific evidence."""

    name = "news_agent"

    def analyze(self, context: AnalysisContext) -> AgentOutput:
        headline_count = len(context.headlines)
        return AgentOutput(
            agent_name=self.name,
            asset=context.asset,
            asset_type=context.asset_type,
            timeframe=context.timeframe,
            signal="neutral",
            confidence=0.30 if headline_count else 0.20,
            risk_score=_risk_score(context),
            summary=(
                "Available fixture headlines are market-wide rather than asset-specific."
                if headline_count
                else "No fixture headlines are available for this analysis."
            ),
            neutral_factors=[f"{headline_count} market-wide fixture headlines are available."],
            risks=["Generic headlines can miss asset-specific events and rapid sentiment changes."],
            evidence=[
                EvidenceItem(kind="headline", source=context.source, value=headline)
                for headline in context.headlines[:5]
            ],
            data_quality=_DATA_QUALITY_LABEL[context.data_status],
            limitations=["No symbol-level news relevance model is applied in demo mode."],
            model_version="deterministic-v1",
            prompt_version="none",
        )


class MacroAgent:
    """Map the supplied DXY, Treasury-yield and VIX snapshot into macro context."""

    name = "macro_agent"

    def analyze(self, context: AnalysisContext) -> AgentOutput:
        signal: AgentSignal = "neutral"
        if context.vix >= 25.0 or context.us10y >= 5.0 or context.dxy >= 108.0:
            signal = "bearish"
        elif context.vix < 14.0 and context.us10y < 4.0 and context.dxy < 103.0:
            signal = "bullish"

        factor = (
            f"Fixture macro: DXY {context.dxy:.2f}, US10Y {context.us10y:.2f}, "
            f"VIX {context.vix:.2f}."
        )
        return AgentOutput(
            agent_name=self.name,
            asset=context.asset,
            asset_type=context.asset_type,
            timeframe=context.timeframe,
            signal=signal,
            confidence=0.42,
            risk_score=_risk_score(context),
            summary="Macro context is derived from deterministic fixture indicators.",
            bullish_factors=[factor] if signal == "bullish" else [],
            bearish_factors=[factor] if signal == "bearish" else [],
            neutral_factors=[factor] if signal == "neutral" else [],
            risks=["Macro thresholds are contextual and are not a forecast of asset returns."],
            evidence=[
                EvidenceItem(kind="dxy", source=context.source, value=f"{context.dxy:.4f}"),
                EvidenceItem(kind="us10y", source=context.source, value=f"{context.us10y:.4f}"),
                EvidenceItem(kind="vix", source=context.source, value=f"{context.vix:.4f}"),
            ],
            data_quality=_DATA_QUALITY_LABEL[context.data_status],
            limitations=["Demo macro rules are intentionally simple and non-adaptive."],
            model_version="deterministic-v1",
            prompt_version="none",
        )


class RiskAgent:
    """Produce an analytical risk assessment without creating an execution opinion."""

    name = "risk_agent"

    def analyze(self, context: AnalysisContext) -> AgentOutput:
        risk_score = _risk_score(context)
        return AgentOutput(
            agent_name=self.name,
            asset=context.asset,
            asset_type=context.asset_type,
            timeframe=context.timeframe,
            signal="neutral",
            confidence=0.50,
            risk_score=risk_score,
            summary=f"Analytical risk is {risk_score}/100 for the supplied fixture context.",
            neutral_factors=[
                f"Asset class is {context.asset_type}; absolute 24h move is "
                f"{abs(context.change_percent_24h):.2f}%."
            ],
            risks=["Risk score is a screening metric, not a loss probability."],
            evidence=[
                EvidenceItem(
                    kind="risk_inputs",
                    source=context.source,
                    value=(
                        f"asset_type={context.asset_type};"
                        f"abs_change={abs(context.change_percent_24h):.4f}"
                    ),
                )
            ],
            data_quality=_DATA_QUALITY_LABEL[context.data_status],
            limitations=["Portfolio exposure and user-specific circumstances are not included."],
            model_version="deterministic-v1",
            prompt_version="none",
        )


class DeterministicAnalysisPipeline:
    """Run deterministic agents and synthesize an honest strict report."""

    def __init__(self) -> None:
        self._agents = (PriceAgent(), NewsAgent(), MacroAgent(), RiskAgent())

    def run(self, context: AnalysisContext) -> ReportOutput:
        outputs = tuple(agent.analyze(context) for agent in self._agents)
        stance, agreement = _stance_and_agreement(outputs)
        risk_score = round(fmean(output.risk_score for output in outputs))
        signal_strength = fmean(output.confidence for output in outputs)
        data_quality_score = _DATA_QUALITY_SCORE[context.data_status]
        risk_adjustment = max(0.0, 1.0 - risk_score / 100.0)

        # Historical edge and recent calibrated accuracy are deliberately zero until
        # forward evidence exists. This prevents demo fixtures from manufacturing certainty.
        raw_confidence = (
            0.20 * agreement
            + 0.20 * data_quality_score
            + 0.20 * 0.0
            + 0.15 * signal_strength
            + 0.15 * risk_adjustment
            + 0.10 * 0.0
        )
        confidence_cap = _CONFIDENCE_CAP[context.data_status]
        confidence = round(min(raw_confidence, confidence_cap), 3)
        event_risk = _event_risk(context)
        quality = QualityLabel(
            data_quality=_DATA_QUALITY_LABEL[context.data_status],
            agent_agreement=round(agreement, 3),
            historical_sample=None,
            event_risk=event_risk,
            confidence_cap=confidence_cap,
            reasons=[
                f"Data status is {context.data_status}.",
                "No validated historical edge is credited in demo analysis.",
                "No recent calibrated model-accuracy score is credited yet.",
            ],
        )

        report = ReportOutput(
            asset=context.asset,
            asset_type=context.asset_type,
            timeframe=context.timeframe,
            stance=stance,
            confidence=confidence,
            risk_score=risk_score,
            quality_label=quality,
            summary=_summary_for_stance(stance),
            bullish_case=_dedupe(
                factor for output in outputs for factor in output.bullish_factors
            ),
            bearish_case=_dedupe(
                factor for output in outputs for factor in output.bearish_factors
            ),
            key_risks=_dedupe(risk for output in outputs for risk in output.risks),
            what_to_watch=[
                "Monitor whether price momentum persists beyond the one-day fixture window.",
                "Re-evaluate when symbol-specific news or fresher market data becomes available.",
            ],
            agent_outputs=list(outputs),
            data_status=context.data_status,
            disclaimer=ANALYTICS_DISCLAIMER,
        )
        return ComplianceGuard.validate(report)


def infer_asset_type(symbol: str) -> AssetType:
    """Map the current MVP universe to strict asset-type labels."""

    return _ASSET_TYPES.get(symbol.strip().upper(), "unknown")


def _risk_score(context: AnalysisContext) -> int:
    move_penalty = min(20, round(abs(context.change_percent_24h) * 4))
    macro_penalty = 8 if context.vix >= 25.0 else 0
    return min(100, _BASE_RISK[context.asset_type] + move_penalty + macro_penalty)


def _stance_and_agreement(outputs: tuple[AgentOutput, ...]) -> tuple[ReportStance, float]:
    bullish = sum(output.signal == "bullish" for output in outputs)
    bearish = sum(output.signal == "bearish" for output in outputs)
    neutral = sum(output.signal == "neutral" for output in outputs)
    total = max(1, len(outputs))

    if bullish and bearish:
        return "mixed", abs(bullish - bearish) / total
    if bullish > bearish:
        return "constructive", bullish / total
    if bearish > bullish:
        return "cautious", bearish / total
    return "neutral", neutral / total


def _event_risk(context: AnalysisContext) -> EventRisk:
    if context.vix >= 30.0 or context.us10y >= 5.25:
        return "high"
    if context.vix >= 20.0 or context.us10y >= 4.75:
        return "medium"
    return "low"


def _summary_for_stance(stance: ReportStance) -> str:
    if stance == "constructive":
        return "Deterministic agents show a constructive analytical tilt with limited evidence."
    if stance == "cautious":
        return "Deterministic agents show a cautious analytical tilt with limited evidence."
    if stance == "mixed":
        return "Deterministic agents conflict, so the combined analytical view is mixed."
    return "Deterministic agents do not identify a strong directional analytical view."


def _dedupe(values: object) -> list[str]:
    """Return stable unique strings from a generator/iterable without reordering them."""

    if not hasattr(values, "__iter__"):
        return []
    unique: list[str] = []
    seen: set[str] = set()
    for value in values:  # type: ignore[union-attr]
        if isinstance(value, str) and value not in seen:
            seen.add(value)
            unique.append(value)
    return unique
