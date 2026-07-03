"""Reusable prompt helpers for interactive CLI."""

from rich.console import Console
from rich.prompt import Prompt, Confirm

console = Console()


def ask_yes_no(message: str, default: bool = True) -> bool:
    return Confirm.ask(message, default=default, console=console)


def ask_choice(message: str, choices: list[str], default: str = None) -> str:
    return Prompt.ask(message, choices=choices, default=default, console=console)
