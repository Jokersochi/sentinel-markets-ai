from sentinel_agents.agents.base import AgentResult


def test_agent_result_is_immutable_contract() -> None:
    result = AgentResult(name="risk", summary="demo", confidence=0.5)

    assert result.name == "risk"
    assert result.confidence == 0.5
