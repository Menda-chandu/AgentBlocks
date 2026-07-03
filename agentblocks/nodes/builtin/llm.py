from typing import Any, Dict
from agentblocks.engine.node import Node


class LLMNode(Node):
    """Node for LLM API calls supporting multiple providers.

    Uses the unified provider system from agentblocks.agents.providers,
    which supports Ollama (local), OpenAI, Anthropic, and Groq.
    Bedrock is handled via a compatibility shim (requires the [aws] extra).
    """

    node_type = "llm_call"

    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        from agentblocks.config.settings import AppSettings

        settings = AppSettings.load()
        provider_name = self.config.get("provider", settings.heal.provider)
        model = self.config.get("model") or settings.heal.model
        # By the time we run, the executor has substituted {{node.path}}
        # placeholders in the config via engine.templating.
        prompt = self.config.get("prompt", "")
        system_prompt = self.config.get("system_prompt", "")

        # Bedrock compatibility shim (requires boto3 / [aws] extra)
        if provider_name == "bedrock":
            return await self._call_bedrock(model, prompt, system_prompt)

        # Build a HealSettings instance for this invocation
        heal = settings.heal.model_copy()
        heal.provider = provider_name
        heal.model = model

        # Allow per-node API key overrides
        api_key = self.config.get("api_key")
        if api_key:
            key_field = {
                "openai": "openai_api_key",
                "anthropic": "anthropic_api_key",
                "groq": "groq_api_key",
            }.get(provider_name)
            if key_field:
                setattr(heal, key_field, api_key)

        from agentblocks.agents.providers.factory import create_provider

        provider = create_provider(heal)
        messages = [{"role": "user", "content": prompt}]
        response = await provider.chat(system=system_prompt, messages=messages)
        text = provider.extract_text(response)

        return {
            "response": text,
            "model": model,
            "usage": {
                "input_tokens": provider.total_usage.input_tokens,
                "output_tokens": provider.total_usage.output_tokens,
            },
        }

    @staticmethod
    async def _call_bedrock(model: str, prompt: str, system_prompt: str = "") -> Dict[str, Any]:
        """Bedrock compatibility shim — requires boto3 (pip install agentblocks[aws])."""
        import json

        try:
            import boto3
        except ImportError:
            raise ImportError(
                "boto3 is required for Bedrock. Install it with: pip install agentblocks[aws]"
            )

        client = boto3.client("bedrock-runtime")
        body: Dict[str, Any] = {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 4096,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system_prompt:
            body["system"] = system_prompt

        response = client.invoke_model(modelId=model, body=json.dumps(body))
        result = json.loads(response["body"].read())
        return {
            "response": result["content"][0]["text"],
            "model": model,
            "usage": result.get("usage", {}),
        }

    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "llm_call",
            "description": "Call LLM APIs (Ollama, OpenAI, Anthropic, Groq, Bedrock)",
            "config": {
                "provider": {
                    "type": "string",
                    "enum": ["ollama", "openai", "anthropic", "groq", "bedrock"],
                },
                "model": {"type": "string", "optional": True},
                "prompt": {"type": "string"},
                "system_prompt": {"type": "string", "optional": True},
                "api_key": {"type": "string", "optional": True},
            },
            "inputs": [],
            "outputs": [
                {"name": "response", "type": "string"},
                {"name": "model", "type": "string"},
                {"name": "usage", "type": "object"},
            ],
        }
