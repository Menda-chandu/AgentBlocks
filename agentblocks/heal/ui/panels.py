from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from agentblocks.heal.models.diagnosis_report import DiagnosisReport

console = Console()


def show_diagnosis_report(report: DiagnosisReport):
    """Display a formatted diagnosis report."""
    table = Table(show_header=False, box=None, padding=(0, 2))
    table.add_column(style="bold cyan", width=14)
    table.add_column()

    table.add_row("Error:", report.error_summary)
    if report.affected_files:
        table.add_row("Location:", ", ".join(report.affected_files))
    table.add_row("Category:", report.fault_category)
    table.add_row("Confidence:", f"{report.confidence:.0%}")
    table.add_row("", "")
    table.add_row("Root Cause:", report.root_cause)

    if report.evidence:
        table.add_row("", "")
        table.add_row("Evidence:", "")
        for e in report.evidence:
            table.add_row("", f"• [{e.get('tool', '?')}] {e.get('finding', '')}")

    table.add_row("", "")
    table.add_row("Fix Strategy:", report.repair_strategy)

    console.print(Panel(table, title="DIAGNOSIS REPORT", border_style="cyan"))
