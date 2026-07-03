import os

from agentblocks.config.settings import HealSettings
from agentblocks.agents.providers.base import LLMProvider


def create_provider(settings: HealSettings) -> LLMProvider:
    """Create the appropriate LLM provider from settings."""
    p = settings.provider
    timeout = float(settings.timeout)

    if p == "ollama":
        from agentblocks.agents.providers.ollama_provider import OllamaProvider

        return OllamaProvider(settings.model, settings.ollama_base_url, timeout=timeout)

    if p in ("openai", "groq"):
        from agentblocks.agents.providers.openai_provider import OpenAICompatibleProvider

        key = (
            settings.openai_api_key or os.environ.get("OPENAI_API_KEY", "")
            if p == "openai"
            else settings.groq_api_key or os.environ.get("GROQ_API_KEY", "")
        )
        if not key:
            raise ValueError(f"No API key configured for {p}")
        return OpenAICompatibleProvider(p, key, settings.model, timeout=timeout)

    if p == "anthropic":
        from agentblocks.agents.providers.anthropic_provider import AnthropicProvider

        key = settings.anthropic_api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        if not key:
            raise ValueError("No API key configured for Anthropic")
        return AnthropicProvider(key, settings.model, timeout=timeout)

    raise ValueError(f"Unknown provider: {p}")
