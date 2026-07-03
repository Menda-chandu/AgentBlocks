from typing import Any, Dict
from agentblocks.engine.node import Node


class JSONPathNode(Node):
    """Query JSON with dot-path expressions"""
    node_type = "json_path"

    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        path = self.config.get("path", "")
        data = inputs.get("data", inputs)
        default = self.config.get("default", None)

        result = self._resolve_path(data, path, default)
        return {"result": result}

    @staticmethod
    def _resolve_path(data, path, default=None):
        parts = path.replace("[", ".[").split(".")
        current = data
        for part in parts:
            if not part:
                continue
            if part.startswith("[") and part.endswith("]"):
                idx = part[1:-1]
                if idx == "*" and isinstance(current, list):
                    return current
                try:
                    current = current[int(idx)]
                except (IndexError, TypeError, ValueError):
                    return default
            elif isinstance(current, dict):
                current = current.get(part, default)
                if current is default and current is None:
                    return default
            else:
                return default
        return current

    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "json_path", "description": "Query JSON with dot-path (e.g. users[0].name)",
            "config": {"path": {"type": "string"}, "default": {"type": "any", "optional": True}},
            "inputs": [{"name": "data", "type": "any"}], "outputs": [{"name": "result", "type": "any"}],
        }
