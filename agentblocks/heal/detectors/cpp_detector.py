import re

from agentblocks.heal.detectors.base import LanguageDetector, PatternMatch

_COMPILE_ERROR = re.compile(r"[\w/\\.-]+\.(?:cpp|c|cc|cxx|h|hpp):\d+:\d+: error: (.+)")
_UNDEFINED_REF = re.compile(r"undefined reference to `(.+)'")
_LINKER_ERROR = re.compile(r"ld(?:\.lld)?: error: (.+)")
_SEGFAULT = re.compile(r"(Segmentation fault|SIGSEGV|core dumped)", re.IGNORECASE)
_FATAL_ERROR = re.compile(r"fatal error: (.+): No such file or directory")
_MAKE_ERROR = re.compile(r"make(?:\[\d+\])?: \*\*\* .+ Error \d+")


class CppDetector(LanguageDetector):
    language = "c++"
    command_prefixes = ["g++", "gcc", "clang", "clang++", "make", "cmake", "cc"]

    def detect(self, text_block: str, raw_window: str) -> PatternMatch | None:
        m = _FATAL_ERROR.search(text_block)
        if m:
            return PatternMatch(
                error_type="MissingHeaderError",
                error_message=f"{m.group(1)}: No such file or directory",
            )

        m = _COMPILE_ERROR.search(text_block)
        if m:
            return PatternMatch(error_type="CompileError", error_message=m.group(1).strip())

        m = _UNDEFINED_REF.search(text_block)
        if m:
            return PatternMatch(
                error_type="LinkerError",
                error_message=f"undefined reference to '{m.group(1)}'",
            )

        m = _LINKER_ERROR.search(text_block)
        if m:
            return PatternMatch(error_type="LinkerError", error_message=m.group(1).strip())

        m = _SEGFAULT.search(text_block)
        if m:
            return PatternMatch(error_type="SegmentationFault", error_message=m.group(1))

        if _MAKE_ERROR.search(text_block):
            return PatternMatch(error_type="BuildError", error_message="make reported a build failure")

        return None
