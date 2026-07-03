"""Extractor agent — schema-driven structured extraction from free text."""

from agentblocks.agents.presets.base import BaseAgentNode
from agentblocks.agents.presets.prompts.extractor import SYSTEM_PROMPT


class ExtractorAgent(BaseAgentNode):
    node_type = "extractor"
    category = "ai"
    description = "Extracts structured fields from unstructured text using a user-supplied schema."

    TOOLS: list[str] = []   # pure LLM — no tool access
    SYSTEM_PROMPT = SYSTEM_PROMPT

    OUTPUT_SCHEMA = {
        "extracted": {
            "type": "object",
            "required": True,
            "description": "Dict whose keys match the user's target schema.",
            "default": {},
        },
        "confidence": {
            "type": "number",
            "required": True,
            "description": "0.0–1.0 — overall confidence in the extraction.",
            "default": 0.0,
        },
        "missing_fields": {
            "type": "array",
            "required": True,
            "description": "Schema fields the agent could not find in the text.",
            "default": [],
        },
    }
