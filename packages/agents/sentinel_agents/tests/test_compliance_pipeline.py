"""P0 regression tests for deterministic orchestration and compliance."""

from datetime import UTC, datetime

from sentinel_agents.compliance import APPROVED_DISCLAIMER, ComplianceGuard
from sentinel_agents.pipeline import DeterministicMockPipeline, MockAnalysisInput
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
