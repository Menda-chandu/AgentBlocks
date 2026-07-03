"""Single source of truth for "what tools exist."

Both BaseAgentNode and the /api/tools endpoint read from this registry.
Adding a new tool means:
  1. Drop a Module under agents/tools/
  2. Add one line to TOOL_REGISTRY mapping its name to (cls, ctor_kwarg, description, write_access)
"""
from __future__ import annotations

from typing import Any, Callable

from agentblocks.agents.tools.base import BaseTool
from agentblocks.agents.tools.command_runner import CommandRunnerTool
from agentblocks.agents.tools.dependency_checker import DependencyCheckerTool
from agentblocks.agents.tools.directory_explorer import DirectoryExplorerTool
from agentblocks.agents.tools.file_patcher import FilePatcherTool
from agentblocks.agents.tools.file_reader import FileReaderTool
from agentblocks.agents.tools.git_inspector import GitInspectorTool
from agentblocks.agents.tools.grep_search import GrepSearchTool


# Each entry: tool_name → {
#   "cls":          tool class
#   "kwarg":        constructor kwarg for the working dir ("allowed_directory" | "working_directory")
#   "description":  one-line summary surfaced to the UI builder
#   "write":        True if the tool can modify files / state on disk
# }
TOOL_REGISTRY: dict[str, dict[str, Any]] = {
    "read_file": {
        "cls": FileReaderTool,
        "kwarg": "allowed_directory",
        "description": "Read file contents (optionally a line range). Stays inside the working directory.",
        "write": False,
    },
    "list_directory": {
        "cls": DirectoryExplorerTool,
        "kwarg": "allowed_directory",
        "description": "List the directory tree up to a configurable depth. Skips .git, __pycache__, .venv, node_modules.",
        "write": False,
    },
    "search_files": {
        "cls": GrepSearchTool,
        "kwarg": "allowed_directory",
        "description": "Grep-style text or regex search across project files. Returns up to 30 matches with line numbers.",
        "write": False,
    },
    "run_command": {
        "cls": CommandRunnerTool,
        "kwarg": "working_directory",
        "description": "Execute a read-only shell command (write operations are blocked). 15-second timeout.",
        "write": False,
    },
    "git_inspect": {
        "cls": GitInspectorTool,
        "kwarg": "working_directory",
        "description": "Inspect git log / diff / blame / status for the working directory.",
        "write": False,
    },
    "check_dependencies": {
        "cls": DependencyCheckerTool,
        "kwarg": "working_directory",
        "description": "Check Python packages installed or read requirements.txt.",
        "write": False,
    },
    "patch_file": {
        "cls": FilePatcherTool,
        "kwarg": "allowed_directory",
        "description": "Modify a file in place. Creates a .healix.bak backup first. WRITE ACCESS — use with care.",
        "write": True,
    },
}


def list_tools() -> list[dict[str, Any]]:
    """List every available tool — for the UI builder and /api/tools.

    Each entry has {name, description, write, parameters} where parameters
    is the JSON Schema the tool exposes to the LLM.
    """
    out = []
    for name, meta in TOOL_REGISTRY.items():
        # Instantiate with a dummy path to read the tool's parameters schema.
        # We can't get .parameters as a classmethod since it's an instance property,
        # so this constructs throwaway instances. Cheap — they don't open files.
        tmp = meta["cls"](**{meta["kwarg"]: "."})
        out.append({
            "name": name,
            "description": meta["description"],
            "write": meta["write"],
            "parameters": tmp.parameters,
        })
    return out


def build_tool(name: str, working_dir: str) -> BaseTool:
    """Construct a tool by name with the given working directory.

    The registry knows which kwarg each tool's constructor wants
    (allowed_directory vs. working_directory) and passes it transparently.
    """
    meta = TOOL_REGISTRY.get(name)
    if not meta:
        raise ValueError(
            f"Unknown tool: {name!r}. Available: {sorted(TOOL_REGISTRY)}"
        )
    return meta["cls"](**{meta["kwarg"]: working_dir})


def build_tools(names: list[str], working_dir: str) -> list[BaseTool]:
    """Convenience: build many tools from a list of names."""
    return [build_tool(n, working_dir) for n in names]
