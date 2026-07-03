from typing import Any, Dict
from agentblocks.engine.node import Node


class SwitchNode(Node):
    """Multi-way branching (switch/case)"""
    node_type = "switch"

    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        field = self.config.get("field", "")
        cases = self.config.get("cases", {})
        default = self.config.get("default", "default")

        # Resolve field value from inputs
        value = inputs
        for part in field.split("."):
            if isinstance(value, dict):
                value = value.get(part)
            else:
                value = None
                break

        value_str = str(value) if value is not None else ""
        matched_branch = cases.get(value_str, default)

        return {"branch": matched_branch, "value": value, "matched": value_str in cases}

    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "switch", "description": "Multi-way branching — match a value to named branches",
            "config": {"field": {"type": "string"}, "cases": {"type": "object"}, "default": {"type": "string", "optional": True}},
            "inputs": [{"name": "data", "type": "any"}], "outputs": [{"name": "branch", "type": "string"}],
        }
