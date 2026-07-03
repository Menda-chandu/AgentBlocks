"""
agentblocks heal — self-healing subcommands.

Ported from Healix (Typer) to Click to unify under the agentblocks CLI.
All commands read from/write to ~/.agentblocks/config.yaml via AppSettings.
"""
import asyncio
import os
import subprocess
import sys

import click
import httpx
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt, IntPrompt

from agentblocks.config.settings import AppSettings

console = Console()

PROVIDERS = [
    ("ollama", "Ollama (local, free)"),
    ("groq", "Groq (cloud, free tier)"),
    ("openai", "OpenAI"),
    ("anthropic", "Anthropic"),
]

CLOUD_MODELS = {
    "groq": [
        "llama-3.1-8b-instant",
        "llama-3.1-70b-versatile",
        "mixtral-8x7b-32768",
        "gemma2-9b-it",
    ],
    "openai": ["gpt-4o-mini", "gpt-4o", "gpt-4-turbo"],
    "anthropic": ["claude-sonnet-4-5-20250929", "claude-haiku-4-5-20251001"],
}

KEY_FIELD = {
    "groq": "groq_api_key",
    "openai": "openai_api_key",
    "anthropic": "anthropic_api_key",
}


def _fetch_ollama_models(base_url: str) -> list:
    """Synchronously fetch installed Ollama models."""
    try:
        resp = httpx.get(f"{base_url}/api/tags", timeout=5.0)
        resp.raise_for_status()
        return [
            {"name": m["name"], "size": f"{m['size'] / 1e9:.1f} GB"}
            for m in resp.json().get("models", [])
        ]
    except Exception:
        return []


def _run_orchestrator(heal_settings, error_ctx, work_dir, yes, diagnose_only, retry):
    """Run the Orchestrator and exit with an appropriate code."""
    from agentblocks.heal.core.orchestrator import Orchestrator

    orch = Orchestrator(
        heal_settings, auto_accept=yes, diagnose_only=diagnose_only, retry=retry
    )
    try:
        fixed = asyncio.run(orch.handle_error(error_ctx, work_dir))
        if not fixed:
            sys.exit(1)
    except SystemExit:
        raise
    except Exception as e:
        console.print(f"\n[red]❌ Diagnosis failed: {e}[/]")
        console.print("[dim]This may be a transient LLM error. Try again.[/]")
        sys.exit(1)


@click.group("heal")
def heal():
    """Self-healing commands — diagnose, repair, and monitor errors."""


@heal.command("config")
def config_cmd():
    """Interactive configuration wizard for the heal subsystem."""
    settings = AppSettings.load()

    lines = "\n".join(
        f"  [bold cyan][{i+1}][/] {label}"
        for i, (_, label) in enumerate(PROVIDERS)
    )
    console.print(
        Panel(
            f"\n  Select your LLM provider:\n\n{lines}\n",
            title="AgentBlocks Heal — Setup",
            border_style="cyan",
        )
    )

    choice = IntPrompt.ask("Choice", default=1)
    if choice < 1 or choice > len(PROVIDERS):
        console.print("[red]Invalid choice.[/]")
        sys.exit(1)

    provider_id, provider_label = PROVIDERS[choice - 1]
    settings.heal.provider = provider_id

    if provider_id == "ollama":
        base_url = settings.heal.ollama_base_url
        console.print(f"\n  Detecting local Ollama models at {base_url}...")
        models = _fetch_ollama_models(base_url)

        if not models:
            console.print("[red]  Could not connect to Ollama. Is it running?[/]")
            console.print("  Start it with: [bold]ollama serve[/]")
            sys.exit(1)

        console.print("\n  Available models:")
        for i, m in enumerate(models):
            console.print(f"  [bold cyan][{i+1}][/] {m['name']} ({m['size']})")

        model_choice = IntPrompt.ask("\n  Select model", default=1)
        settings.heal.model = models[model_choice - 1]["name"]
    else:
        api_key = Prompt.ask(f"\n  Enter your {provider_label} API key", password=True)
        setattr(settings.heal, KEY_FIELD[provider_id], api_key)

        models = CLOUD_MODELS[provider_id]
        console.print("\n  Available models:")
        for i, m in enumerate(models):
            tag = " (recommended)" if i == 0 else ""
            console.print(f"  [bold cyan][{i+1}][/] {m}{tag}")

        model_choice = IntPrompt.ask("\n  Select model", default=1)
        settings.heal.model = models[model_choice - 1]

    settings.save()
    console.print(
        Panel(
            f"  Provider: [bold]{settings.heal.provider}[/]\n"
            f"  Model: [bold]{settings.heal.model}[/]\n"
            f"  Auto-detect errors: [bold]enabled[/]\n"
            f"  Sensitivity: [bold]{settings.heal.monitor.sensitivity}[/]",
            title="✅ Configuration saved",
            border_style="green",
        )
    )


