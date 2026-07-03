from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class TokenUsage:
    """Token counts from a single LLM call."""
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens


class LLMProvider(ABC):
    """Unified interface for all LLM providers."""

    def __init__(self):
        self.total_usage = TokenUsage()

    def _track(self, usage: TokenUsage):
        self.total_usage.input_tokens += usage.input_tokens
        self.total_usage.output_tokens += usage.output_tokens

    @abstractmethod
    async def chat(
        self,
        system: str,
        messages: list[dict],
        tools: Optional[list[dict]] = None,
        temperature: float = 0.1,
    ) -> dict:
        """Send a chat request. Returns normalized response with 'content' list."""
        pass

    @abstractmethod
    def extract_tool_calls(self, response: dict) -> list[dict]:
        pass

    @abstractmethod
    def extract_text(self, response: dict) -> str:
        pass

    @abstractmethod
    def format_tool_results(self, results: list[dict]) -> dict:
        pass

    @abstractmethod
    async def list_models(self) -> list[str]:
        pass
