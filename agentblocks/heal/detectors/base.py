from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class PatternMatch:
    error_type: str
    error_message: str
    traceback: str | None = None


class LanguageDetector(ABC):
    language: str
    command_prefixes: list[str]

    @abstractmethod
    def detect(self, text_block: str, raw_window: str) -> PatternMatch | None:
        """Try to detect an error in the given text. Returns None if no error found."""
        ...
