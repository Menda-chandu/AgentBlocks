from typing import Any, Dict
from agentblocks.engine.node import Node
import json


class TransformNode(Node):
    """Node for data transformations"""
    
    node_type = "transform"
    
    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        operation = self.config.get("operation", "passthrough")
        
        if operation == "passthrough":
            return inputs
        
        elif operation == "extract":
            # Extract specific fields
            fields = self.config.get("fields", [])
            result = {}
            for field in fields:
                if "." in field:
                    # Nested field access
                    parts = field.split(".")
                    value = inputs
                    for part in parts:
                        value = value.get(part) if isinstance(value, dict) else None
                    result[field] = value
                else:
                    result[field] = inputs.get(field)
            return result
        
        elif operation == "map":
            # Map input field to output field
            mapping = self.config.get("mapping", {})
            result = {}
            for out_key, in_key in mapping.items():
                result[out_key] = inputs.get(in_key)
            return result
        
        elif operation == "filter":
            # Filter based on condition
            condition = self.config.get("condition", {})
            field = condition.get("field")
            operator = condition.get("operator", "==")
            value = condition.get("value")
            
            input_value = inputs.get(field)
            
            if operator == "==":
                passes = input_value == value
            elif operator == "!=":
                passes = input_value != value
            elif operator == ">":
                passes = input_value > value
            elif operator == "<":
                passes = input_value < value
            elif operator == "contains":
                passes = value in str(input_value)
            else:
                passes = True
            
            return {"passed": passes, "data": inputs if passes else None}
        
        elif operation == "json_parse":
            # Parse JSON string
            json_field = self.config.get("field", "data")
            json_str = inputs.get(json_field, "{}")
            return {"parsed": json.loads(json_str)}
        
        elif operation == "json_stringify":
            # Convert to JSON string
            return {"json": json.dumps(inputs)}
        
        else:
            raise ValueError(f"Unknown operation: {operation}")
    
    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "transform",
            "description": "Transform data (extract, map, filter, json operations)",
            "config": {
                "operation": {
                    "type": "string",
                    "enum": ["passthrough", "extract", "map", "filter", "json_parse", "json_stringify"]
                },
                "fields": {"type": "array", "optional": True},
                "mapping": {"type": "object", "optional": True},
                "condition": {"type": "object", "optional": True},
                "field": {"type": "string", "optional": True}
            },
            "inputs": [],
            "outputs": [{"name": "result", "type": "any"}]
        }
