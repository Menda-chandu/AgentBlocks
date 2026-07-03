import difflib

from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax

from agentblocks.heal.models.repair_plan import RepairPlan

console = Console()


def show_repair_diff(plan: RepairPlan):
    """Display proposed changes as a syntax-highlighted diff."""
    for patch in plan.patches:
        old_lines = patch.original_content.splitlines(keepends=True)
        new_lines = patch.patched_content.splitlines(keepends=True)
        diff = difflib.unified_diff(old_lines, new_lines, fromfile=patch.filepath, tofile=patch.filepath)
        diff_text = "".join(diff)
        patch.diff_text = diff_text

        if diff_text:
            console.print(f"\n🔧 [bold]{patch.filepath}[/]: {patch.description}")
            console.print(Syntax(diff_text, "diff", theme="monokai", line_numbers=False))
        else:
            console.print(f"\n🔧 [bold]{patch.filepath}[/]: {patch.description}")
            console.print(Panel(patch.patched_content, title="New content", border_style="green"))

    total_files = len(plan.patches)
    console.print(f"\n   {total_files} file(s) to modify")
    console.print(f"   [dim]{plan.explanation}[/dim]\n")
