import os
import re
import threading

from agentblocks.heal.agents.monitor import MonitorAgent
from agentblocks.heal.config.settings import AppSettings, PID_PATH, HEALIX_DIR
from agentblocks.heal.core.pty_proxy import PTYProxy

PROMPT_PATTERN = re.compile(r"[\$#%>]\s*$")
LAST_ERROR_PATH = HEALIX_DIR / "last_error.json"


class Session:
    def __init__(self, settings: AppSettings):
        self.settings = settings
        self.monitor = MonitorAgent(settings.monitor.sensitivity)
        self.pty: PTYProxy | None = None
        self._current_line = ""
        self._last_command = ""
        self._notified = False
        self._last_output_time = 0.0
        self._error_count = 0

    def start(self):
        PID_PATH.parent.mkdir(parents=True, exist_ok=True)
        PID_PATH.write_text(str(os.getpid()))
        try:
            self.pty = PTYProxy(monitor_callback=self._on_output, buffer_size=300)
            self.pty.start()
        finally:
            PID_PATH.unlink(missing_ok=True)

    def _on_output(self, text: str):
        import time
        self._last_output_time = time.time()

        self._current_line += text
        if "\n" in text:
            lines = self._current_line.split("\n")
            for line in lines[:-1]:
                stripped = line.strip()
                if stripped and not PROMPT_PATTERN.match(stripped):
                    self._last_command = stripped
                    self.monitor.track_command(stripped)
            self._current_line = lines[-1]

        self.monitor.feed(text)

        # Check for new errors (compare queue length)
        if self.monitor.error_count > self._error_count and not self._notified:
            self._notified = True
            threading.Thread(target=self._show_notification, daemon=True).start()

    def _show_notification(self):
        """Wait for output to settle, then show a one-line notification."""
        import time
        import json

        while True:
            time.sleep(0.3)
            if time.time() - self._last_output_time >= 0.5:
                break

        error_ctx = self.monitor.consume_error()
        if not error_ctx:
            self._notified = False
            return

        self._error_count = self.monitor.error_count

        if not error_ctx.command and self._last_command:
            error_ctx.command = self._last_command
        error_ctx.working_directory = error_ctx.working_directory or os.getcwd()

        summary = error_ctx.error_type or "Unknown error"
        if error_ctx.error_message:
            summary += f": {error_ctx.error_message}"

        # Save error context to disk so `healix diagnose` can pick it up
        HEALIX_DIR.mkdir(parents=True, exist_ok=True)
        LAST_ERROR_PATH.write_text(json.dumps({
            "command": error_ctx.command,
            "exit_code": error_ctx.exit_code,
            "error_type": error_ctx.error_type,
            "error_message": error_ctx.error_message,
            "traceback": error_ctx.traceback,
            "stderr_output": error_ctx.stderr_output[-2000:],
            "stdout_tail": error_ctx.stdout_tail[-2000:],
            "working_directory": error_ctx.working_directory,
            "terminal_output_buffer": error_ctx.terminal_output_buffer[-3000:],
        }))

        queued = self.monitor.error_count
        extra = f" ({queued} total)" if queued > 1 else ""

        self.pty.inject_output(
            f"\n⚠️  Error detected{extra}: {summary}\n"
            f"   Run \033[1mhealix diagnose\033[0m to investigate and fix.\n\n"
        )

        # Reset for next error detection (but keep the queue)
        self.monitor.reset()
        self._notified = False