@heal.command("start")
@click.option("--sensitivity", default=None,
              type=click.Choice(["high", "medium", "low"]),
              help="Error detection sensitivity")
def start_cmd(sensitivity):
    """Start a monitored terminal session."""
    if sys.platform == "win32":
        console.print("[red]PTY monitoring is not yet supported on Windows.[/]")
        console.print("Use [bold]agentblocks heal diagnose -c 'your command'[/] instead.")
        sys.exit(1)

    settings = AppSettings.load()
    if sensitivity:
        settings.heal.monitor.sensitivity = sensitivity

    console.print(
        f"🔍 Monitor active ([bold]{settings.heal.provider}/{settings.heal.model}[/]). "
        f"Watching for errors...\n"
        f"   Type normally. I'll alert you when something breaks.\n"
        f"   Type [bold]exit[/] to end the monitored session.\n"
    )

    from agentblocks.heal.core.session import Session

    session = Session(settings.heal)
    try:
        session.start()
    except Exception as e:
        console.print(f"\n[red]Session error: {e}[/]")
    finally:
        console.print("\n👋 Monitoring session ended.")


@heal.command("stop")
def stop_cmd():
    """Stop the current monitoring session."""
    from agentblocks.config.settings import PID_PATH
    import signal

    if not PID_PATH.exists():
        console.print("[yellow]No active monitoring session.[/]")
        return

    try:
        session_pid = int(PID_PATH.read_text().strip())
        my_pid = os.getpid()
        if session_pid == my_pid:
            PID_PATH.unlink(missing_ok=True)
            console.print("👋 Monitoring session stopped.")
        else:
            os.kill(session_pid, signal.SIGTERM)
            PID_PATH.unlink(missing_ok=True)
            console.print("👋 Monitoring session stopped.")
    except (ValueError, ProcessLookupError):
        PID_PATH.unlink(missing_ok=True)
        console.print("[yellow]Session was not running (stale PID).[/]")


@heal.command("status")
def status_cmd():
    """Show current session and configuration status."""
    from agentblocks.config.settings import PID_PATH

    settings = AppSettings.load()

    monitoring = False
    if PID_PATH.exists():
        try:
            pid = int(PID_PATH.read_text().strip())
            os.kill(pid, 0)
            monitoring = True
        except (ValueError, ProcessLookupError, PermissionError):
            PID_PATH.unlink(missing_ok=True)

    mon_status = "[bold green]active[/]" if monitoring else "[yellow]inactive[/]"
    console.print(
        Panel(
            f"  Provider: [bold]{settings.heal.provider}[/]\n"
            f"  Model: [bold]{settings.heal.model}[/]\n"
            f"  Timeout: [bold]{settings.heal.timeout}s[/]\n"
            f"  Monitoring: {mon_status}",
            title="AgentBlocks Heal Status",
            border_style="cyan",
        )
    )


@heal.command("diagnose")
@click.argument("command", required=False)
@click.option("--command", "-c", "cmd_option", default=None,
              help="Command to run (alternative to positional argument)")
@click.option("--dir", "-d", "directory", default=None, help="Working directory")
@click.option("--yes", "-y", is_flag=True, default=False,
              help="Auto-accept all prompts (non-interactive)")
@click.option("--diagnose-only", is_flag=True, default=False,
              help="Only diagnose, skip repair")
@click.option("--stdin", "from_stdin", is_flag=True, default=False,
              help="Read error output from stdin instead of running a command")
