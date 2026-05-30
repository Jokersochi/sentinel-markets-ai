"""Tests for agent base classes."""

from sentinel_agents.agents.base import AgentBase, AgentResult


class _ConcreteAgent(AgentBase):
    def analyze(self) -> AgentResult:
        return AgentResult(name=self.name, summary="test", confidence=0.5)


def test_agent_base_has_analyze_method() -> None:
    agent = _ConcreteAgent(name="test_agent")
    result = agent.analyze()
    assert isinstance(result, AgentResult)
    assert result.name == "test_agent"


def test_agent_can_be_instantiated_with_name() -> None:
    agent = _ConcreteAgent(name="risk_agent")
    assert agent.name == "risk_agent"
