"""Shared utilities for parsing LLM responses."""

import json
import re

_FENCE_RE = re.compile(r"```(?:json)?\s*\n(.*?)```", re.DOTALL)


def parse_json_response(text: str, fallback: dict | None = None) -> dict:
    """Extract a JSON dict from an LLM response, handling markdown fences and extra text."""
    text = text.strip()

    # Try extracting from markdown fences first (handles nested fences)
    for m in _FENCE_RE.finditer(text):
        try:
            result = json.loads(m.group(1).strip())
            if isinstance(result, dict):
                return result
        except (json.JSONDecodeError, ValueError):
            continue

    # Try parsing the whole text as JSON
    try:
        result = json.loads(text)
        if isinstance(result, dict):
            return result
    except (json.JSONDecodeError, ValueError):
        pass

    # Find the outermost { ... } block
    depth = 0
    start = -1
    for i, ch in enumerate(text):
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start >= 0:
                try:
                    result = json.loads(text[start : i + 1])
                    if isinstance(result, dict):
                        return result
                except (json.JSONDecodeError, ValueError):
                    pass

    return fallback if fallback is not None else {}
