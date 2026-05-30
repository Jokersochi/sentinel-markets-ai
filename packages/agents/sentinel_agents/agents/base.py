"""Base agent contracts."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class AgentResult:
    """Minimal result shared by future analysis agents."""

    name: str
    summary: str
    confidence: float


class AgentBase(ABC):
    """Abstract base class for all analysis agents."""

    def __init__(self, name: str) -> None:
        self.name = name

    @abstractmethod
    def analyze(self) -> AgentResult:
        """Run analysis and return a result."""
