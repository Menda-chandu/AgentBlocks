import subprocess

from agentblocks.agents.tools.base import BaseTool


class DependencyCheckerTool(BaseTool):
    name = "check_dependencies"
    description = (
        "Check Python dependencies. Actions: 'list' (installed packages), "
        "'requirements' (read requirements.txt), 'check' (check if a package is installed)."
    )
    parameters = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["list", "requirements", "check"],
                "description": "What to check",
            },
            "package": {"type": "string", "description": "Package name (for 'check' action)"},
        },
        "required": ["action"],
    }

    def __init__(self, working_directory: str):
        self.working_directory = working_directory

    async def execute(self, params: dict) -> str:
        action = params["action"]

        if action == "list":
            r = subprocess.run(
                "pip list --format=columns", shell=True,
                capture_output=True, text=True, timeout=10,
            )
            return r.stdout[:3000] if r.stdout else r.stderr

        if action == "requirements":
            import os
            req_path = os.path.join(self.working_directory, "requirements.txt")
            if os.path.exists(req_path):
                with open(req_path) as f:
                    return f.read()[:2000]
            return "No requirements.txt found."

        if action == "check":
            pkg = params.get("package", "")
            r = subprocess.run(
                f"pip show {pkg}", shell=True,
                capture_output=True, text=True, timeout=10,
            )
            return r.stdout if r.stdout else f"Package '{pkg}' is not installed."

        return f"Unknown action: {action}"
