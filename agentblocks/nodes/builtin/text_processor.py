from typing import Any, Dict
from agentblocks.engine.node import Node


class TextProcessorNode(Node):
    """Common text operations"""
    node_type = "text_processor"

    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        text = str(inputs.get("text", inputs.get("data", "")))
        operation = self.config.get("operation", "trim")

        ops = {
            "upper": lambda t: {"result": t.upper()},
            "lower": lambda t: {"result": t.lower()},
            "trim": lambda t: {"result": t.strip()},
            "split": lambda t: {"parts": t.split(self.config.get("delimiter", "\n")), "count": len(t.split(self.config.get("delimiter", "\n")))},
            "join": lambda t: {"result": self.config.get("delimiter", "\n").join(inputs.get("parts", inputs.get("items", [])))},
            "replace": lambda t: {"result": t.replace(self.config.get("old", ""), self.config.get("new", ""))},
            "truncate": lambda t: {"result": t[:self.config.get("length", 100)] + ("..." if len(t) > self.config.get("length", 100) else "")},
            "word_count": lambda t: {"count": len(t.split()), "char_count": len(t), "line_count": t.count("\n") + 1},
            "starts_with": lambda t: {"result": t.startswith(self.config.get("value", ""))},
            "ends_with": lambda t: {"result": t.endswith(self.config.get("value", ""))},
            "contains": lambda t: {"result": self.config.get("value", "") in t},
            "reverse": lambda t: {"result": t[::-1]},
            "lines": lambda t: {"lines": [l for l in t.splitlines() if l.strip()], "count": len([l for l in t.splitlines() if l.strip()])},
        }

        if operation not in ops:
            raise ValueError(f"Unknown text operation: {operation}")
        return ops[operation](text)

    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "text_processor", "description": "Text ops: upper, lower, trim, split, join, replace, truncate, word_count, etc.",
            "config": {"operation": {"type": "string", "enum": list("upper lower trim split join replace truncate word_count starts_with ends_with contains reverse lines".split())}, "delimiter": {"type": "string", "optional": True}, "old": {"type": "string", "optional": True}, "new": {"type": "string", "optional": True}, "length": {"type": "integer", "optional": True}, "value": {"type": "string", "optional": True}},
            "inputs": [{"name": "text", "type": "string"}], "outputs": [{"name": "result", "type": "any"}],
        }
