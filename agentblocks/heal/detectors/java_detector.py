import re

from agentblocks.heal.detectors.base import LanguageDetector, PatternMatch

_EXCEPTION_IN_THREAD = re.compile(
    r'Exception in thread "(.+?)" ([\w.]+(?:Exception|Error)): (.+)'
)
_CAUSED_BY = re.compile(r"Caused by: ([\w.]+(?:Exception|Error)): (.+)")
_JAVA_EXCEPTION = re.compile(r"(java\.lang\.\w+(?:Exception|Error)): (.+)")
_COMPILE_ERROR = re.compile(r"[\w/\\.-]+\.java:\d+: error: (.+)")
_STACK_TRACE = re.compile(
    r'(Exception in thread ".+?" .+)\n(?:\tat .+\n)+',
    re.MULTILINE,
)


class JavaDetector(LanguageDetector):
    language = "java"
    command_prefixes = ["java", "javac", "mvn", "gradle", "gradlew", "./gradlew"]

    def detect(self, text_block: str, raw_window: str) -> PatternMatch | None:
        # Full stack trace
        st_match = _STACK_TRACE.search(raw_window)
        if st_match:
            header = _EXCEPTION_IN_THREAD.match(st_match.group(1))
            if header:
                return PatternMatch(
                    error_type=header.group(2).split(".")[-1],
                    error_message=header.group(3).strip(),
                    traceback=st_match.group(0),
                )

        m = _EXCEPTION_IN_THREAD.search(text_block)
        if m:
            return PatternMatch(
                error_type=m.group(2).split(".")[-1],
                error_message=m.group(3).strip(),
            )

        m = _CAUSED_BY.search(text_block)
        if m:
            return PatternMatch(
                error_type=m.group(1).split(".")[-1],
                error_message=m.group(2).strip(),
            )

        m = _JAVA_EXCEPTION.search(text_block)
        if m:
            return PatternMatch(
                error_type=m.group(1).split(".")[-1],
                error_message=m.group(2).strip(),
            )

        m = _COMPILE_ERROR.search(text_block)
        if m:
            return PatternMatch(error_type="CompileError", error_message=m.group(1).strip())

        return None
