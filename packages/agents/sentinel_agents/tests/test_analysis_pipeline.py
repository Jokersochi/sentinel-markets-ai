"""Regression tests for the deterministic user-facing analysis pipeline."""

import pytest
from sentinel_agents.pipeline import (
    AnalysisContext,
    ComplianceGuard,
    DeterministicAnalysisPipeline,
    infer_asset_type,
)
from sentinel_agents.schemas import QualityLabel, ReportOutput
from sentinel_shared.disclaimers import ANALYTICS_DISCLAIMER


def fixture_context(**overrides: object) -> AnalysisContext:
    payload: dict[str, object] = {
        "asset": "BTC",
        "asset_type": "crypto",
        "price": 100000.0,
        "change_percent_24h": 1.8,
        "headlines": (
            "Global markets digest mixed macro signals",
            "Digital assets remain sensitive to liquidity conditions",
        ),
        "dxy": 104.2,
        "us10y": 4.38,
        "vix": 16.4,
        "source": "mock",
        "data_status": "fixture",
    }
    payload.update(overrides)
    return AnalysisContext(**payload)  # type: ignore[arg-type]


def test_pipeline_is_semantically_deterministic_for_identical_inputs() -> None:
    pipeline = DeterministicAnalysisPipeline()
    first = pipeline.run(fixture_context())
    second = pipeline.run(fixture_context())

    assert first.stance == second.stance
    assert first.confidence == second.confidence
    assert first.risk_score == second.risk_score
    assert first.quality_label == second.quality_label
    assert first.bullish_case == second.bullish_case
    assert first.bearish_case == second.bearish_case
    assert first.key_risks == second.key_risks
    assert first.what_to_watch == second.what_to_watch
    assert [
        output.model_dump(exclude={"created_at"}) for output in first.agent_outputs
    ] == [output.model_dump(exclude={"created_at"}) for output in second.agent_outputs]


def test_fixture_confidence_is_capped_and_has_no_claimed_historical_edge() -> None:
    report = DeterministicAnalysisPipeline().run(fixture_context())

    assert report.data_status == "fixture"
    assert report.confidence <= 0.55
    assert report.quality_label.confidence_cap == 0.55
    assert report.quality_label.historical_sample is None
    assert report.disclaimer == ANALYTICS_DISCLAIMER


def test_conflicting_directional_agents_produce_mixed_low_confidence_report() -> None:
    report = DeterministicAnalysisPipeline().run(
        fixture_context(change_percent_24h=3.0, vix=35.0)
    )

    assert report.stance == "mixed"
    assert report.quality_label.agent_agreement == 0.0
    assert report.confidence < 0.40
    assert report.risk_score >= 70


def test_neutral_is_a_valid_no_strong_signal_outcome() -> None:
    report = DeterministicAnalysisPipeline().run(
        fixture_context(change_percent_24h=0.2, vix=16.0)
    )

    assert report.stance == "neutral"
    assert report.confidence <= 0.55


def test_compliance_guard_rejects_direct_trading_commands() -> None:
    unsafe = _report_with_summary("Buy now because the setup is strong.")

    with pytest.raises(ValueError, match="direct trading command"):
        ComplianceGuard.validate(unsafe)


def test_compliance_guard_rejects_guaranteed_outcome_claims() -> None:
    unsafe = _report_with_summary("This setup guarantees profit in the next session.")

    with pytest.raises(ValueError, match="guaranteed outcome claim"):
        ComplianceGuard.validate(unsafe)


def test_compliance_guard_requires_canonical_disclaimer() -> None:
    unsafe = _report_with_summary("Analytical context only.", disclaimer="Different disclaimer")

    with pytest.raises(ValueError, match="canonical analytics disclaimer"):
        ComplianceGuard.validate(unsafe)


def test_asset_type_inference_covers_mvp_universe_and_unknowns() -> None:
    assert infer_asset_type(" btc ") == "crypto"
    assert infer_asset_type("SPY") == "etf"
    assert infer_asset_type("NVDA") == "stock"
    assert infer_asset_type("XAU/USD") == "commodity"
    assert infer_asset_type("EUR/USD") == "forex"
    assert infer_asset_type("UNLISTED") == "unknown"


def _report_with_summary(summary: str, *, disclaimer: str = ANALYTICS_DISCLAIMER) -> ReportOutput:
    return ReportOutput(
        asset="BTC",
        asset_type="crypto",
        stance="neutral",
        confidence=0.20,
        risk_score=50,
        quality_label=QualityLabel(
            data_quality="medium",
            agent_agreement=0.5,
            historical_sample=None,
            event_risk="low",
            confidence_cap=0.55,
        ),
        summary=summary,
        data_status="fixture",
        disclaimer=disclaimer,
    )
