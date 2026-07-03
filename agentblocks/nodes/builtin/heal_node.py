import asyncio
import os
from typing import Any, Dict

from agentblocks.engine.node import Node


class SelfHealNode(Node):
    """Explicitly invoke the Healix self-healing pipeline on a command or piped error output.

    Two usage modes:

    1. Provide ``command`` in config — the node runs the command, captures output,
       and if it exits non-zero, kicks off diagnosis + repair.

    2. Omit ``command`` and wire ``stdout``, ``stderr``, ``exit_code`` from a prior
       ``shell_command`` node — the node operates on the already-captured output.

    Outputs
    -------
    fixed           bool   — whether a repair was applied and verified
    fault_category  str    — detected fault type (e.g. "Dependency Issue")
    session_id      str    — heal session log ID for later review with ``agentblocks heal log``
    """

    node_type = "self_heal"

    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        from agentblocks.config.settings import AppSettings
        from agentblocks.heal.core.orchestrator import Orchestrator
        from agentblocks.heal.core.logger import SessionLogger
        from agentblocks.heal.models.error_context import ErrorContext

        settings = AppSettings.load()
        working_dir = self.config.get("working_dir") or inputs.get("working_dir") or os.getcwd()
        # Executor's engine.templating has already substituted {{node.path}}
        # placeholders in the config.
        command = self.config.get("command", "")
        diagnose_only = self.config.get("diagnose_only", False)
        auto_accept = self.config.get("auto_accept", True)
        language_hint = self.config.get("language_hint")

        if command:
            # Run the command and capture output
            proc = await asyncio.create_subprocess_shell(
                command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=working_dir,
            )
            stdout_bytes, stderr_bytes = await proc.communicate()
            stdout = stdout_bytes.decode(errors="replace")
            stderr = stderr_bytes.decode(errors="replace")
            exit_code = proc.returncode
        else:
            # Accept piped output from a prior shell_command node
            stdout = str(inputs.get("stdout", ""))
            stderr = str(inputs.get("stderr", ""))
            exit_code = int(inputs.get("exit_code", 1))

        if exit_code == 0:
            return {
                "fixed": True,
                "fault_category": "none",
                "session_id": "",
            }

        # Build ErrorContext, using MonitorAgent for language detection when possible
        combined_output = (stdout + "\n" + stderr).strip()
        try:
            from agentblocks.heal.agents.monitor import MonitorAgent
            monitor = MonitorAgent(settings.heal.monitor.sensitivity)
            if command:
                monitor.track_command(command)
            monitor.feed(combined_output + "\n")
            error_ctx = monitor.consume_error()
        except Exception:
            error_ctx = None

        if error_ctx is None:
            error_ctx = ErrorContext(
                command=command or "(piped)",
                exit_code=exit_code,
                error_type="RuntimeError",
                error_message=stderr or stdout,
                stderr_output=stderr,
                stdout_tail=stdout[-2000:],
                working_directory=working_dir,
                terminal_output_buffer=combined_output[-3000:],
                detected_language=language_hint,
            )

        if language_hint:
            error_ctx.detected_language = language_hint
        error_ctx.working_directory = working_dir

        session_logger = SessionLogger()
        orch = Orchestrator(
            settings=settings.heal,
            logger=session_logger,
            auto_accept=auto_accept,
            diagnose_only=diagnose_only,
            retry=False,
        )

        fixed = await orch.handle_error(error_ctx, working_dir)

        return {
            "fixed": fixed,
            "fault_category": error_ctx.error_type or "Unknown",
            "session_id": session_logger.session_id,
        }

    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "self_heal",
            "description": (
                "Invoke the Healix self-healing pipeline to diagnose and repair errors. "
                "Provide 'command' in config to run a command and heal on failure, "
                "or wire stdout/stderr/exit_code inputs from a prior shell_command node."
            ),
            "config": {
                "command": {"type": "string", "optional": True,
                            "description": "Shell command to run and heal on failure"},
                "working_dir": {"type": "string", "optional": True},
                "diagnose_only": {"type": "boolean", "optional": True, "default": False},
                "auto_accept": {"type": "boolean", "optional": True, "default": True},
                "language_hint": {"type": "string", "optional": True,
                                  "description": "e.g. 'python', 'go', 'javascript'"},
            },
            "inputs": [
                {"name": "stdout", "type": "string", "required": False},
                {"name": "stderr", "type": "string", "required": False},
                {"name": "exit_code", "type": "integer", "required": False},
            ],
            "outputs": [
                {"name": "fixed", "type": "boolean"},
                {"name": "fault_category", "type": "string"},
                {"name": "session_id", "type": "string"},
            ],
        }
