"""P0 regression tests for deterministic orchestration and compliance."""

from datetime import UTC, datetime

import pytest
from sentinel_agents.compliance import APPROVED_DISCLAIMER, ComplianceDecision, ComplianceGuard
from sentinel_agents.pipeline import (
    AuditEvent,
    DeterministicMockPipeline,
    MockAnalysisInput,
    PipelineResult,
)
from sentinel_agents.schemas import QualityLabel, ReportOutput


def fixture_request(**overrides: object) -> MockAnalysisInput:
    payload: dict[str, object] = {
        "asset": "btc",
        "asset_type": "crypto",
        "timeframe": "1d",
        "as_of": datetime(2026, 9, 14, 8, 0, tzinfo=UTC),
        "price_change_pct": 2.4,
        "volatility_pct": 3.0,
        "news_sentiment": 0.4,
        "macro_pressure": 0.1,
        "data_quality": "medium",
        "data_status": "fixture",
        "event_risk": "medium",
        "historical_sample": 50,
    }
    payload.update(overrides)
    return MockAnalysisInput.model_validate(payload)


def test_same_fixture_produces_identical_report_and_audit_hashes() -> None:
    pipeline = DeterministicMockPipeline()
    first = pipeline.run(fixture_request())
    second = pipeline.run(fixture_request())

    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert first.report is not None
    assert len(first.report.agent_outputs) == 4
    assert {item.agent_name for item in first.report.agent_outputs} == {
        "price_agent",
        "news_agent",
        "macro_agent",
        "risk_agent",
    }


def test_low_quality_high_event_risk_caps_confidence() -> None:
    result = DeterministicMockPipeline().run(
        fixture_request(data_quality="low", event_risk="high", historical_sample=10)
    )

    assert result.report is not None
    assert result.report.quality_label.confidence_cap == 0.4
    assert result.report.confidence <= 0.4


def test_unavailable_data_caps_confidence_at_twenty_percent() -> None:
    result = DeterministicMockPipeline().run(fixture_request(data_status="unavailable"))

    assert result.report is not None
    assert result.report.confidence <= 0.2
    assert "data status is unavailable" in result.report.quality_label.reasons


def test_compliance_softens_direct_instruction_and_replaces_disclaimer() -> None:
    source = DeterministicMockPipeline().run(fixture_request()).report
    assert source is not None
    unsafe = source.model_copy(
        update={
            "summary": "Buy now for guaranteed profit.",
            "disclaimer": "Disclaimer.",
        }
    )

    decision = ComplianceGuard().review(unsafe)

    assert decision.approved is True
    assert decision.sanitized_report is not None
    assert "buy now" not in decision.sanitized_report.summary.lower()
    assert "guaranteed profit" not in decision.sanitized_report.summary.lower()
    assert decision.sanitized_report.disclaimer == APPROVED_DISCLAIMER
    assert set(decision.violations) == {
        "direct_buy_instruction",
        "guaranteed_profit",
        "non_standard_disclaimer",
    }


def test_compliance_blocks_personal_allocation_claim() -> None:
    source = DeterministicMockPipeline().run(fixture_request()).report
    assert source is not None
    unsafe = source.model_copy(update={"summary": "Invest 50% of your portfolio."})

    decision = ComplianceGuard().review(unsafe)

    assert decision.approved is False
    assert decision.sanitized_report is None
    assert decision.violations == ["personal_allocation"]


def test_compliance_blocks_advice_appended_to_approved_disclaimer() -> None:
    source = DeterministicMockPipeline().run(fixture_request()).report
    assert source is not None
    unsafe = source.model_copy(
        update={"disclaimer": f"{APPROVED_DISCLAIMER} Invest 50% of your portfolio."}
    )

    decision = ComplianceGuard().review(unsafe)

    assert decision.approved is False
    assert decision.sanitized_report is None
    assert decision.violations == ["personal_allocation"]


def test_report_contract_still_enforces_confidence_cap() -> None:
    quality = QualityLabel(
        data_quality="low",
        agent_agreement=1.0,
        event_risk="high",
        confidence_cap=0.4,
    )
    try:
        ReportOutput(
            asset="BTC",
            asset_type="crypto",
            stance="constructive",
            confidence=0.8,
            risk_score=50,
            quality_label=quality,
            summary="Invalid overconfidence.",
            data_status="fixture",
            disclaimer=APPROVED_DISCLAIMER,
        )
    except ValueError:
        pass
    else:
        raise AssertionError("report confidence cap was not enforced")


def test_pipeline_result_rejects_report_that_differs_from_compliance_output() -> None:
    valid = DeterministicMockPipeline().run(fixture_request())
    assert valid.report is not None
    altered = valid.report.model_copy(update={"summary": "Unreviewed replacement."})

    with pytest.raises(ValueError, match="sanitized report"):
        PipelineResult(
            asset=valid.asset,
            asset_type=valid.asset_type,
            timeframe=valid.timeframe,
            report=altered,
            compliance=valid.compliance,
            audit_events=valid.audit_events,
        )


def test_pipeline_result_rejects_mismatched_compliance_audit_status() -> None:
    valid = DeterministicMockPipeline().run(fixture_request())
    audit_events = [
        event.model_copy(update={"status": "blocked"})
        if event.stage == "compliance_reviewed"
        else event
        for event in valid.audit_events
    ]

    with pytest.raises(ValueError, match="matching compliance audit event"):
        PipelineResult(
            asset=valid.asset,
            asset_type=valid.asset_type,
            timeframe=valid.timeframe,
            report=valid.report,
            compliance=valid.compliance,
            audit_events=audit_events,
        )


def test_pipeline_result_requires_exactly_one_compliance_audit_event() -> None:
    valid = DeterministicMockPipeline().run(fixture_request())
    duplicate = AuditEvent(
        stage="compliance_reviewed",
        status="approved",
        payload_sha256="0" * 64,
    )

    with pytest.raises(ValueError, match="canonical stage order"):
        PipelineResult(
            asset=valid.asset,
            asset_type=valid.asset_type,
            timeframe=valid.timeframe,
            report=valid.report,
            compliance=valid.compliance,
            audit_events=[*valid.audit_events, duplicate],
        )


def test_pipeline_result_rejects_reordered_audit_events() -> None:
    valid = DeterministicMockPipeline().run(fixture_request())

    with pytest.raises(ValueError, match="canonical stage order"):
        PipelineResult(
            asset=valid.asset,
            asset_type=valid.asset_type,
            timeframe=valid.timeframe,
            report=valid.report,
            compliance=valid.compliance,
            audit_events=list(reversed(valid.audit_events)),
        )


def test_compliance_decision_rejects_approved_without_report() -> None:
    with pytest.raises(ValueError, match="approved must match"):
        ComplianceDecision(approved=True)


def test_compliance_decision_rejects_blocked_with_report() -> None:
    report = DeterministicMockPipeline().run(fixture_request()).report
    assert report is not None

    with pytest.raises(ValueError, match="approved must match"):
        ComplianceDecision(approved=False, sanitized_report=report)


def test_pipeline_result_rejects_identity_that_differs_from_report() -> None:
    valid = DeterministicMockPipeline().run(fixture_request())

    with pytest.raises(ValueError, match="identity must match"):
        PipelineResult(
            asset="ETH",
            asset_type=valid.asset_type,
            timeframe=valid.timeframe,
            report=valid.report,
            compliance=valid.compliance,
            audit_events=valid.audit_events,
        )
