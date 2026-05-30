"""Tests for agent package init."""

import sentinel_agents


def test_package_imports_work() -> None:
    assert sentinel_agents.__name__ == "sentinel_agents"


def test_package_has_docstring() -> None:
    assert isinstance(sentinel_agents.__doc__, str)
    assert len(sentinel_agents.__doc__) > 0
