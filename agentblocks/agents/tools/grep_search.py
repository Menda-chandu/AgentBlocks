import os
import re
from pathlib import Path

from agentblocks.agents.tools.base import BaseTool


class GrepSearchTool(BaseTool):
    name = "search_files"
    description = (
        "Search for a text pattern across files in the project. "
        "Returns matching lines with file paths and line numbers. "
        "Use this to find where variables, functions, or imports are defined/used."
    )
    parameters = {
        "type": "object",
        "properties": {
            "pattern": {"type": "string", "description": "Text or regex pattern to search for"},
            "file_pattern": {"type": "string", "description": "Glob pattern to filter files (e.g. '*.py')"},
            "directory": {"type": "string", "description": "Subdirectory to search in (default: project root)"},
        },
        "required": ["pattern"],
    }

    def __init__(self, allowed_directory: str):
        self.allowed_directory = os.path.abspath(allowed_directory)

    async def execute(self, params: dict) -> str:
        search_dir = os.path.abspath(
            os.path.join(self.allowed_directory, params.get("directory", "."))
        )
        if not search_dir.startswith(self.allowed_directory):
            return "Access denied: outside allowed directory."

        try:
            regex = re.compile(params["pattern"], re.IGNORECASE)
        except re.error as e:
            return f"Invalid regex: {e}"

        glob_pat = params.get("file_pattern", "*")
        matches = []
        skip = {".git", "__pycache__", ".venv", "node_modules"}

        for filepath in Path(search_dir).rglob(glob_pat):
            if any(s in filepath.parts for s in skip):
                continue
            if not filepath.is_file():
                continue
            try:
                for i, line in enumerate(filepath.open("r", errors="replace"), 1):
                    if regex.search(line):
                        rel = os.path.relpath(filepath, self.allowed_directory)
                        matches.append(f"{rel}:{i}: {line.rstrip()}")
                        if len(matches) >= 30:
                            matches.append(f"... (results limited to 30)")
                            return "\n".join(matches)
            except (OSError, UnicodeDecodeError):
                continue

        return "\n".join(matches) if matches else f"No matches found for: {params['pattern']}"
