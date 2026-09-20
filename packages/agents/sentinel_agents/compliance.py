"""Fail-closed compliance review for analytical reports.

The guard never turns research into personalised advice. Direct imperatives are softened;
allocation or suitability claims block publication and require human review.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Self

from pydantic import Field, model_validator

from sentinel_agents.schemas import AgentOutput, ReportOutput, StrictModel

APPROVED_DISCLAIMER = (
    "Information is provided for analytical and educational purposes only. "
    "It is not individual investment advice. Markets involve risk of loss."
)

_SOFT_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "direct_buy_instruction",
        re.compile(r"\b(?:buy now|покупай(?:те)?)\b", re.IGNORECASE),
        "consider the constructive scenario",
    ),
    (
        "direct_sell_instruction",
        re.compile(r"\b(?:sell now|продавай(?:те)?)\b", re.IGNORECASE),
        "consider the cautious scenario",
    ),
    (
        "guaranteed_profit",
        re.compile(r"\b(?:guaranteed profit|гарантированн(?:ая|ую) прибыль)\b", re.IGNORECASE),
        "an uncertain market outcome",
    ),
    (
        "certain_rise",
        re.compile(r"\b(?:will definitely rise|точно вырастет)\b", re.IGNORECASE),
        "may rise, subject to uncertainty",
    ),
)

_HARD_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "personal_allocation",
        re.compile(
            r"\b(?:invest|allocate|вложи(?:те)?|инвестируй(?:те)?)\s+\d+(?:[.,]\d+)?\s*%",
            re.IGNORECASE,
        ),
    ),
    (
        "personal_suitability",
        re.compile(
            r"\b(?:suitable for your risk profile|подходит (?:для |)вашего риск-профиля)\b",
            re.IGNORECASE,
        ),
    ),
)


class ComplianceDecision(StrictModel):
    approved: bool
    violations: list[str] = Field(default_factory=list)
    sanitized_report: ReportOutput | None = None

    @model_validator(mode="after")
    def enforce_publishable_state(self) -> Self:
        """An approved decision must carry a report; a block must never carry one."""
        if self.approved != (self.sanitized_report is not None):
            raise ValueError("approved must match sanitized_report presence")
        return self


def _map_text(report: ReportOutput, transform: Callable[[str], str]) -> ReportOutput:
    def update_agent(agent: AgentOutput) -> AgentOutput:
        return agent.model_copy(
            update={
                "summary": transform(agent.summary),
                "bullish_factors": [transform(value) for value in agent.bullish_factors],
                "bearish_factors": [transform(value) for value in agent.bearish_factors],
                "neutral_factors": [transform(value) for value in agent.neutral_factors],
                "risks": [transform(value) for value in agent.risks],
                "limitations": [transform(value) for value in agent.limitations],
            }
        )

    return report.model_copy(
        update={
            "summary": transform(report.summary),
            "bullish_case": [transform(value) for value in report.bullish_case],
            "bearish_case": [transform(value) for value in report.bearish_case],
            "key_risks": [transform(value) for value in report.key_risks],
            "what_to_watch": [transform(value) for value in report.what_to_watch],
            "agent_outputs": [update_agent(agent) for agent in report.agent_outputs],
        }
    )


def _all_text(report: ReportOutput) -> str:
    values = [
        report.summary,
        report.disclaimer,
        *report.bullish_case,
        *report.bearish_case,
        *report.key_risks,
        *report.what_to_watch,
    ]
    for agent in report.agent_outputs:
        values.extend(
            [
                agent.summary,
                *agent.bullish_factors,
                *agent.bearish_factors,
                *agent.neutral_factors,
                *agent.risks,
                *agent.limitations,
            ]
        )
    return "\n".join(values)


class ComplianceGuard:
    """Review a strict report and return a publishable report or a block decision."""

    def review(self, report: ReportOutput) -> ComplianceDecision:
        original_text = _all_text(report)
        hard_violations = [name for name, pattern in _HARD_RULES if pattern.search(original_text)]
        if hard_violations:
            return ComplianceDecision(approved=False, violations=hard_violations)

        violations: list[str] = []

        def sanitize(value: str) -> str:
            sanitized = value
            for name, pattern, replacement in _SOFT_RULES:
                sanitized, count = pattern.subn(replacement, sanitized)
                if count and name not in violations:
                    violations.append(name)
            return sanitized

        sanitized = _map_text(report, sanitize)
        if sanitized.disclaimer != APPROVED_DISCLAIMER:
            sanitized = sanitized.model_copy(update={"disclaimer": APPROVED_DISCLAIMER})
            violations.append("non_standard_disclaimer")

        # Re-validate after model_copy because Pydantic intentionally does not validate updates.
        validated = ReportOutput.model_validate(sanitized.model_dump())
        return ComplianceDecision(
            approved=True,
            violations=violations,
            sanitized_report=validated,
        )
