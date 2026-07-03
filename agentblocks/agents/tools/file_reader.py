import os

from agentblocks.agents.tools.base import BaseTool


class FileReaderTool(BaseTool):
    name = "read_file"
    description = (
        "Read the contents of a file. Optionally specify start_line and end_line "
        "to read a specific range. Use this to examine source code, config files, data files."
    )
    parameters = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Path to the file (relative to project root)"},
            "start_line": {"type": "integer", "description": "First line to read (1-indexed, optional)"},
            "end_line": {"type": "integer", "description": "Last line to read (inclusive, optional)"},
        },
        "required": ["path"],
    }

    def __init__(self, allowed_directory: str):
        self.allowed_directory = os.path.abspath(allowed_directory)

    async def execute(self, params: dict) -> str:
        path = os.path.abspath(os.path.join(self.allowed_directory, params["path"]))

        if not path.startswith(self.allowed_directory):
            return f"Access denied: {params['path']} is outside the allowed directory."
        if not os.path.exists(path):
            return f"File not found: {params['path']}"
        if os.path.isdir(path):
            return f"Path is a directory, not a file: {params['path']}"

        try:
            with open(path, "r", errors="replace") as f:
                lines = f.readlines()
        except Exception as e:
            return f"Error reading file: {e}"

        start = params.get("start_line", 1) - 1
        end = params.get("end_line", len(lines))
        selected = lines[max(0, start):end]

        numbered = [f"{i + start + 1:4d} | {line}" for i, line in enumerate(selected)]
        if len(numbered) > 200:
            numbered = numbered[:200] + [f"... ({len(lines) - 200} more lines)"]
        return "".join(numbered) or "(empty file)"
