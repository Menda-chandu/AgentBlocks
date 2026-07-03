import os

from agentblocks.heal.detectors.base import LanguageDetector, PatternMatch
from agentblocks.heal.detectors.bash_detector import BashDetector
from agentblocks.heal.detectors.cpp_detector import CppDetector
from agentblocks.heal.detectors.go_detector import GoDetector
from agentblocks.heal.detectors.java_detector import JavaDetector
from agentblocks.heal.detectors.javascript_detector import JavaScriptDetector
from agentblocks.heal.detectors.python_detector import PythonDetector
from agentblocks.heal.detectors.rust_detector import RustDetector

_DETECTORS: list[LanguageDetector] = [
    PythonDetector(),
    JavaScriptDetector(),
    GoDetector(),
    RustDetector(),
    BashDetector(),
    JavaDetector(),
    CppDetector(),
]

_PREFIX_MAP: dict[str, LanguageDetector] = {
    prefix: detector
    for detector in _DETECTORS
    for prefix in detector.command_prefixes
}


def get_detector_for_command(command: str) -> LanguageDetector | None:
    """Return the language detector that matches the command's binary name."""
    if not command:
        return None
    binary = command.strip().split()[0]
    binary_name = os.path.basename(binary)
    return _PREFIX_MAP.get(binary_name)


def detect_error(
    text_block: str, raw_window: str, command: str = ""
) -> tuple[PatternMatch | None, str | None]:
    """Detect an error in terminal output, returning (match, language).

    Tries the command-preferred detector first, then falls back to all detectors.
    Returns (None, None) if no error is found.
    """
    preferred = get_detector_for_command(command)

    if preferred:
        match = preferred.detect(text_block, raw_window)
        if match:
            return match, preferred.language

    for detector in _DETECTORS:
        if detector is preferred:
            continue
        match = detector.detect(text_block, raw_window)
        if match:
            return match, detector.language

    return None, None
