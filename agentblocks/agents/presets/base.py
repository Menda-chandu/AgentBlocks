"""BaseAgentNode — the substrate every preset and custom agent inherits from.

Concrete subclasses define five class attributes:
  node_type       : str        — registered type name in YAML
  category        : str        — usually "ai" (drives editor color)
  description     : str        — surfaced in /api/nodes
  TOOLS           : list[str]  — tool names from agentblocks.agents.tools.registry
  SYSTEM_PROMPT   : str        — opinionated prompt with strict JSON instruction
  OUTPUT_SCHEMA   : dict       — {field_name: {type, required, default?, description?}}

The base class handles every round of plumbing: provider selection from
AppSettings (with per-node api_key override), tool instantiation, the ReAct
loop run, JSON coercion, output-schema validation, and structured return.
"""
from __future__ import annotations

import os
from typing import Any, Dict, List

from agentblocks.engine.node import Node
from agentblocks.agents.core.agentic_loop import AgenticLoop
from agentblocks.agents.core.json_parser import parse_json_response
from agentblocks.agents.providers.factory import create_provider
from agentblocks.agents.tools.registry import build_tools


# Subclasses populate these as class attributes. Defaults here are sentinels
# so a misconfigured subclass surfaces a clear error instead of running
# silently against a blank prompt.
class BaseAgentNode(Node):
    node_type: str = ""
    category: str = "ai"
    description: str = "An autonomous LLM agent."
    TOOLS: List[str] = []
    SYSTEM_PROMPT: str = ""
    OUTPUT_SCHEMA: Dict[str, Dict[str, Any]] = {}

    # ─────────────────────────────────────────────────────────────────
    # Schema — drives both the engine validator and the visual editor
    # ─────────────────────────────────────────────────────────────────
    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": cls.node_type,
            "description": cls.description,
            "config": {
                "task":            {"type": "string"},
                "context":         {"type": "string", "optional": True},
                "provider":        {"type": "string", "optional": True,
                                    "enum": ["ollama", "openai", "anthropic", "groq"]},
                "model":           {"type": "string", "optional": True},
                "max_iterations":  {"type": "integer", "optional": True},
                "working_dir":     {"type": "string", "optional": True},
                "api_key":         {"type": "string", "optional": True},
            },
            "inputs": [],
            "outputs": [
                {"name": k, "type": v.get("type", "any")}
                for k, v in cls.OUTPUT_SCHEMA.items()
            ] + [
                {"name": "_agent", "type": "object"},  # introspection: tool_history, usage
            ],
        }

    # ─────────────────────────────────────────────────────────────────
    # Execute
    # ─────────────────────────────────────────────────────────────────
    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        from agentblocks.config.settings import AppSettings

        # Validate subclass wiring
        if not self.SYSTEM_PROMPT:
            raise RuntimeError(
                f"Agent {self.node_type!r} has no SYSTEM_PROMPT set."
            )
        if not self.OUTPUT_SCHEMA:
            raise RuntimeError(
                f"Agent {self.node_type!r} has no OUTPUT_SCHEMA set."
            )

        # 1. Provider configuration — same pattern as nodes/builtin/llm.py
        settings = AppSettings.load()
        provider_name = self.config.get("provider", settings.heal.provider)
        model         = self.config.get("model")  or settings.heal.model

        heal = settings.heal.model_copy()
        heal.provider = provider_name
        heal.model = model

        api_key = self.config.get("api_key")
        if api_key:
            key_field = {
                "openai":    "openai_api_key",
                "anthropic": "anthropic_api_key",
                "groq":      "groq_api_key",
            }.get(provider_name)
            if key_field:
                setattr(heal, key_field, api_key)

        provider = create_provider(heal)

        # 2. Tool instantiation
        working_dir = self.config.get("working_dir") or os.getcwd()
        tools = build_tools(self.TOOLS, working_dir)

        # 3. Build the user message — task + optional context.
        # The engine's templating layer has already substituted any
        # {{node.path}} placeholders into config strings before we get here.
        #
        # We wrap each section in explicit XML-style markers so the LLM has
        # an unambiguous structural cue: TASK is the instruction, CONTEXT is
        # the data. Without these, agents like `summarizer` can confuse a
        # short or empty context with the task itself and echo the task back
        # as their output.
        task = self.config.get("task", "").strip()
        if not task:
            raise ValueError(
                f"Agent {self.node_type!r}: 'task' config field is required."
            )
        context = self.config.get("context", "").strip()
        if context:
            message = (
                f"<TASK>\n{task}\n</TASK>\n\n"
                f"<CONTEXT>\n{context}\n</CONTEXT>"
            )
        else:
            message = f"<TASK>\n{task}\n</TASK>"

        # 4. Run the agentic loop
        loop = AgenticLoop(
            provider=provider,
            tools=tools,
            system_prompt=self.SYSTEM_PROMPT,
            max_iterations=int(self.config.get("max_iterations", 15)),
        )
        result = await loop.run(message)

        # 5. Coerce LLM output to declared schema
        parsed = parse_json_response(result.get("response", ""), {})
        validated = self._validate_output(parsed)

        # 6. Return structured fields + introspection
        return {
            **validated,
            "_agent": {
                "iterations":    result.get("iterations", 0),
                "tool_history":  result.get("tool_history", []),
                "input_tokens":  result.get("input_tokens", 0),
                "output_tokens": result.get("output_tokens", 0),
                "raw_response":  result.get("response", ""),
            },
        }

    # ─────────────────────────────────────────────────────────────────
    # OUTPUT_SCHEMA validation
    # ─────────────────────────────────────────────────────────────────
    def _validate_output(self, parsed: Dict[str, Any]) -> Dict[str, Any]:
        """Fill defaults for missing optional fields. Raise on missing required.

        Keeps the contract simple: type strings ("string", "integer", "number",
        "boolean", "array", "object", "any") are documentation only. We don't
        coerce types — if the LLM returned a string when we wanted a list, the
        downstream node sees a string and surfaces its own error.
        """
        if not isinstance(parsed, dict):
            parsed = {}

        result: Dict[str, Any] = {}
        missing_required: list[str] = []

        for field, meta in self.OUTPUT_SCHEMA.items():
            if field in parsed:
                result[field] = parsed[field]
                continue
            if meta.get("required", True):
                if "default" in meta:
                    result[field] = meta["default"]
                else:
                    missing_required.append(field)
            else:
                # Optional field with no value — use default if provided
                if "default" in meta:
                    result[field] = meta["default"]

        if missing_required:
            raise RuntimeError(
                f"Agent {self.node_type!r} returned JSON missing required field(s): "
                f"{', '.join(missing_required)}. Got keys: {sorted(parsed.keys())}"
            )

        # Pass-through any extra keys the LLM produced that aren't in the
        # declared schema — useful when iterating on the output spec.
        for key in parsed:
            if key not in result:
                result[key] = parsed[key]

        return result
