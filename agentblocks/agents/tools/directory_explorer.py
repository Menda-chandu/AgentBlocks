import os

from agentblocks.agents.tools.base import BaseTool


class DirectoryExplorerTool(BaseTool):
    name = "list_directory"
    description = (
        "List files and subdirectories in a directory. "
        "Use this to understand the project structure."
    )
    parameters = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Directory path (default: project root)"},
            "max_depth": {"type": "integer", "description": "Max depth to recurse (default: 2)"},
        },
        "required": [],
    }

    def __init__(self, allowed_directory: str):
        self.allowed_directory = os.path.abspath(allowed_directory)

    async def execute(self, params: dict) -> str:
        rel = params.get("path", ".")
        path = os.path.abspath(os.path.join(self.allowed_directory, rel))

        if not path.startswith(self.allowed_directory):
            return "Access denied: outside allowed directory."
        if not os.path.isdir(path):
            return f"Not a directory: {rel}"

        max_depth = params.get("max_depth", 2)
        lines = []
        skip = {".git", "__pycache__", ".venv", "node_modules", ".tox"}

        for root, dirs, files in os.walk(path):
            depth = root.replace(path, "").count(os.sep)
            if depth >= max_depth:
                dirs.clear()
                continue
            dirs[:] = sorted(d for d in dirs if d not in skip)
            indent = "  " * depth
            lines.append(f"{indent}{os.path.basename(root)}/")
            for f in sorted(files)[:50]:
                lines.append(f"{indent}  {f}")
            if len(lines) > 200:
                lines.append("... (truncated)")
                return "\n".join(lines)

        return "\n".join(lines) or "(empty directory)"
