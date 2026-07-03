import json
import re
import uuid


class AgenticLoop:
    """Single-threaded agentic loop — while(tool_call) → execute → feed → repeat."""

    def __init__(self, provider, tools, system_prompt, on_tool_call=None, max_iterations=20):
        self.provider = provider
        self.tools = {t.name: t for t in tools}
        self.tool_schemas = [t.schema() for t in tools]
        self.system_prompt = system_prompt
        self.on_tool_call = on_tool_call
        self.max_iterations = max_iterations

    async def run(self, initial_message: str) -> dict:
        messages = [{"role": "user", "content": initial_message}]
        tool_history = []
        iteration = 0
        # Snapshot token counts at start so we get delta for this run
        start_in = self.provider.total_usage.input_tokens
        start_out = self.provider.total_usage.output_tokens

        while iteration < self.max_iterations:
            iteration += 1

            response = await self.provider.chat(
                system=self.system_prompt,
                messages=messages,
                tools=self.tool_schemas,
            )

            tool_calls = self.provider.extract_tool_calls(response)

            # Some models emit tool calls as text instead of using the API
            if not tool_calls:
                text = self.provider.extract_text(response)
                tool_calls = self._extract_text_tool_calls(text)
                if tool_calls:
                    # Rewrite response to include the parsed tool calls
                    response["content"] = [{"type": "tool_use", **tc} for tc in tool_calls]

            if not tool_calls:
                return {
                    "response": self.provider.extract_text(response),
                    "tool_history": tool_history,
                    "iterations": iteration,
                    "input_tokens": self.provider.total_usage.input_tokens - start_in,
                    "output_tokens": self.provider.total_usage.output_tokens - start_out,
                }

            messages.append({"role": "assistant", "content": response["content"]})

            tool_results = []
            for call in tool_calls:
                name, inp, tid = call["name"], call["input"], call["id"]

                if self.on_tool_call:
                    self.on_tool_call(name, inp)

                if name in self.tools:
                    try:
                        result = await self.tools[name].execute(inp)
                    except Exception as e:
                        result = f"Tool error: {e}"
                else:
                    result = f"Unknown tool: {name}"

                tool_history.append(
                    {"tool": name, "input": inp, "output": result[:2000], "iteration": iteration}
                )
                tool_results.append({"tool_use_id": tid, "content": result[:3000]})

            messages.append(self.provider.format_tool_results(tool_results))

        return {
            "response": "Investigation reached maximum steps.",
            "tool_history": tool_history,
            "iterations": iteration,
            "input_tokens": self.provider.total_usage.input_tokens - start_in,
            "output_tokens": self.provider.total_usage.output_tokens - start_out,
        }

    def _extract_text_tool_calls(self, text: str) -> list[dict]:
        """Parse tool calls that the model wrote as text instead of using the API."""
        calls = []
        # Find JSON objects that look like tool calls
        for m in re.finditer(r'"name"\s*:\s*"(\w+)"\s*,\s*"parameters"\s*:', text):
            name = m.group(1)
            if name not in self.tools:
                continue
            # Find the opening brace before "name" and match the full object
            start = text.rfind("{", 0, m.start())
            if start < 0:
                continue
            depth = 0
            for i in range(start, len(text)):
                if text[i] == "{":
                    depth += 1
                elif text[i] == "}":
                    depth -= 1
                    if depth == 0:
                        try:
                            obj = json.loads(text[start : i + 1])
                            calls.append({
                                "id": str(uuid.uuid4())[:8],
                                "name": obj["name"],
                                "input": obj.get("parameters", {}),
                            })
                        except (json.JSONDecodeError, KeyError):
                            pass
                        break
        return calls