@click.option("--retry", "-r", is_flag=True, default=False,
              help="Closed-loop: retry diagnosis+repair if verification fails")
def diagnose_cmd(command, cmd_option, directory, yes, diagnose_only, from_stdin, retry):
    """Diagnose the last error, or run a command and diagnose if it fails."""
    settings = AppSettings.load()
    work_dir = directory or os.getcwd()
    cmd = command or cmd_option

    if from_stdin:
        from agentblocks.heal.models.error_context import ErrorContext
        from agentblocks.heal.agents.monitor import MonitorAgent

        piped = sys.stdin.read()
        if not piped.strip():
            console.print("[yellow]No input received on stdin.[/]")
            sys.exit(1)

        monitor = MonitorAgent(settings.heal.monitor.sensitivity)
        monitor.feed(piped + "\n")
        error_ctx = monitor.consume_error()
        if not error_ctx:
            error_ctx = ErrorContext(
                command="(piped)", exit_code=1,
                stderr_output=piped[-2000:], stdout_tail=piped[-2000:],
                working_directory=work_dir, terminal_output_buffer=piped[-3000:],
            )
        else:
            error_ctx.working_directory = work_dir

        console.print(f"⚠️  Error detected: {error_ctx.error_type or 'unknown'}")
        _run_orchestrator(settings.heal, error_ctx, work_dir, yes, diagnose_only, retry)
        return

    if cmd:
        console.print(f"   Running: [bold]{cmd}[/]\n")
        proc = subprocess.run(
            cmd, shell=True, capture_output=True, text=True, cwd=work_dir,
        )
        console.print(proc.stdout, end="")
        if proc.stderr:
            console.print(proc.stderr, end="")

        if proc.returncode == 0:
            console.print("\n✅ Command succeeded — nothing to diagnose.")
            return

        from agentblocks.heal.agents.monitor import MonitorAgent

        monitor = MonitorAgent(settings.heal.monitor.sensitivity)
        combined = proc.stdout + proc.stderr
        monitor.track_command(cmd)
        monitor.feed(combined + "\n")

        error_ctx = monitor.consume_error()
        if not error_ctx:
            from agentblocks.heal.models.error_context import ErrorContext

            error_ctx = ErrorContext(
                command=cmd,
                exit_code=proc.returncode,
                stderr_output=proc.stderr or proc.stdout,
                stdout_tail=proc.stdout[-2000:],
                working_directory=work_dir,
                terminal_output_buffer=combined[-3000:],
            )
        else:
            error_ctx.working_directory = work_dir

        console.print(f"\n⚠️  Error detected: {error_ctx.error_type or 'non-zero exit'}")
        _run_orchestrator(settings.heal, error_ctx, work_dir, yes, diagnose_only, retry)
    else:
        # No command given — check for a saved error from 'agentblocks heal start'
        import json as _json
        from agentblocks.config.settings import AB_DIR

        last_error_path = AB_DIR / "last_error.json"
        if last_error_path.exists():
            from agentblocks.heal.models.error_context import ErrorContext

            data = _json.loads(last_error_path.read_text())
            error_ctx = ErrorContext(
                command=data.get("command", ""),
                exit_code=data.get("exit_code", 1),
                error_type=data.get("error_type"),
                error_message=data.get("error_message"),
                traceback=data.get("traceback"),
                stderr_output=data.get("stderr_output", ""),
                stdout_tail=data.get("stdout_tail", ""),
                working_directory=data.get("working_directory", work_dir),
                terminal_output_buffer=data.get("terminal_output_buffer", ""),
            )
            last_error_path.unlink(missing_ok=True)
            _run_orchestrator(
                settings.heal, error_ctx,
                error_ctx.working_directory or work_dir, yes, diagnose_only, retry
            )
        else:
            console.print("[yellow]No recent error to diagnose.[/]")
            console.print("Usage:")
            console.print(
                "  [bold]agentblocks heal diagnose -c 'python pipeline.py'[/]  — run and diagnose"
            )
            console.print(
                "  [bold]agentblocks heal diagnose[/]                          — diagnose last error"
            )
            console.print(
                "  [bold]some_cmd 2>&1 | agentblocks heal diagnose --stdin[/]  — diagnose piped output"
            )


