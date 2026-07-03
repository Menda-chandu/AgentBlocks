"""Template substitution for `{{node.field.path}}` placeholders.

Single source of truth — used by the executor's `_resolve_inputs` and any node
implementations that want consistent semantics (HTTP node URLs/bodies, LLM
prompts, etc.).

Semantics
---------
- Placeholders are `{{<dotted.path>}}` with optional surrounding whitespace
  inside the braces (e.g. `{{ inputs.username }}` is also accepted).
- The first segment is the node id; remaining segments walk into the node's
  result dict (and any nested dicts).
- Missing nodes / missing path segments → leave the placeholder unchanged
  (soft-fail). This matches the previous behavior and avoids surprising the
  user mid-pipeline.
- Resolved values are cast via `str(...)`.
- Substitution is single-pass: a value that itself contains `{{...}}` will not
  be re-substituted, preventing loops.
"""
from __future__ import annotations

import re
from typing import Any, Dict


_PLACEHOLDER_RE = re.compile(r"\{\{\s*([\w][\w\d_.]*)\s*\}\}")


def _walk(results: Dict[str, Any], dotted_path: str):
    """Resolve a `node.field.path` against the results dict.

    Returns (found, value). `found` is False when any segment can't be looked up.
    """
    parts = dotted_path.split(".")
    node_id = parts[0]
    if node_id not in results:
        return False, None
    value = results[node_id]
    for segment in parts[1:]:
        if isinstance(value, dict) and segment in value:
            value = value[segment]
        else:
            return False, None
    return True, value


def substitute(text: str, results: Dict[str, Any]) -> str:
    """Substitute every `{{node.path...}}` in `text` against `results`.

    Single-pass; non-string returns of the matched path are stringified.
    """
    if not isinstance(text, str) or "{{" not in text:
        return text

    def _replace(match: re.Match) -> str:
        path = match.group(1)
        found, value = _walk(results, path)
        return str(value) if found else match.group(0)

    return _PLACEHOLDER_RE.sub(_replace, text)
