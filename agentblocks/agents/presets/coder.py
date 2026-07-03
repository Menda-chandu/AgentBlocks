"""Coder agent — read+write coding agent. The only preset with patch_file access."""

from agentblocks.agents.presets.base import BaseAgentNode
from agentblocks.agents.presets.prompts.coder import SYSTEM_PROMPT


class CoderAgent(BaseAgentNode):
    node_type = "coder"
    category = "ai"
    description = "Read + write coding agent. Modifies source files (with .healix.bak backups) to satisfy a task."

    TOOLS = [
        "read_file",
        "search_files",
        "list_directory",
        "run_command",
        "git_inspect",
        "patch_file",   # write access — handle with care
    ]

    SYSTEM_PROMPT = SYSTEM_PROMPT

    OUTPUT_SCHEMA = {
        "changes": {
            "type": "array",
            "required": True,
            "description": "List of {filepath, summary} dicts for each file the agent patched.",
            "default": [],
        },
        "explanation": {
            "type": "string",
            "required": True,
            "description": "2–4 sentence rationale tying the changes to the task.",
        },
        "verified": {
            "type": "boolean",
            "required": True,
            "description": "True only if the agent ran a verification step that passed.",
            "default": False,
        },
    }
