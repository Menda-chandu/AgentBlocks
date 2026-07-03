import re

from agentblocks.heal.detectors.base import LanguageDetector, PatternMatch

_JS_EXCEPTION = re.compile(
    r"^(TypeError|ReferenceError|SyntaxError|RangeError|URIError|EvalError|Error): (.+)$",
    re.MULTILINE,
)
_MODULE_NOT_FOUND = re.compile(r"Error: Cannot find module '(.+)'")
_UNHANDLED_REJECTION = re.compile(r"UnhandledPromiseRejectionWarning: (\w+Error): (.+)")
_STACK_TRACE = re.compile(
    r"((?:TypeError|ReferenceError|SyntaxError|RangeError|Error): .+)\n(?:\s+at .+\n)+",
    re.MULTILINE,
)


class JavaScriptDetector(LanguageDetector):
    language = "javascript"
    command_prefixes = ["node", "nodejs", "npx", "npm", "bun", "deno", "ts-node"]

    def detect(self, text_block: str, raw_window: str) -> PatternMatch | None:
        # Multi-line stack trace
        st_match = _STACK_TRACE.search(raw_window)
        if st_match:
            header_match = _JS_EXCEPTION.match(st_match.group(1))
            if header_match:
                return PatternMatch(
                    error_type=header_match.group(1),
                    error_message=header_match.group(2).strip(),
                    traceback=st_match.group(0),
                )

        m = _MODULE_NOT_FOUND.search(text_block)
        if m:
            return PatternMatch(
                error_type="ModuleNotFoundError",
                error_message=f"Cannot find module '{m.group(1)}'",
            )

        m = _UNHANDLED_REJECTION.search(text_block)
        if m:
            return PatternMatch(error_type=m.group(1), error_message=m.group(2).strip())

        m = _JS_EXCEPTION.search(text_block)
        if m:
            return PatternMatch(error_type=m.group(1), error_message=m.group(2).strip())

        return None
