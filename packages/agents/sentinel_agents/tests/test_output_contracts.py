"""Regression tests for strict agent/report contracts."""

from datetime import UTC, datetime, timedelta

import pytest
from sentinel_agents.schemas import AgentOutput, EvidenceItem, QualityLabel, ReportOutput


def make_agent(**overrides: object) -> AgentOutput:
    payload: dict[str, object] = {
        "agent_name": "price_agent",
        "asset": "BTC",
        "asset_type": "crypto",
        "timeframe": "1d",
        "signal": "neutral",
        "confidence": 0.55,
        "risk_score": 42,
        "summary": "No strong directional edge in the current fixture.",
        "data_quality": "medium",
    }
    payload.update(overrides)
    return AgentOutput.model_validate(payload)


def make_quality(**overrides: object) -> QualityLabel:
    payload: dict[str, object] = {
        "data_quality": "medium",
        "agent_agreement": 0.5,
        "historical_sample": 40,
        "event_risk": "medium",
        "confidence_cap": 0.65,
        "reasons": ["agents partially disagree"],
    }
    payload.update(overrides)
    return QualityLabel.model_validate(payload)


def test_agent_output_rejects_confidence_outside_unit_interval() -> None:
    with pytest.raises(ValueError):
        make_agent(confidence=1.01)


def test_agent_output_rejects_risk_outside_zero_to_one_hundred() -> None:
    with pytest.raises(ValueError):
        make_agent(risk_score=101)


def test_agent_output_forbids_unversioned_schema_drift() -> None:
    with pytest.raises(ValueError):
        make_agent(unexpected_provider_field="must not persist silently")


def test_agent_output_default_collections_are_not_shared() -> None:
    first = make_agent()
    second = make_agent()
    assert first.bullish_factors is not second.bullish_factors
    assert first.evidence is not second.evidence


def test_evidence_rejects_impossible_freshness_window() -> None:
    observed_at = datetime.now(UTC)
    with pytest.raises(ValueError):
        EvidenceItem(
            kind="market_data",
            source="fixture",
            value="100",
            observed_at=observed_at,
            stale_after=observed_at - timedelta(seconds=1),
        )


def test_report_output_requires_non_empty_disclaimer() -> None:
    with pytest.raises(ValueError):
        ReportOutput(
            asset="BTC",
            asset_type="crypto",
            stance="neutral",
            confidence=0.5,
            risk_score=50,
            quality_label=make_quality(),
            summary="Mixed evidence.",
            data_status="fixture",
            disclaimer="",
        )


def test_report_output_enforces_quality_confidence_cap() -> None:
    with pytest.raises(ValueError):
        ReportOutput(
            asset="BTC",
            asset_type="crypto",
            stance="constructive",
            confidence=0.8,
            risk_score=50,
            quality_label=make_quality(confidence_cap=0.6),
            summary="Constructive evidence, but confidence must remain capped.",
            data_status="current",
            disclaimer="Not individual investment advice.",
        )


def test_report_output_accepts_structured_agent_outputs() -> None:
    agent = make_agent()
    report = ReportOutput(
        asset="BTC",
        asset_type="crypto",
        stance="mixed",
        confidence=0.5,
        risk_score=50,
        quality_label=make_quality(),
        summary="Agents disagree; no strong scenario is asserted.",
        agent_outputs=[agent],
        data_status="fixture",
        disclaimer="Not individual investment advice.",
    )

    assert report.agent_outputs == [agent]
    assert report.quality_label.confidence_cap == 0.65
    assert report.data_status == "fixture"
