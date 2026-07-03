"""Tests for LLM providers (structure only, no real API calls)."""

import pytest
from agentblocks.agents.providers.openai_provider import OpenAICompatibleProvider
from agentblocks.agents.providers.ollama_provider import OllamaProvider
from agentblocks.agents.providers.anthropic_provider import AnthropicProvider
from agentblocks.agents.providers.factory import create_provider
from agentblocks.heal.config.settings import AppSettings


class TestProviderFactory:
    def test_create_ollama(self):
        settings = AppSettings(provider="ollama", model="llama3.1:8b")
        provider = create_provider(settings)
        assert isinstance(provider, OllamaProvider)

    def test_create_openai(self):
        settings = AppSettings(provider="openai", model="gpt-4o-mini", openai_api_key="sk-test")
        provider = create_provider(settings)
        assert isinstance(provider, OpenAICompatibleProvider)

    def test_create_groq(self):
        settings = AppSettings(provider="groq", model="llama-3.1-8b-instant", groq_api_key="gsk-test")
        provider = create_provider(settings)
        assert isinstance(provider, OpenAICompatibleProvider)

    def test_create_anthropic(self):
        settings = AppSettings(provider="anthropic", model="claude-sonnet-4-5-20250929", anthropic_api_key="sk-test")
        provider = create_provider(settings)
        assert isinstance(provider, AnthropicProvider)

    def test_missing_api_key(self):
        settings = AppSettings(provider="openai", model="gpt-4o-mini")
        with pytest.raises(ValueError, match="No API key"):
            create_provider(settings)


class TestResponseFormat:
    def test_openai_extract_text(self):
        provider = OpenAICompatibleProvider("openai", "fake", "gpt-4o-mini")
        resp = {"content": [{"type": "text", "text": "hello"}]}
        assert provider.extract_text(resp) == "hello"

    def test_openai_extract_tool_calls(self):
        provider = OpenAICompatibleProvider("openai", "fake", "gpt-4o-mini")
        resp = {"content": [
            {"type": "text", "text": "thinking..."},
            {"type": "tool_use", "id": "t1", "name": "read_file", "input": {"path": "x.py"}},
        ]}
        calls = provider.extract_tool_calls(resp)
        assert len(calls) == 1
        assert calls[0]["name"] == "read_file"

    def test_ollama_extract_text(self):
        provider = OllamaProvider("test")
        resp = {"content": [{"type": "text", "text": "result"}]}
        assert provider.extract_text(resp) == "result"

    def test_anthropic_extract_text(self):
        provider = AnthropicProvider("fake", "claude-sonnet-4-5-20250929")
        resp = {"content": [{"type": "text", "text": "answer"}]}
        assert provider.extract_text(resp) == "answer"
