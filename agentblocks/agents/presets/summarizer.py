"""Summarizer agent — pure-LLM, no tools."""

from agentblocks.agents.presets.base import BaseAgentNode
from agentblocks.agents.presets.prompts.summarizer import SYSTEM_PROMPT


class SummarizerAgent(BaseAgentNode):
    node_type = "summarizer"
    category = "ai"
    description = "Condenses long-form text into a faithful summary plus key points."

    TOOLS: list[str] = []   # pure LLM — no tool access
    SYSTEM_PROMPT = SYSTEM_PROMPT

    OUTPUT_SCHEMA = {
        "summary": {
            "type": "string",
            "required": True,
            "description": "Flowing prose summary, 2–6 sentences.",
        },
        "key_points": {
            "type": "array",
            "required": True,
            "description": "3–7 short bullets capturing the essential points.",
            "default": [],
        },
        "word_count": {
            "type": "integer",
            "required": False,
            "default": 0,
            "description": "Approximate word count of the summary.",
        },
    }
