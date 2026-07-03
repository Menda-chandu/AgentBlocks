"""Researcher agent — read-only codebase investigation."""

from agentblocks.agents.presets.base import BaseAgentNode
from agentblocks.agents.presets.prompts.researcher import SYSTEM_PROMPT


class ResearcherAgent(BaseAgentNode):
    node_type = "researcher"
    category = "ai"
    description = "Investigates a codebase or document corpus and returns evidence-backed findings."

    TOOLS = [
        "read_file",
        "search_files",
        "list_directory",
        "run_command",
        "git_inspect",
    ]

    SYSTEM_PROMPT = SYSTEM_PROMPT

    OUTPUT_SCHEMA = {
        "findings": {
            "type": "array",
            "required": True,
            "description": "List of {topic, evidence, source} dicts.",
        },
        "summary": {
            "type": "string",
            "required": True,
            "description": "Cohesive 2–4 sentence synthesis.",
        },
        "sources_consulted": {
            "type": "array",
            "required": True,
            "description": "Files / commands actually consulted during investigation.",
            "default": [],
        },
    }
