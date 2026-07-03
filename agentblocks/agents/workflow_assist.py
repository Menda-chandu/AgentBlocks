"""Workflow Assist — LLM-powered workflow editor.

Given a current workflow YAML and a user prompt (or an error context), produce
a *complete proposed YAML* plus a human-readable explanation. The LLM gets
the full node catalog so it can generate valid workflows; it does NOT get
write access to the user's machine — the proposal returns as text and the
visual editor decides whether to apply it.

This is distinct from the heal pipeline:
  - heal       fixes runtime errors in *your project's source code*
  - assist     fixes / edits *workflow YAML* itself
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from agentblocks.agents.providers.factory import create_provider
from agentblocks.agents.core.json_parser import parse_json_response


SYSTEM_PROMPT = """You are an expert AgentBlocks workflow author.

You help the user edit, fix, or generate workflow YAML files. The user gives you:
  <CURRENT>   — the current workflow YAML (may be empty if they're starting fresh)
  <REQUEST>   — what they want changed, fixed, or built
  <CATALOG>   — the full list of available node types with their schemas
  <ERROR>     — (optional) the error output from a failed run, if they're asking you to fix it

Your job: produce a NEW complete YAML that satisfies the request, plus a short
explanation describing what you changed and why.

Hard rules about workflow YAML:
- Top-level shape is `workflow:` with subkeys `name`, `description`, `inputs`, `nodes`, `edges`
- Every node has `id` (unique), `type` (must exist in <CATALOG>), and `config` (a dict)
- Use `inputs:` on a node to wire data: `- from: source_node.output_name`
- Use `edges:` for execution ordering: `- from: source_id` / `to: target_id`
- For conditional / switch routing, edges carry `branch:` labels
- Templates use {{node.field.path}} syntax — values flow through self.results
- For multi-line strings (prompts, templates), use YAML block scalar `|`

Output format (RETURN ONLY THIS JSON — no markdown fences, no preamble, no commentary):

{
  "yaml": "<the complete new workflow YAML — UTF-8, no trailing whitespace, ready to paste>",
  "explanation": "<2–4 sentence summary of what you changed and why>",
  "changed_nodes": ["<node_id 1>", "<node_id 2>", "..."]
}

Hard rules about your output:
- "yaml" must be a complete, valid workflow definition. Don't return diffs or
  partial files — the visual editor diffs them itself.
- Don't introduce node types that aren't in <CATALOG>.
- Preserve any existing node ids and configs that don't need to change.
- "changed_nodes" lists every node id you added, removed, or modified.
- If the user's request is ambiguous, pick the most reasonable interpretation
  and explain your assumption in the explanation.
- If the request is impossible (e.g. they ask for a node type that doesn't
  exist), return the original yaml unchanged and explain in `explanation`
  why it can't be done.
- "explanation" must NEVER contain markdown fences or YAML — just plain prose.
"""


def _format_catalog(catalog: List[Dict[str, Any]]) -> str:
    """Render the node catalog as a compact text block for the LLM.

    We strip examples and common_next here — they bloat the prompt without
    helping the model author workflows. Schema (config + outputs) is enough.
    """
    lines = []
    for entry in sorted(catalog, key=lambda e: e.get("type", "")):
        t = entry.get("type", "?")
        cat = entry.get("category", "data")
        desc = entry.get("description", "").strip().replace("\n", " ")
        schema = entry.get("schema", {}) or {}
        cfg = schema.get("config", {}) or {}
        outs = schema.get("outputs", []) or []

        cfg_summary = []
        for k, m in cfg.items():
            if not isinstance(m, dict):
                continue
            ttype = m.get("type", "any")
            if m.get("enum"):
                ttype = f"enum:{m['enum']}"
            opt = " (optional)" if m.get("optional") else ""
            cfg_summary.append(f"{k}={ttype}{opt}")
        out_summary = ", ".join(o.get("name", "?") for o in outs)

        lines.append(
            f"- {t} [{cat}] — {desc}\n"
            f"    config: {', '.join(cfg_summary) if cfg_summary else '(none)'}\n"
            f"    outputs: {out_summary if out_summary else '(none)'}"
        )
    return "\n".join(lines)


def _build_user_message(
    current_yaml: str,
    request: str,
    catalog: List[Dict[str, Any]],
    error: Optional[str] = None,
) -> str:
    parts = []
    parts.append(f"<REQUEST>\n{request.strip()}\n</REQUEST>")
    parts.append(f"<CURRENT>\n{(current_yaml or '').strip() or '(empty — start fresh)'}\n</CURRENT>")
    if error:
        parts.append(f"<ERROR>\n{error.strip()}\n</ERROR>")
    parts.append(f"<CATALOG>\n{_format_catalog(catalog)}\n</CATALOG>")
    return "\n\n".join(parts)


def _strip_yaml_codefence(text: str) -> str:
    """If the LLM wrapped the YAML in ```yaml ... ``` despite our instructions,
    unwrap it. Belt-and-suspenders against models that won't follow rules."""
    text = text.strip()
    fence = re.match(r"^```(?:yaml|yml)?\s*\n(.*?)\n```\s*$", text, re.DOTALL)
    if fence:
        return fence.group(1).strip()
    return text


async def assist(
    *,
    current_yaml: str,
    request: str,
    catalog: List[Dict[str, Any]],
    settings,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    error: Optional[str] = None,
) -> Dict[str, Any]:
    """Run a one-shot LLM call to produce a proposed workflow.

    Parameters mirror the patterns in nodes/builtin/llm.py — provider and
    model fall back to AppSettings.heal defaults; api_key overrides the
    settings's stored key for the chosen provider.

    Returns:
        {
          "yaml":           str — proposed workflow YAML
          "explanation":    str — what changed and why
          "changed_nodes":  list[str]
          "model":          str — which model was used
          "usage":          {input_tokens, output_tokens}
        }
    """
    if not request or not request.strip():
        raise ValueError("Request is required.")

    # Provider config — same pattern as the agent presets and llm_call
    heal = settings.heal.model_copy()
    if provider:
        heal.provider = provider
    if model:
        heal.model = model
    if api_key:
        key_field = {
            "openai":    "openai_api_key",
            "anthropic": "anthropic_api_key",
            "groq":      "groq_api_key",
        }.get(heal.provider)
        if key_field:
            setattr(heal, key_field, api_key)

    llm = create_provider(heal)
    user_message = _build_user_message(current_yaml, request, catalog, error)

    response = await llm.chat(
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_message}],
    )
    text = llm.extract_text(response)

    # Coerce to structured output. The fallback gives a clean failure mode
    # if the model returned non-JSON (it shouldn't, but providers vary).
    parsed = parse_json_response(text, {
        "yaml": current_yaml,
        "explanation": "Could not parse the model's response. Original YAML kept unchanged.",
        "changed_nodes": [],
    })

    proposed_yaml = _strip_yaml_codefence(str(parsed.get("yaml", current_yaml)))
    explanation = str(parsed.get("explanation", "")).strip()
    changed = parsed.get("changed_nodes", [])
    if not isinstance(changed, list):
        changed = []

    return {
        "yaml":          proposed_yaml,
        "explanation":   explanation,
        "changed_nodes": [str(n) for n in changed],
        "model":         heal.model,
        "usage": {
            "input_tokens":  llm.total_usage.input_tokens,
            "output_tokens": llm.total_usage.output_tokens,
        },
    }
