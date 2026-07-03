"""Discover and instantiate UI-built custom agents from ~/.agentblocks/agents/*.json.

Each JSON file describes an agent declaratively:

    {
      "node_type": "compliance_auditor",
      "description": "Scan source for hardcoded credentials.",
      "category": "ai",
      "tools": ["read_file", "search_files", "git_inspect"],
      "system_prompt": "...",
      "output_schema": {
        "violations": {"type": "array", "required": true},
        "summary":    {"type": "string", "required": true}
      }
    }

This module reads each file, dynamically generates a Node subclass on top of
BaseAgentNode with the declared attributes, and registers it.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

from agentblocks.agents.presets.base import BaseAgentNode


CUSTOM_AGENTS_DIR = Path.home() / ".agentblocks" / "agents"


def _validate_agent_spec(spec: Dict[str, Any], filename: str) -> None:
    """Raise a clear error if a JSON spec is missing required fields."""
    required = {"node_type", "system_prompt", "output_schema"}
    missing = required - set(spec.keys())
    if missing:
        raise ValueError(
            f"{filename}: missing required field(s): {', '.join(sorted(missing))}"
        )
    if not isinstance(spec.get("tools", []), list):
        raise ValueError(f"{filename}: 'tools' must be a list of tool names")
    if not isinstance(spec["output_schema"], dict):
        raise ValueError(f"{filename}: 'output_schema' must be a dict")


def build_agent_class(spec: Dict[str, Any]) -> type:
    """Generate a Node subclass from a JSON spec.

    Returns a fresh class. Caller is expected to register it.
    """
    node_type = spec["node_type"]
    cls_name = "".join(p.capitalize() for p in node_type.replace("-", "_").split("_")) + "Agent"

    attrs = {
        "node_type":     node_type,
        "category":      spec.get("category", "ai"),
        "description":   spec.get("description", "Custom agent"),
        "TOOLS":         list(spec.get("tools", [])),
        "SYSTEM_PROMPT": spec["system_prompt"],
        "OUTPUT_SCHEMA": spec["output_schema"],
    }
    return type(cls_name, (BaseAgentNode,), attrs)


def discover_custom_agents(registry) -> int:
    """Walk ~/.agentblocks/agents/*.json, register every well-formed spec.

    Returns the count registered. Skips malformed files with a printed warning
    so a single bad file doesn't break startup.
    """
    if not CUSTOM_AGENTS_DIR.exists():
        return 0

    count = 0
    for path in sorted(CUSTOM_AGENTS_DIR.glob("*.json")):
        try:
            spec = json.loads(path.read_text())
            _validate_agent_spec(spec, path.name)
            cls = build_agent_class(spec)
            registry.register(cls.node_type, cls)
            count += 1
        except Exception as e:
            # Don't kill startup over one bad file; log and continue.
            print(f"  ⚠️  Skipping custom agent {path.name}: {e}")
    return count


def list_custom_agents() -> list[Dict[str, Any]]:
    """Return the parsed specs of every custom agent on disk.

    Used by the /api/agents endpoint to populate the UI builder's left rail.
    """
    if not CUSTOM_AGENTS_DIR.exists():
        return []
    out = []
    for path in sorted(CUSTOM_AGENTS_DIR.glob("*.json")):
        try:
            spec = json.loads(path.read_text())
            out.append(spec)
        except Exception:
            continue
    return out


def save_custom_agent(spec: Dict[str, Any]) -> Path:
    """Validate and persist a custom agent spec to disk.

    Returns the path written. Raises ValueError on invalid input.
    """
    _validate_agent_spec(spec, spec.get("node_type", "<unnamed>") + ".json")
    CUSTOM_AGENTS_DIR.mkdir(parents=True, exist_ok=True)
    name = spec["node_type"]
    # Defensive — prevent path traversal
    if not name.replace("_", "").replace("-", "").isalnum():
        raise ValueError(f"Invalid node_type {name!r}: only letters, digits, _ and - allowed")
    path = CUSTOM_AGENTS_DIR / f"{name}.json"
    path.write_text(json.dumps(spec, indent=2))
    return path


def delete_custom_agent(name: str) -> bool:
    """Delete a custom agent's JSON file. Returns True if deleted."""
    if not name.replace("_", "").replace("-", "").isalnum():
        return False
    path = CUSTOM_AGENTS_DIR / f"{name}.json"
    if path.exists():
        path.unlink()
        return True
    return False
