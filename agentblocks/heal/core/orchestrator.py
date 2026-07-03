import os
import subprocess

from rich.console import Console

from agentblocks.heal.agents.diagnostician import DiagnosticianAgent
from agentblocks.heal.agents.repair import RepairAgent
from agentblocks.config.settings import HealSettings
from agentblocks.heal.core.logger import SessionLogger
from agentblocks.heal.models.error_context import ErrorContext
from agentblocks.agents.providers.factory import create_provider
from agentblocks.agents.tools.file_patcher import FilePatcherTool
from agentblocks.heal.ui.diff_display import show_repair_diff
from agentblocks.heal.ui.live_feed import show_tool_call
from agentblocks.heal.ui.panels import show_diagnosis_report

console = Console()


class Orchestrator:
    """Coordinates Monitor → Diagnostician → Repair flow with optional closed-loop retry."""

    def __init__(self, settings: HealSettings, logger: SessionLogger | None = None,
                 auto_accept: bool = False, diagnose_only: bool = False,
                 retry: bool = False):
        self.settings = settings
        self.provider = create_provider(settings)
        self.logger = logger or SessionLogger()
        self.auto_accept = auto_accept
        self.diagnose_only = diagnose_only
        self.retry = retry
        self.max_retries = settings.repair.max_retry_attempts if retry else 0

    def _read_input(self, default: str = "") -> str:
        import sys
        if self.auto_accept or not sys.stdin.isatty():
            return default
        try:
            line = input().strip()
            return line if line else default
        except EOFError:
            return default

    async def handle_error(self, error_ctx: ErrorContext, working_dir: str) -> bool:
        """Full flow: diagnose → repair → verify, with optional closed-loop retry.

        Returns True if the error was fixed and verified.
        """
        self.logger.log_error(
            error_ctx.error_type or "Unknown",
            error_ctx.error_message or "",
            error_ctx.command,
            working_dir,
        )

        # First attempt
        report, fixed = await self._diagnose_and_repair(error_ctx, working_dir)

        if fixed or self.diagnose_only or not self.retry:
            return fixed

        # ── Closed-loop retry ──
        prev_report = report
        prev_patches = []  # track for rollback context

        for attempt in range(1, self.max_retries + 1):
            console.print(f"\n🔄 [bold]Retry {attempt}/{self.max_retries}[/] — "
                          f"rolling back and re-investigating...\n")

            # Rollback the failed patch
            self._rollback(working_dir)

            # Re-run the command to capture the new error state
            new_error_output = self._capture_error(error_ctx.command, working_dir)

            # Build enriched retry context
            retry_ctx = ErrorContext(
                command=error_ctx.command,
                exit_code=error_ctx.exit_code,
                error_type=error_ctx.error_type,
                error_message=error_ctx.error_message,
                traceback=error_ctx.traceback,
                stderr_output=new_error_output or error_ctx.stderr_output,
                stdout_tail=error_ctx.stdout_tail,
                working_directory=working_dir,
                detected_language=error_ctx.detected_language,
                terminal_output_buffer=(
                    f"RETRY ATTEMPT {attempt}/{self.max_retries}\n\n"
                    f"Previous diagnosis: {prev_report.fault_category} — {prev_report.root_cause}\n"
                    f"Previous repair strategy: {prev_report.repair_strategy}\n"
                    f"That fix did NOT work. The command still fails.\n\n"
                    f"New error output after rollback:\n{new_error_output or error_ctx.stderr_output}\n\n"
                    f"Re-investigate from scratch with this additional context."
                ),
            )

            prev_report, fixed = await self._diagnose_and_repair(retry_ctx, working_dir)
            if fixed:
                console.print(f"\n🎉 [bold green]Fixed on retry {attempt}![/]")
                return True

        console.print(f"\n[yellow]⚠️  Could not fix after {self.max_retries} retries.[/]")
        return False

    async def _diagnose_and_repair(self, error_ctx: ErrorContext, working_dir: str):
        """Single diagnose → repair → verify pass. Returns (report, fixed)."""

        # --- DIAGNOSIS ---
        console.print("\n🔍 [bold]Investigating...[/]\n")
        diag = DiagnosticianAgent(
            provider=self.provider,
            working_dir=working_dir,
            on_tool_call=show_tool_call,
            max_steps=self.settings.diagnostician.max_investigation_steps,
            language=error_ctx.detected_language,
        )
        report = await diag.diagnose(error_ctx)
        console.print()
        show_diagnosis_report(report)

        # Log with token usage from provider
        self.logger.log_diagnosis(
            report.fault_category,
            report.confidence,
            report.root_cause,
            report.affected_files,
            report.investigation_steps,
            input_tokens=self.provider.total_usage.input_tokens,
            output_tokens=self.provider.total_usage.output_tokens,
        )

        if self.diagnose_only:
            return report, False

        # --- REPORT ACCEPTANCE LOOP ---
        user_hint = ""
        if not self.auto_accept:
            import dataclasses
            while True:
                console.print("\n   Accept this approach? [Y/n]: ", end="")
                accept = self._read_input("y").strip().lower()
                if accept in ("", "y", "yes"):
                    break

                # User rejected — ask what they'd prefer
                console.print(
                    "   [dim]Describe your preferred approach "
                    "(or press Enter to let the current report stand):[/dim]"
                )
                console.print("   💡 Your approach: ", end="")
                user_hint = self._read_input("").strip()
                if not user_hint:
                    # Nothing typed — treat as acceptance
                    break

                # Keep the original diagnosis intact — just override repair_strategy
                report = dataclasses.replace(report, repair_strategy=user_hint)
                console.print()
                show_diagnosis_report(report)

        # --- ASK TO REPAIR ---
        console.print("\n   Proceed to repair? [Y/n]: ", end="")
        choice = self._read_input("y")
        if choice.lower() not in ("", "y", "yes"):
            self.logger.log_skipped("repair")
            console.print("   Skipped repair.")
            return report, False

        # --- REPAIR ---
        console.print("\n🔧 [bold]Generating fix...[/]\n")
        repair = RepairAgent(
            provider=self.provider,
            working_dir=working_dir,
            on_tool_call=show_tool_call,
        )
        plan = await repair.generate_repair(report, user_hint=user_hint)

        if not plan.patches:
            console.print("   [yellow]Could not generate a fix.[/]")
            console.print(f"   Suggestion: {plan.explanation}")
            return report, False

        show_repair_diff(plan)

        # --- PERMISSION GATE ---
        console.print("   [A]pply  [S]kip  [E]dit manually: ", end="")
        action = self._read_input("a").lower()

        if action == "s":
            self.logger.log_skipped("apply")
            console.print("   Skipped.")
            return report, False
        if action == "e":
            self.logger.log_skipped("apply (manual edit)")
            for p in plan.patches:
                console.print(f"   Edit [bold]{p.filepath}[/] manually and re-run.")
            return report, False

        # --- APPLY ---
        patcher = FilePatcherTool(working_dir)
        for patch in plan.patches:
            result = await patcher.execute({
                "path": patch.filepath,
                "old_content": patch.original_content,
                "new_content": patch.patched_content,
            })
            console.print(f"   {result}")

        plan.applied = True

        # --- VERIFY ---
        # We always re-run the *original* failing command (error_ctx.command).
        # The LLM-generated `plan.verification_command` is unreliable for shell
        # quoting — paths with spaces/apostrophes have caused the verification
        # subprocess to fail even when the patch was correct. The user already
        # invoked the original command successfully, so the shell can parse it.
        verify_cmd = report.error_context.command if report.error_context else None
        if self.settings.repair.auto_verify and verify_cmd:
            console.print(f"\n   Re-running: [bold]{verify_cmd}[/]\n")
            try:
                proc = subprocess.run(
                    verify_cmd,
                    shell=True, capture_output=True, text=True,
                    timeout=30, cwd=working_dir,
                )
                plan.verification_output = proc.stdout + proc.stderr
                plan.verification_passed = proc.returncode == 0

                if plan.verification_passed:
                    console.print(plan.verification_output.strip())
                    console.print("\n🎉 [bold green]Fix applied and verified successfully.[/]")
                else:
                    console.print(plan.verification_output.strip())
                    console.print("\n[yellow]⚠️  Fix applied but verification failed.[/]")
            except subprocess.TimeoutExpired:
                console.print("   [yellow]Verification timed out.[/]")
        else:
            console.print("\n✅ [bold green]Fix applied.[/]")

        self.logger.log_repair(
            [p.filepath for p in plan.patches],
            plan.verification_passed,
            plan.explanation,
        )

        return report, plan.verification_passed is True

    @staticmethod
    def _rollback(working_dir: str):
        """Restore all .healix.bak files in the working directory."""
        from pathlib import Path
        for bak in Path(working_dir).rglob("*.healix.bak"):
            orig = str(bak)[: -len(".healix.bak")]
            try:
                os.replace(str(bak), orig)
            except OSError:
                pass

    @staticmethod
    def _capture_error(command: str, working_dir: str) -> str:
        """Re-run the failing command and capture its output."""
        if not command:
            return ""
        try:
            proc = subprocess.run(
                command, shell=True, capture_output=True, text=True,
                timeout=30, cwd=working_dir,
            )
            return (proc.stdout + proc.stderr)[-2000:]
        except (subprocess.TimeoutExpired, OSError):
            return ""
