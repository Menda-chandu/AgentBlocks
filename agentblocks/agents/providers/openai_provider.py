import json

import httpx

from agentblocks.agents.providers.base import LLMProvider


class OpenAICompatibleProvider(LLMProvider):
    """Provider for OpenAI and Groq (both use OpenAI-compatible API)."""

    ENDPOINTS = {
        "openai": "https://api.openai.com/v1",
        "groq": "https://api.groq.com/openai/v1",
    }

    AVAILABLE_MODELS = {
        "openai": ["gpt-4o-mini", "gpt-4o", "gpt-4-turbo"],
        "groq": [
            "llama-3.1-8b-instant",
            "llama-3.1-70b-versatile",
            "mixtral-8x7b-32768",
            "gemma2-9b-it",
        ],
    }

    def __init__(self, vendor: str, api_key: str, model: str, timeout: float = 60.0):
        super().__init__()
        self.vendor = vendor
        self.model = model
        self.client = httpx.AsyncClient(
            base_url=self.ENDPOINTS[vendor],
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout,
        )

    def _to_openai_messages(self, messages: list[dict]) -> list[dict]:
        """Convert internal (Anthropic-style) messages to OpenAI format."""
        out = []
        for msg in messages:
            role = msg["role"]
            content = msg.get("content")

            if role == "assistant" and isinstance(content, list):
                text_parts = []
                tool_calls = []
                for block in content:
                    if isinstance(block, dict):
                        if block.get("type") == "text":
                            text_parts.append(block["text"])
                        elif block.get("type") == "tool_use":
                            tool_calls.append({
                                "id": block["id"],
                                "type": "function",
                                "function": {
                                    "name": block["name"],
                                    "arguments": json.dumps(block["input"]),
                                },
                            })
                result = {"role": "assistant", "content": "\n".join(text_parts) or None}
                if tool_calls:
                    result["tool_calls"] = tool_calls
                out.append(result)

            elif role == "tool" and isinstance(content, list):
                # Each tool result becomes a separate message
                for r in content:
                    out.append({
                        "role": "tool",
                        "tool_call_id": r.get("tool_call_id", r.get("tool_use_id", "")),
                        "content": r.get("content", ""),
                    })

            else:
                out.append(msg)

        return out

    async def chat(self, system, messages, tools=None, temperature=0.1):
        converted = self._to_openai_messages(messages)
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}] + converted,
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        import asyncio as _asyncio

        last_err = None
        for attempt in range(3):
            try:
                resp = await self.client.post("/chat/completions", json=payload)
                if resp.status_code == 429:
                    retry_after = float(resp.headers.get("retry-after", 2 * (attempt + 1)))
                    await _asyncio.sleep(retry_after)
                    continue
                resp.raise_for_status()
                break
            except httpx.ConnectError:
                raise ConnectionError(
                    f"Could not connect to {self.vendor} API. Check your network connection."
                )
            except httpx.HTTPStatusError as e:
                last_err = e
                if e.response.status_code >= 500 and attempt < 2:
                    await _asyncio.sleep(2.0 * (attempt + 1))
                    continue
                raise
        else:
            raise Exception(f"API request failed after retries: {last_err}")

        data = resp.json()
        choice = data["choices"][0]["message"]

        # Track token usage
        from agentblocks.agents.providers.base import TokenUsage
        usage = data.get("usage", {})
        self._track(TokenUsage(
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
        ))

        content = []
        if choice.get("content"):
            content.append({"type": "text", "text": choice["content"]})
        for tc in choice.get("tool_calls") or []:
            content.append(
                {
                    "type": "tool_use",
                    "id": tc["id"],
                    "name": tc["function"]["name"],
                    "input": json.loads(tc["function"]["arguments"]),
                }
            )
        return {"content": content}

    def extract_tool_calls(self, response):
        return [c for c in response["content"] if c["type"] == "tool_use"]

    def extract_text(self, response):
        return "\n".join(c["text"] for c in response["content"] if c["type"] == "text")

    def format_tool_results(self, results):
        return {
            "role": "tool",
            "content": [
                {"tool_call_id": r["tool_use_id"], "content": r["content"]}
                for r in results
            ],
        }

    async def list_models(self):
        return self.AVAILABLE_MODELS.get(self.vendor, [])
