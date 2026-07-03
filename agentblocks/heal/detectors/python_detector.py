import re

from agentblocks.heal.detectors.base import LanguageDetector, PatternMatch

_SINGLE_LINE_PATTERNS = {
    "python_exception": re.compile(r"^(\w+Error): (.+)$", re.MULTILINE),
    "file_not_found": re.compile(r"(No such file or directory|FileNotFoundError)"),
    "module_not_found": re.compile(r"ModuleNotFoundError: (No module named .+)"),
    "permission_denied": re.compile(r"(Permission denied)", re.IGNORECASE),
    "connection_error": re.compile(r"(ConnectionError|ConnectionRefused|TimeoutError|ECONNREFUSED)"),
    "memory_error": re.compile(r"(MemoryError|OOM|out of memory)", re.IGNORECASE),
    "segfault": re.compile(r"(Segmentation fault|core dumped)"),
}

_TRACEBACK_PATTERN = re.compile(
    r"Traceback \(most recent call last\):.*?(\w+Error):?\s*(.+)", re.DOTALL
)


class PythonDetector(LanguageDetector):
    language = "python"
    command_prefixes = ["python", "python3", "py", "pytest", "python3.10", "python3.11", "python3.12"]

    def detect(self, text_block: str, raw_window: str) -> PatternMatch | None:
        # Multi-line traceback takes priority
        tb_match = _TRACEBACK_PATTERN.search(raw_window)
        if tb_match:
            return PatternMatch(
                error_type=tb_match.group(1),
                error_message=tb_match.group(2).split("\n")[0].strip(),
                traceback=tb_match.group(0),
            )

        for pattern_name, pattern in _SINGLE_LINE_PATTERNS.items():
            m = pattern.search(text_block)
            if m:
                error_type = m.group(1) if m.lastindex and m.lastindex >= 1 else pattern_name
                error_msg = m.group(2) if m.lastindex and m.lastindex >= 2 else ""
                return PatternMatch(
                    error_type=str(error_type),
                    error_message=str(error_msg).split("\n")[0].strip(),
                )

        return None
