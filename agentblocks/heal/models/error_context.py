from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class ErrorContext:
    """Captured context when the Monitor detects an error."""

    command: str
    exit_code: int
    error_type: Optional[str] = None
    error_message: Optional[str] = None
    traceback: Optional[str] = None
    stderr_output: str = ""
    stdout_tail: str = ""
    working_directory: str = ""
    timestamp: datetime = field(default_factory=datetime.now)
    recent_commands: list[str] = field(default_factory=list)
    environment: dict = field(default_factory=dict)
    session_id: str = ""
    terminal_output_buffer: str = ""
    detected_language: Optional[str] = None  # e.g. "python", "javascript", "go"
