import httpx

from agentblocks.agents.providers.base import LLMProvider


class AnthropicProvider(LLMProvider):
    """Provider for Anthropic Claude models."""

    MODELS = ["claude-sonnet-4-5-20250929", "claude-haiku-4-5-20251001"]

    def __init__(self, api_key: str, model: str, timeout: float = 60.0):
        super().__init__()
        self.model = model
        self.client = httpx.AsyncClient(
            base_url="https://api.anthropic.com",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            timeout=timeout,
        )

    async def chat(self, system, messages, tools=None, temperature=0.1):
        payload = {
            "model": self.model,
            "system": system,
            "messages": messages,
            "max_tokens": 4096,
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = [
                {
                    "name": t["function"]["name"],
                    "description": t["function"]["description"],
                    "input_schema": t["function"]["parameters"],
                }
                for t in tools
            ]

        import asyncio as _asyncio

        last_err = None
        for attempt in range(3):
            try:
                resp = await self.client.post("/v1/messages", json=payload)
                if resp.status_code == 429:
                    retry_after = float(resp.headers.get("retry-after", 2 * (attempt + 1)))
                    await _asyncio.sleep(retry_after)
                    continue
                resp.raise_for_status()
                break
            except httpx.ConnectError:
                raise ConnectionError(
                    "Could not connect to Anthropic API. Check your network connection."
                )
            except httpx.HTTPStatusError as e:
                last_err = e
                if e.response.status_code >= 500 and attempt < 2:
                    await _asyncio.sleep(2.0 * (attempt + 1))
                    continue
                raise
        else:
            raise Exception(f"Anthropic API request failed after retries: {last_err}")

        data = resp.json()

        # Track token usage
        from agentblocks.agents.providers.base import TokenUsage
        usage = data.get("usage", {})
        self._track(TokenUsage(
            input_tokens=usage.get("input_tokens", 0),
            output_tokens=usage.get("output_tokens", 0),
        ))

        return {"content": data["content"]}

    def extract_tool_calls(self, response):
        return [c for c in response["content"] if c["type"] == "tool_use"]

    def extract_text(self, response):
        return "\n".join(
            c["text"] for c in response["content"] if c["type"] == "text"
        )

    def format_tool_results(self, results):
        return {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": r["tool_use_id"],
                    "content": r["content"],
                }
                for r in results
            ],
        }

    async def list_models(self):
        return self.MODELS
