"""Shared condition-evaluation logic.

Used by `nodes/builtin/conditional.py` and the executor's while-loop body
(see `_execute_while_loop_body`).

The supported condition types are deliberately the same as the conditional node
so both surfaces feel consistent to YAML authors.
"""
from __future__ import annotations

from typing import Any, Dict


def resolve_field(inputs: Dict[str, Any], field: str) -> Any:
    """Walk a (possibly dotted) `field` path through `inputs`.

    Returns None if any segment is missing.
    """
    if not field:
        return None
    if "." not in field:
        return inputs.get(field) if isinstance(inputs, dict) else None

    value: Any = inputs
    for part in field.split("."):
        if isinstance(value, dict):
            value = value.get(part)
        else:
            return None
    return value


def evaluate(condition_type: str, input_value: Any, expected: Any,
             *, field: str = "", inputs: Dict[str, Any] | None = None) -> bool:
    """Evaluate `input_value <condition_type> expected`.

    `field` and `inputs` are only used for the `exists` / `not_exists`
    condition types, which look up a top-level key by name.
    """
    if condition_type == "equals":
        return input_value == expected
    if condition_type == "not_equals":
        return input_value != expected
    if condition_type == "greater_than":
        return input_value is not None and input_value > expected
    if condition_type == "less_than":
        return input_value is not None and input_value < expected
    if condition_type == "greater_or_equal":
        return input_value is not None and input_value >= expected
    if condition_type == "less_or_equal":
        return input_value is not None and input_value <= expected
    if condition_type == "contains":
        return expected in str(input_value) if input_value is not None else False
    if condition_type == "not_contains":
        return expected not in str(input_value) if input_value is not None else True
    if condition_type == "is_empty":
        return not input_value or input_value == "" or input_value == []
    if condition_type == "is_not_empty":
        return bool(input_value)
    if condition_type == "exists":
        return bool(inputs) and field in inputs
    if condition_type == "not_exists":
        return not (bool(inputs) and field in inputs)
    # Unknown type → treat as false (matches the original node's fallthrough)
    return False
