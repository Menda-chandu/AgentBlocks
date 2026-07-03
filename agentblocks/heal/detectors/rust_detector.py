import re

from agentblocks.heal.detectors.base import LanguageDetector, PatternMatch

_COMPILE_ERROR = re.compile(r"^error(?:\[E\d+\])?: (.+)$", re.MULTILINE)
_PANIC = re.compile(r"thread '.+' panicked at '(.+)'")
_PANIC_NEW = re.compile(r"thread '.+' panicked at (.+):\n(.+)")  # Rust 1.73+ format
_COMPILE_BLOCK = re.compile(
    r"(error(?:\[E\d+\])?: .+)\n(?:.*\n)*? *-->.+:\d+:\d+",
    re.MULTILINE,
)


class RustDetector(LanguageDetector):
    language = "rust"
    command_prefixes = ["cargo", "rustc"]

    def detect(self, text_block: str, raw_window: str) -> PatternMatch | None:
        # Panic with stack trace
        m = _PANIC_NEW.search(raw_window)
        if m:
            return PatternMatch(
                error_type="panic",
                error_message=f"{m.group(1)}: {m.group(2).strip()}",
                traceback=m.group(0),
            )

        m = _PANIC.search(text_block)
        if m:
            return PatternMatch(error_type="panic", error_message=m.group(1).strip())

        # Compiler error block
        cb_match = _COMPILE_BLOCK.search(raw_window)
        if cb_match:
            return PatternMatch(
                error_type="CompileError",
                error_message=cb_match.group(1).strip(),
                traceback=cb_match.group(0),
            )

        m = _COMPILE_ERROR.search(text_block)
        if m:
            return PatternMatch(error_type="CompileError", error_message=m.group(1).strip())

        return None
