from typing import Any, Dict
from agentblocks.engine.node import Node
import asyncio


class ShellCommandNode(Node):
    """Run shell commands"""
    node_type = "shell_command"

    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        # Executor's engine.templating has already substituted {{node.path}}
        # placeholders in the config.
        command = self.config.get("command", "")
        timeout = self.config.get("timeout", 30)
        shell = self.config.get("shell", "/bin/sh")

        proc = await asyncio.create_subprocess_shell(
            command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, executable=shell)

        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            return {"stdout": "", "stderr": "Command timed out", "exit_code": -1}

        return {
            "stdout": stdout.decode().strip(),
            "stderr": stderr.decode().strip(),
            "exit_code": proc.returncode,
            "success": proc.returncode == 0,
        }

    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "shell_command", "description": "Run shell commands, capture stdout/stderr/exit code",
            "config": {"command": {"type": "string"}, "timeout": {"type": "integer", "optional": True}, "shell": {"type": "string", "optional": True}},
            "inputs": [], "outputs": [{"name": "stdout", "type": "string"}, {"name": "exit_code", "type": "integer"}],
        }
