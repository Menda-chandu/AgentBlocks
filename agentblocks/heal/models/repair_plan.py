from dataclasses import dataclass
from typing import Optional


@dataclass
class FilePatch:
    """A single file modification."""

    filepath: str
    original_content: str
    patched_content: str
    diff_text: str
    description: str


@dataclass
class RepairPlan:
    """Complete repair plan produced by the Repair Agent."""

    patches: list[FilePatch]
    explanation: str
    verification_command: str
    rollback_possible: bool = True
    applied: bool = False
    verification_passed: Optional[bool] = None
    verification_output: Optional[str] = None
