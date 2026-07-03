from typing import Any, Dict
from agentblocks.engine.node import Node
import re


class RegexNode(Node):
    """Regex match, extract, and replace"""
    node_type = "regex"

    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        text = str(inputs.get("text", inputs.get("data", "")))
        pattern = self.config.get("pattern", "")
        operation = self.config.get("operation", "match")
        replacement = self.config.get("replacement", "")
        flags = re.IGNORECASE if self.config.get("ignore_case", False) else 0

        if operation == "match":
            m = re.search(pattern, text, flags)
            return {"matched": m is not None, "match": m.group(0) if m else None, "groups": list(m.groups()) if m else []}
        elif operation == "find_all":
            return {"matches": re.findall(pattern, text, flags), "count": len(re.findall(pattern, text, flags))}
        elif operation == "replace":
            result = re.sub(pattern, replacement, text, flags=flags)
            return {"result": result}
        elif operation == "split":
            return {"parts": re.split(pattern, text, flags=flags)}
        else:
            raise ValueError(f"Unknown regex operation: {operation}")

    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "regex", "description": "Regex match, extract, replace, split",
            "config": {"pattern": {"type": "string"}, "operation": {"type": "string", "enum": ["match", "find_all", "replace", "split"]}, "replacement": {"type": "string", "optional": True}, "ignore_case": {"type": "boolean", "optional": True}},
            "inputs": [{"name": "text", "type": "string"}], "outputs": [{"name": "result", "type": "any"}],
        }
