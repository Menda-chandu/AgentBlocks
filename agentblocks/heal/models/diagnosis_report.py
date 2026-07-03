from dataclasses import dataclass, field
from typing import Optional

from agentblocks.heal.models.error_context import ErrorContext


@dataclass
class DiagnosisReport:
    """Structured diagnosis produced by the Diagnostician agent."""

    fault_category: str
    confidence: float
    error_summary: str
    root_cause: str
    repair_strategy: str
    affected_files: list[str] = field(default_factory=list)
    affected_lines: dict = field(default_factory=dict)
    evidence: list[dict] = field(default_factory=list)
    investigation_steps: int = 0
    error_context: Optional[ErrorContext] = None
