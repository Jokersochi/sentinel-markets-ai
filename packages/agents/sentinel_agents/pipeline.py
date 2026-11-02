"""Deterministic mock multi-agent analysis pipeline.

This module consumes explicit fixtures only. It performs no network calls and cannot place
orders. The same input produces byte-equivalent analytical payloads and audit hashes.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from statistics import fmean
from typing import Self
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import BaseModel, Field, model_validator

from sentinel_agents.compliance import (
    APPROVED_DISCLAIMER,
    ComplianceDecision,
    ComplianceGuard,
)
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
    StrictModel,
)

PIPELINE_VERSION = "mock-v1"
PROMPT_VERSION = "deterministic-rules-v1"
AUDIT_STAGE_ORDER = (
    "input_validated",
    "agents_completed",
    "report_synthesized",
    "compliance_reviewed",
)


class MockAnalysisInput(StrictModel):
    asset: str = Field(min_length=1)
    asset_type: AssetType
    timeframe: str = Field(default="1d", min_length=1)
    as_of: datetime
    price_change_pct: float = Field(ge=-100.0, le=1000.0)
    volatility_pct: float = Field(ge=0.0, le=1000.0)
    news_sentiment: float = Field(ge=-1.0, le=1.0)
    macro_pressure: float = Field(ge=-1.0, le=1.0)
    data_quality: DataQuality
    data_status: DataStatus = "fixture"
    event_risk: EventRisk = "unknown"
    historical_sample: int = Field(default=0, ge=0)


class AuditEvent(StrictModel):
    stage: str = Field(min_length=1)
    status: str = Field(min_length=1)
    payload_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class PipelineResult(StrictModel):
    asset: str = Field(min_length=1)
    asset_type: AssetType
    timeframe: str = Field(min_length=1)
    report: ReportOutput | None
    compliance: ComplianceDecision
    audit_events: list[AuditEvent]

    @model_validator(mode="after")
    def enforce_consistent_terminal_state(self) -> Self:
        """Prevent persistence of contradictory compliance/report states."""
        if self.compliance.approved:
            if self.report is None or self.report != self.compliance.sanitized_report:
                raise ValueError("approved pipeline result must expose the sanitized report")
            identity = (self.asset, self.asset_type, self.timeframe)
            report_identity = (self.report.asset, self.report.asset_type, self.report.timeframe)
            if identity != report_identity:
                raise ValueError("pipeline identity must match the approved report")
            expected_status = "approved"
        else:
            if self.report is not None:
                raise ValueError("blocked pipeline result cannot expose a report")
            expected_status = "blocked"

        stages = tuple(event.stage for event in self.audit_events)
        if stages != AUDIT_STAGE_ORDER:
            raise ValueError("pipeline audit events must follow the canonical stage order")
        if self.audit_events[-1].status != expected_status:
            raise ValueError("pipeline result must contain one matching compliance audit event")
        return self


def _clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(value, upper))


def _signal(value: float, threshold: float) -> AgentSignal:
    if value >= threshold:
        return "bullish"
    if value <= -threshold:
        return "bearish"
    return "neutral"


def _agent(
    request: MockAnalysisInput,
    *,
    name: str,
    score: float,
    threshold: float,
    risk_score: int,
    summary: str,
    evidence_kind: str,
    evidence_value: str,
) -> AgentOutput:
    signal = _signal(score, threshold)
    confidence = round(_clamp(0.42 + abs(score) * 0.36, 0.42, 0.78), 4)
    factor = f"Normalized {evidence_kind} score: {score:.3f}."
    return AgentOutput(
        agent_name=name,
        asset=request.asset.upper(),
        asset_type=request.asset_type,
        timeframe=request.timeframe,
        signal=signal,
        confidence=confidence,
        risk_score=int(_clamp(risk_score, 0, 100)),
        summary=summary,
        bullish_factors=[factor] if signal == "bullish" else [],
        bearish_factors=[factor] if signal == "bearish" else [],
        neutral_factors=[factor] if signal == "neutral" else [],
        risks=["Fixture analysis does not represent executable market conditions."],
        evidence=[
            EvidenceItem(
                kind=evidence_kind,
                source="deterministic_fixture",
                value=evidence_value,
                observed_at=request.as_of,
            )
        ],
        data_quality=request.data_quality,
        limitations=["No live market, liquidity, spread, or slippage validation."],
        model_version=PIPELINE_VERSION,
        prompt_version=PROMPT_VERSION,
        created_at=request.as_of,
    )


def _run_agents(request: MockAnalysisInput) -> list[AgentOutput]:
    price_score = _clamp(request.price_change_pct / max(request.volatility_pct, 1.0), -1.0, 1.0)
    volatility_risk = round(_clamp(30 + request.volatility_pct * 7, 0, 100))
    macro_risk = round(_clamp(50 + request.macro_pressure * 30, 0, 100))
    combined_risk = round(_clamp(0.6 * volatility_risk + 0.4 * macro_risk, 0, 100))
    risk_score = -((combined_risk - 50) / 50)

    return [
        _agent(
            request,
            name="price_agent",
            score=price_score,
            threshold=0.25,
            risk_score=volatility_risk,
            summary="Price scenario derived from normalized fixture momentum.",
            evidence_kind="price_momentum",
            evidence_value=f"change={request.price_change_pct:.4f};vol={request.volatility_pct:.4f}",
        ),
        _agent(
            request,
            name="news_agent",
            score=request.news_sentiment,
            threshold=0.2,
            risk_score=round(50 + abs(request.news_sentiment) * 15),
            summary="News scenario derived from the supplied fixture sentiment.",
            evidence_kind="news_sentiment",
            evidence_value=f"{request.news_sentiment:.4f}",
        ),
        _agent(
            request,
            name="macro_agent",
            score=-request.macro_pressure,
            threshold=0.2,
            risk_score=macro_risk,
            summary="Macro scenario derived from the supplied fixture pressure.",
            evidence_kind="macro_pressure",
            evidence_value=f"{request.macro_pressure:.4f}",
        ),
        _agent(
            request,
            name="risk_agent",
            score=risk_score,
            threshold=0.25,
            risk_score=combined_risk,
            summary="Risk scenario combines fixture volatility and macro pressure.",
            evidence_kind="combined_risk",
            evidence_value=str(combined_risk),
        ),
    ]


def _confidence_cap(request: MockAnalysisInput) -> tuple[float, list[str]]:
    quality_caps: dict[DataQuality, float] = {
        "high": 0.82,
        "medium": 0.70,
        "low": 0.55,
        "unknown": 0.40,
    }
    cap = quality_caps[request.data_quality]
    reasons = [f"data quality cap: {request.data_quality}"]
    if request.event_risk == "high":
        cap -= 0.15
        reasons.append("high event risk reduced confidence cap")
    elif request.event_risk == "medium":
        cap -= 0.07
        reasons.append("medium event risk reduced confidence cap")
    if request.historical_sample < 30:
        cap = min(cap, 0.55)
        reasons.append("historical sample below 30")
    if request.data_status in {"stale", "unavailable"}:
        cap = min(cap, 0.35 if request.data_status == "stale" else 0.20)
        reasons.append(f"data status is {request.data_status}")
    return round(max(cap, 0.0), 4), reasons


def _stance_and_agreement(outputs: list[AgentOutput]) -> tuple[ReportStance, float]:
    weights = {"bullish": 1.0, "bearish": -1.0, "neutral": 0.0, "mixed": 0.0}
    aggregate = fmean(weights[output.signal] * output.confidence for output in outputs)
    counts = {signal: sum(output.signal == signal for output in outputs) for signal in weights}
    agreement = max(counts.values()) / len(outputs)
    directional = {output.signal for output in outputs} & {"bullish", "bearish"}
    if len(directional) == 2 and abs(aggregate) < 0.2:
        return "mixed", agreement
    if aggregate >= 0.16:
        return "constructive", agreement
    if aggregate <= -0.16:
        return "cautious", agreement
    return "neutral", agreement


def _jsonable(value: object) -> object:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def _hash_payload(value: object) -> str:
    encoded = json.dumps(_jsonable(value), sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


class DeterministicMockPipeline:
    """Run four fixture agents, synthesize, compliance-check, and emit audit hashes."""

    def __init__(self, compliance_guard: ComplianceGuard | None = None) -> None:
        self._compliance_guard = compliance_guard or ComplianceGuard()

    def run(self, request: MockAnalysisInput) -> PipelineResult:
        outputs = _run_agents(request)
        stance, agreement = _stance_and_agreement(outputs)
        confidence_cap, cap_reasons = _confidence_cap(request)
        raw_confidence = fmean(output.confidence for output in outputs) * (0.5 + agreement / 2)
        confidence = round(min(raw_confidence, confidence_cap), 4)
        risk_score = round(
            0.5 * next(o.risk_score for o in outputs if o.agent_name == "risk_agent")
            + 0.5 * fmean(output.risk_score for output in outputs)
        )
        identity = (
            f"{request.asset.upper()}|{request.asset_type}|{request.timeframe}|"
            f"{request.as_of.isoformat()}|{PIPELINE_VERSION}"
        )
        report_id: UUID = uuid5(NAMESPACE_URL, identity)
        bullish = [factor for output in outputs for factor in output.bullish_factors]
        bearish = [factor for output in outputs for factor in output.bearish_factors]
        report = ReportOutput(
            report_id=report_id,
            asset=request.asset.upper(),
            asset_type=request.asset_type,
            timeframe=request.timeframe,
            stance=stance,
            confidence=confidence,
            risk_score=risk_score,
            quality_label=QualityLabel(
                data_quality=request.data_quality,
                agent_agreement=agreement,
                historical_sample=request.historical_sample,
                event_risk=request.event_risk,
                confidence_cap=confidence_cap,
                reasons=cap_reasons,
            ),
            summary=(
                f"Deterministic fixture synthesis is {stance}; "
                "the scenario remains uncertain and non-executable."
            ),
            bullish_case=bullish,
            bearish_case=bearish,
            key_risks=sorted({risk for output in outputs for risk in output.risks}),
            what_to_watch=[
                "Current data freshness",
                "Event risk",
                "Agent disagreement",
            ],
            agent_outputs=outputs,
            data_status=request.data_status,
            disclaimer=APPROVED_DISCLAIMER,
            created_at=request.as_of,
        )
        decision = self._compliance_guard.review(report)
        final_report = decision.sanitized_report if decision.approved else None
        audit_events = [
            AuditEvent(
                stage="input_validated",
                status="ok",
                payload_sha256=_hash_payload(request),
            ),
            AuditEvent(
                stage="agents_completed",
                status="ok",
                payload_sha256=_hash_payload(outputs),
            ),
            AuditEvent(
                stage="report_synthesized",
                status="ok",
                payload_sha256=_hash_payload(report),
            ),
            AuditEvent(
                stage="compliance_reviewed",
                status="approved" if decision.approved else "blocked",
                payload_sha256=_hash_payload(decision),
            ),
        ]
        return PipelineResult(
            asset=request.asset.upper(),
            asset_type=request.asset_type,
            timeframe=request.timeframe,
            report=final_report,
            compliance=decision,
            audit_events=audit_events,
        )
