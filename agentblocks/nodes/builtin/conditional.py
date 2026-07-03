from typing import Any, Dict
from agentblocks.engine.node import Node
from agentblocks.engine.conditions import evaluate, resolve_field


class ConditionalNode(Node):
    """Node for conditional branching"""

    node_type = "conditional"

    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        condition_type = self.config.get("condition_type", "equals")
        field = self.config.get("field", "")
        value = self.config.get("value")

        input_value = resolve_field(inputs, field)
        result = evaluate(condition_type, input_value, value, field=field, inputs=inputs)

        return {
            "condition_met": result,
            "branch": "true" if result else "false",
            "input_value": input_value,
            "expected_value": value,
        }
    
    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "conditional",
            "description": "Conditional branching based on input values",
            "config": {
                "condition_type": {
                    "type": "string",
                    "enum": [
                        "equals", "not_equals", 
                        "greater_than", "less_than",
                        "greater_or_equal", "less_or_equal",
                        "contains", "not_contains",
                        "is_empty", "is_not_empty",
                        "exists", "not_exists"
                    ]
                },
                "field": {"type": "string"},
                "value": {"type": "any", "optional": True}
            },
            "inputs": [],
            "outputs": [
                {"name": "condition_met", "type": "boolean"},
                {"name": "branch", "type": "string"},
                {"name": "input_value", "type": "any"},
                {"name": "expected_value", "type": "any"}
            ]
        }
