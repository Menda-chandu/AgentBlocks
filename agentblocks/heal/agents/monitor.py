import os

from agentblocks.heal.detectors.base import PatternMatch
from agentblocks.heal.detectors.registry import detect_error
from agentblocks.heal.models.error_context import ErrorContext


class MonitorAgent:
    """Monitors terminal output for error patterns (Tier 1: regex)."""

    def __init__(self, sensitivity="medium"):
        self.sensitivity = sensitivity
        self.pending_error: ErrorContext | None = None
        self._error_queue: list[ErrorContext] = []
        self._accumulator = ""
        self._raw_window = ""  # raw text window for multi-line regex
        self._recent_commands: list[str] = []
        self._output_lines: list[str] = []

    def feed(self, text_chunk: str):
        """Feed a chunk of terminal output for analysis."""
        self._accumulator += text_chunk
        self._raw_window += text_chunk
        # Keep raw window bounded
        if len(self._raw_window) > 20000:
            self._raw_window = self._raw_window[-15000:]

        self._output_lines.extend(text_chunk.splitlines())
        self._output_lines = self._output_lines[-200:]

        if "\n" not in text_chunk:
            return

        # Split: completed lines go to scanning, partial line stays
        buf = self._accumulator
        last_nl = buf.rfind("\n")
        block = buf[: last_nl + 1]
        self._accumulator = buf[last_nl + 1:]

        last_command = self._recent_commands[-1] if self._recent_commands else ""
        match, language = detect_error(block, self._raw_window, last_command)
        if match:
            ctx = self._build_context_from_match(match, language)
            self.pending_error = ctx
            self._error_queue.append(ctx)

    def reset(self):
        """Clear internal state so the next error can be detected."""
        self._accumulator = ""
        self._raw_window = ""
        self.pending_error = None

    def track_command(self, command: str):
        """Track a command that was executed."""
        self._recent_commands.append(command)
        self._recent_commands = self._recent_commands[-10:]

    def get_recent_output(self, n=50) -> str:
        return "\n".join(self._output_lines[-n:])

    def consume_error(self) -> ErrorContext | None:
        """Return and clear the pending error."""
        err = self.pending_error
        self.pending_error = None
        return err

    def consume_all_errors(self) -> list[ErrorContext]:
        """Return and clear all queued errors."""
        errors = list(self._error_queue)
        self._error_queue.clear()
        self.pending_error = None
        return errors

    @property
    def error_count(self) -> int:
        return len(self._error_queue)

    def _build_context_from_match(self, match: PatternMatch, language: str | None) -> ErrorContext:
        return ErrorContext(
            command=self._recent_commands[-1] if self._recent_commands else "",
            exit_code=1,
            error_type=match.error_type,
            error_message=match.error_message,
            traceback=match.traceback,
            stderr_output=self._raw_window[-2000:],
            stdout_tail=self.get_recent_output(50),
            working_directory=os.getcwd(),
            recent_commands=list(self._recent_commands[-10:]),
            terminal_output_buffer=self.get_recent_output(100),
            detected_language=language,
        )