@heal.command("rollback")
@click.option("--dir", "-d", "directory", default=None,
              help="Working directory to search for backups")
@click.option("--yes", "-y", is_flag=True, default=False, help="Auto-confirm restore")
def rollback_cmd(directory, yes):
    """Undo the last repair by restoring .healix.bak backup files."""
    from pathlib import Path

    work_dir = Path(directory or os.getcwd())
    backups = sorted(
        work_dir.rglob("*.healix.bak"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )

    if not backups:
        console.print("[yellow]No backup files found.[/]")
        return

    console.print(f"   Found {len(backups)} backup(s):\n")
    for bak in backups:
        orig_path = str(bak)[: -len(".healix.bak")]
        rel_orig = os.path.relpath(orig_path, work_dir)
        console.print(f"   📄 {rel_orig}")

    if not yes:
        console.print()
        try:
            confirm = input("   Restore all? [Y/n]: ").strip().lower()
        except EOFError:
            confirm = "y"
        if confirm not in ("", "y", "yes"):
            console.print("   Skipped.")
            return

    restored = 0
    for bak in backups:
        orig_path = str(bak)[: -len(".healix.bak")]
        try:
            os.replace(str(bak), orig_path)
            restored += 1
        except OSError as e:
            console.print(f"   [red]Failed to restore {bak}: {e}[/]")

    console.print(f"\n✅ Restored {restored} file(s).")


@heal.command("explain")
@click.argument("target", required=False)
@click.option("--command", "-c", "cmd_option", default=None,
              help="Command to explain (alternative to positional argument)")
@click.option("--dir", "-d", "directory", default=None, help="Working directory")
def explain_cmd(target, cmd_option, directory):
    """Explain what a command or file does using the LLM."""
    settings = AppSettings.load()
    work_dir = directory or os.getcwd()
    subject = target or cmd_option

    if not subject:
        console.print("[yellow]Provide a command or file to explain.[/]")
        console.print("Usage:")
        console.print("  [bold]agentblocks heal explain 'python pipeline.py'[/]")
        console.print("  [bold]agentblocks heal explain -c 'awk ...'[/]")
        console.print("  [bold]agentblocks heal explain pipeline.py[/]")
        return

    from agentblocks.agents.core.agentic_loop import AgenticLoop
    from agentblocks.agents.providers.factory import create_provider
    from agentblocks.agents.tools.file_reader import FileReaderTool
    from agentblocks.agents.tools.directory_explorer import DirectoryExplorerTool
    from agentblocks.agents.tools.grep_search import GrepSearchTool
    from agentblocks.agents.tools.command_runner import CommandRunnerTool
    from agentblocks.heal.ui.live_feed import show_tool_call

    provider = create_provider(settings.heal)
    tools = [
        FileReaderTool(work_dir),
        DirectoryExplorerTool(work_dir),
        GrepSearchTool(work_dir),
        CommandRunnerTool(work_dir),
    ]

    system_prompt = (
        "You are a senior software engineer. The user wants to understand what "
        "a command or file does. Use the available tools to read files and inspect "
        "the project, then provide a clear, concise explanation. "
        "Focus on WHAT it does and WHY, not line-by-line commentary. "
        "If it's a file path, read it. If it's a command, explain what it would do."
    )

    target_path = os.path.join(work_dir, subject)
    if os.path.isfile(target_path):
        message = f"Explain what this file does: {subject}\nWorking directory: {work_dir}"
    else:
        message = f"Explain what this command does: {subject}\nWorking directory: {work_dir}"

    console.print("\n🔍 [bold]Analyzing...[/]\n")

    loop = AgenticLoop(
        provider=provider,
        tools=tools,
        system_prompt=system_prompt,
        on_tool_call=show_tool_call,
        max_iterations=10,
    )
    result = asyncio.run(loop.run(message))
    console.print()
    console.print(Panel(result["response"], title="Explanation", border_style="cyan"))


@heal.command("log")
@click.option("--session", "-s", "session_id", default=None,
              help="View a specific session by ID")
@click.option("--clear", is_flag=True, default=False, help="Clear all session logs")
def log_cmd(session_id, clear):
    """Show heal session logs with errors, diagnoses, and repairs."""
    from agentblocks.heal.core.logger import SessionLogger, SESSIONS_DIR, HISTORY_PATH

    if clear:
        import shutil
        count = 0
        if SESSIONS_DIR.exists():
            count = len(list(SESSIONS_DIR.glob("*.json")))
            shutil.rmtree(SESSIONS_DIR)
        if HISTORY_PATH.exists():
            HISTORY_PATH.unlink()
        console.print(f"🗑️  Cleared {count} session(s) and repair history.")
        return

    from rich.table import Table

    if session_id:
        data = SessionLogger.load_session(session_id)
        if not data:
            console.print(f"[red]Session not found: {session_id}[/]")
            sys.exit(1)
        _show_session_detail(data)
    else:
        sessions = SessionLogger.list_sessions()
        if not sessions:
            console.print("[dim]No sessions recorded yet.[/]")
            return

        table = Table(title="Heal Session History", border_style="cyan")
        table.add_column("Session ID", style="bold")
        table.add_column("Started")
        table.add_column("Errors", justify="right")
        table.add_column("Repairs", justify="right")

        for s in sessions[:20]:
            table.add_row(
                s["session_id"],
                s["start_time"][:19].replace("T", " "),
                str(s["errors"]),
                str(s["repairs"]),
            )
        console.print(table)
        console.print("\n[dim]Use --session ID to view details[/]")


@heal.command("history")
def history_cmd():
    """Show repair history across all heal sessions."""
    from rich.table import Table
    from agentblocks.heal.core.logger import SessionLogger

    repairs = SessionLogger.load_history()
    if not repairs:
        console.print("[dim]No repairs recorded yet.[/]")
        return

    table = Table(title="Repair History", border_style="green")
    table.add_column("Time")
    table.add_column("Files")
    table.add_column("Verified", justify="center")
    table.add_column("Explanation", max_width=50)

    for r in reversed(repairs[-20:]):
        verified = "✅" if r.get("verified") else ("❌" if r.get("verified") is False else "—")
        files = ", ".join(os.path.basename(f) for f in r.get("files_patched", []))
        explanation = r.get("explanation", "")
        table.add_row(
            r.get("timestamp", "")[:19].replace("T", " "),
            files or "—",
            verified,
            (explanation[:50] + "...") if len(explanation) > 50 else explanation,
        )
    console.print(table)


def _show_session_detail(data: dict):
    """Display detailed session log."""
    console.print(
        Panel(
            f"  Session: [bold]{data['session_id']}[/]\n"
            f"  Started: {data['start_time'][:19].replace('T', ' ')}",
            title="Session Detail",
            border_style="cyan",
        )
    )

    for event in data.get("events", []):
        ts = event.get("timestamp", "")[:19].replace("T", " ")
        etype = event["type"]

        if etype == "error":
            console.print(
                f"\n  [red]⚠️  {ts}[/] — Error: [bold]{event.get('error_type', '?')}[/]: "
                f"{event.get('error_message', '')}"
            )
            console.print(f"      Command: {event.get('command', '?')}")

        elif etype == "diagnosis":
            console.print(
                f"\n  [cyan]🔍 {ts}[/] — Diagnosis: [bold]{event.get('fault_category', '?')}[/] "
                f"({event.get('confidence', 0):.0%})"
            )
            console.print(f"      {event.get('root_cause', '')[:120]}")
            console.print(f"      Files: {', '.join(event.get('affected_files', []))}")
            console.print(f"      Steps: {event.get('investigation_steps', '?')}")

        elif etype == "repair":
            verified = "✅" if event.get("verified") else ("❌" if event.get("verified") is False else "—")
            console.print(f"\n  [green]🔧 {ts}[/] — Repair {verified}")
            console.print(f"      Files: {', '.join(event.get('files_patched', []))}")
            console.print(f"      {event.get('explanation', '')[:120]}")

        elif etype == "skipped":
            console.print(f"\n  [yellow]⏭️  {ts}[/] — Skipped: {event.get('stage', '?')}")

    console.print()
