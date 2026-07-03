import uuid

import httpx

from agentblocks.agents.providers.base import LLMProvider


class OllamaProvider(LLMProvider):
    """Provider for local Ollama models."""

    def __init__(self, model: str, base_url: str = "http://localhost:11434", timeout: float = 120.0):
        super().__init__()
        self.model = model
        self.client = httpx.AsyncClient(base_url=base_url, timeout=timeout)

    async def chat(self, system, messages, tools=None, temperature=0.1):
        # Convert our internal message format to Ollama's expected format
        ollama_messages = [{"role": "system", "content": system}]
        for msg in messages:
            ollama_messages.append(self._to_ollama_message(msg))

        payload = {
            "model": self.model,
            "messages": ollama_messages,
            "stream": False,
            "options": {"temperature": temperature},
        }
        if tools:
            payload["tools"] = tools

        import asyncio as _asyncio

        last_err = None
        for attempt in range(3):
            try:
                resp = await self.client.post("/api/chat", json=payload)
            except httpx.ConnectError:
                raise ConnectionError(
                    "Could not connect to Ollama. Is it running? Start it with: ollama serve"
                )
            if resp.status_code == 200:
                break
            last_err = f"Ollama error {resp.status_code}: {resp.text[:200]}"
            if resp.status_code >= 500 and attempt < 2:
                await _asyncio.sleep(2.0 * (attempt + 1))
                continue
            raise Exception(last_err)

        msg = resp.json()["message"]

        # Track token usage
        from agentblocks.agents.providers.base import TokenUsage
        raw = resp.json()
        self._track(TokenUsage(
            input_tokens=raw.get("prompt_eval_count", 0),
            output_tokens=raw.get("eval_count", 0),
        ))

        content = []
        if msg.get("content"):
            content.append({"type": "text", "text": msg["content"]})
        for tc in msg.get("tool_calls") or []:
            content.append(
                {
                    "type": "tool_use",
                    "id": tc.get("id", str(uuid.uuid4())),
                    "name": tc["function"]["name"],
                    "input": tc["function"]["arguments"]
                          if isinstance(tc["function"]["arguments"], dict)
                          else {},
                }
            )
        return {"content": content}

    def _to_ollama_message(self, msg: dict) -> dict:
        """Convert internal message format to Ollama's format."""
        role = msg["role"]

        # Tool results: Ollama expects {"role": "tool", "content": "..."}
        if role == "tool":
            # Our format has a list of results; Ollama wants one message per result
            # We concatenate them since Ollama expects a single tool message
            parts = msg.get("content", [])
            if isinstance(parts, list):
                text = "\n".join(r.get("content", "") for r in parts)
            else:
                text = str(parts)
            return {"role": "tool", "content": text}

        # Assistant messages with tool calls
        if role == "assistant":
            content_blocks = msg.get("content", [])
            if isinstance(content_blocks, list):
                text_parts = []
                tool_calls = []
                for block in content_blocks:
                    if isinstance(block, dict):
                        if block.get("type") == "text":
                            text_parts.append(block["text"])
                        elif block.get("type") == "tool_use":
                            tool_calls.append({
                                "id": block.get("id", str(uuid.uuid4())),
                                "function": {
                                    "name": block["name"],
                                    "arguments": block["input"],
                                },
                            })
                result = {"role": "assistant", "content": "\n".join(text_parts)}
                if tool_calls:
                    result["tool_calls"] = tool_calls
                return result
            return {"role": "assistant", "content": str(content_blocks)}

        # User messages pass through
        return msg

    def extract_tool_calls(self, response):
        return [c for c in response["content"] if c["type"] == "tool_use"]

    def extract_text(self, response):
        return "\n".join(c["text"] for c in response["content"] if c["type"] == "text")

    def format_tool_results(self, results):
        return {
            "role": "tool",
            "content": results,  # Keep as list, _to_ollama_message will handle conversion
        }

    async def list_models(self) -> list[dict]:
        resp = await self.client.get("/api/tags")
        resp.raise_for_status()
        return [
            {"name": m["name"], "size": f"{m['size'] / 1e9:.1f} GB"}
            for m in resp.json().get("models", [])
        ]
