import subprocess

from agentblocks.agents.tools.base import BaseTool


class GitInspectorTool(BaseTool):
    name = "git_inspect"
    description = (
        "Inspect git history for recent changes. "
        "Actions: 'log' (recent commits), 'diff' (changes to a file), "
        "'blame' (who changed each line), 'status' (current state)."
    )
    parameters = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["log", "diff", "blame", "status"],
                "description": "What to inspect",
            },
            "file": {"type": "string", "description": "File path (required for diff and blame)"},
            "n": {"type": "integer", "description": "Number of commits for log (default: 5)"},
        },
        "required": ["action"],
    }

    def __init__(self, working_directory: str):
        self.working_directory = working_directory

    async def execute(self, params: dict) -> str:
        action = params["action"]
        file_path = params.get("file", "")
        n = params.get("n", 5)

        commands = {
            "log": f"git log --oneline -n {n}",
            "diff": f"git diff HEAD~3 -- {file_path}" if file_path else "git diff HEAD~3",
            "blame": f"git blame {file_path}" if file_path else "echo 'Error: file required for blame'",
            "status": "git status --short",
        }

        cmd = commands.get(action, "echo 'Unknown action'")
        try:
            result = subprocess.run(
                cmd, shell=True, capture_output=True, text=True,
                timeout=10, cwd=self.working_directory,
            )
        except subprocess.TimeoutExpired:
            return "Git command timed out."

        output = (result.stdout or result.stderr or "(no output)").strip()
        if len(output) > 3000:
            output = output[:3000] + "\n... (truncated)"
        return output
