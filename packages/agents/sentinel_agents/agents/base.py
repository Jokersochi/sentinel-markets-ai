"""Base agent contracts."""

from dataclasses import dataclass


@dataclass(frozen=True)
class AgentResult:
    """Minimal result shared by future analysis agents."""

    name: str
    summary: str
    confidence: float
