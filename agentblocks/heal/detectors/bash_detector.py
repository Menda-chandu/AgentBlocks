import re

from agentblocks.heal.detectors.base import LanguageDetector, PatternMatch

_COMMAND_NOT_FOUND = re.compile(r"(?:bash|sh|zsh): (.+): command not found")
_SYNTAX_ERROR = re.compile(r"syntax error near unexpected token [`'\"](.+?)[`'\"]")
_NOT_FOUND_LINE = re.compile(r"line \d+: (.+): (command not found|not found)")
_NO_SUCH_FILE = re.compile(r"(No such file or directory)")
_PERMISSION_DENIED = re.compile(r"(Permission denied)", re.IGNORECASE)
_EXIT_CODE_ERR = re.compile(r"exited with (non-zero|error) status")


class BashDetector(LanguageDetector):
    language = "bash"
    command_prefixes = ["bash", "sh", "zsh", "fish", "dash"]

    def detect(self, text_block: str, raw_window: str) -> PatternMatch | None:
        m = _COMMAND_NOT_FOUND.search(text_block)
        if m:
            return PatternMatch(
                error_type="CommandNotFoundError",
                error_message=f"{m.group(1)}: command not found",
            )

        m = _SYNTAX_ERROR.search(text_block)
        if m:
            return PatternMatch(
                error_type="SyntaxError",
                error_message=f"syntax error near unexpected token '{m.group(1)}'",
            )

        m = _NOT_FOUND_LINE.search(text_block)
        if m:
            return PatternMatch(
                error_type="CommandNotFoundError",
                error_message=f"{m.group(1)}: {m.group(2)}",
            )

        m = _NO_SUCH_FILE.search(text_block)
        if m:
            return PatternMatch(error_type="FileNotFoundError", error_message="No such file or directory")

        m = _PERMISSION_DENIED.search(text_block)
        if m:
            return PatternMatch(error_type="PermissionError", error_message="Permission denied")

        return None
