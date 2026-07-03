import subprocess

from agentblocks.agents.tools.base import BaseTool


class CommandRunnerTool(BaseTool):
    name = "run_command"
    description = (
        "Execute a read-only shell command and return its output. "
        "Only for inspection: head, tail, cat, wc, ls, python -c, pip list, env, etc. "
        "Never for write operations."
    )
    parameters = {
        "type": "object",
        "properties": {
            "command": {"type": "string", "description": "The shell command to execute"},
        },
        "required": ["command"],
    }

    BLOCKED = [
        "rm ", "mv ", "cp ", "chmod ", "chown ", "sed -i", "dd ", "mkfs",
        "> ", ">> ", "sudo ", "su ", "kill ", "pkill ", "del ", "rmdir ",
    ]

    def __init__(self, working_directory: str):
        self.working_directory = working_directory

    async def execute(self, params: dict) -> str:
        command = params["command"]

        for blocked in self.BLOCKED:
            if blocked in command:
                return f"Blocked: '{command}' contains a write operation ({blocked.strip()})."

        try:
            result = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=15,
                cwd=self.working_directory,
            )
        except subprocess.TimeoutExpired:
            return "Command timed out after 15 seconds."
        except Exception as e:
            return f"Command failed: {e}"

        output = (result.stdout + result.stderr).strip()
        if len(output) > 3000:
            output = output[:3000] + "\n... (output truncated)"
        return output or "(no output)"
