import re

from agentblocks.heal.detectors.base import LanguageDetector, PatternMatch

_PANIC = re.compile(r"^panic: (.+)$", re.MULTILINE)
_COMPILE_ERROR = re.compile(r"^\.?/?[\w/.-]+\.go:\d+:\d+: (.+)$", re.MULTILINE)
_INTERFACE_CONVERSION = re.compile(r"(interface conversion: .+)")
_GOROUTINE_TRACE = re.compile(
    r"(panic: .+)\n\ngoroutine \d+ \[running\]:\n(.+\n)+",
    re.MULTILINE,
)
_UNDEFINED = re.compile(r"undefined: (\S+)")


class GoDetector(LanguageDetector):
    language = "go"
    command_prefixes = ["go"]

    def detect(self, text_block: str, raw_window: str) -> PatternMatch | None:
        # Goroutine stack trace
        gt_match = _GOROUTINE_TRACE.search(raw_window)
        if gt_match:
            panic_match = _PANIC.search(gt_match.group(0))
            if panic_match:
                return PatternMatch(
                    error_type="panic",
                    error_message=panic_match.group(1).strip(),
                    traceback=gt_match.group(0),
                )

        m = _PANIC.search(text_block)
        if m:
            return PatternMatch(error_type="panic", error_message=m.group(1).strip())

        m = _COMPILE_ERROR.search(text_block)
        if m:
            return PatternMatch(error_type="CompileError", error_message=m.group(1).strip())

        m = _UNDEFINED.search(text_block)
        if m:
            return PatternMatch(error_type="UndefinedError", error_message=f"undefined: {m.group(1)}")

        m = _INTERFACE_CONVERSION.search(text_block)
        if m:
            return PatternMatch(error_type="InterfaceConversionError", error_message=m.group(1).strip())

        return None
