from rich.console import Console

console = Console()


def show_tool_call(tool_name: str, tool_input: dict):
    """Display a tool call in real-time as the agent investigates."""
    icons = {
        "read_file": "📄",
        "list_directory": "📂",
        "search_files": "🔍",
        "run_command": "⚡",
        "git_inspect": "📜",
        "check_dependencies": "📦",
        "patch_file": "🔧",
    }
    icon = icons.get(tool_name, "🔧")

    if tool_name == "read_file":
        path = tool_input.get("path", "?")
        rng = ""
        if "start_line" in tool_input:
            rng = f" (lines {tool_input['start_line']}-{tool_input.get('end_line', '?')})"
        console.print(f"   {icon} Reading {path}{rng}...")

    elif tool_name == "search_files":
        console.print(f"   {icon} Searching for '{tool_input.get('pattern', '?')}'...")

    elif tool_name == "list_directory":
        console.print(f"   {icon} Listing {tool_input.get('path', '.')}...")

    elif tool_name == "run_command":
        console.print(f"   {icon} Running: {tool_input.get('command', '?')}")

    elif tool_name == "git_inspect":
        action = tool_input.get("action", "?")
        file = tool_input.get("file", "")
        console.print(f"   {icon} Git {action} {file}...")

    elif tool_name == "check_dependencies":
        console.print(f"   {icon} Checking dependencies ({tool_input.get('action', '?')})...")

    elif tool_name == "patch_file":
        console.print(f"   {icon} Patching {tool_input.get('path', '?')}...")

    else:
        console.print(f"   {icon} {tool_name}: {tool_input}")
