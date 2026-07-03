from typing import Any, Dict
from agentblocks.engine.node import Node
import base64


class Base64Node(Node):
    """Base64 encode and decode"""
    node_type = "base64"

    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        operation = self.config.get("operation", "encode")
        text = str(inputs.get("text", inputs.get("data", "")))

        if operation == "encode":
            return {"result": base64.b64encode(text.encode()).decode()}
        elif operation == "decode":
            return {"result": base64.b64decode(text.encode()).decode()}
        else:
            raise ValueError(f"Unknown base64 operation: {operation}")

    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "base64", "description": "Base64 encode/decode",
            "config": {"operation": {"type": "string", "enum": ["encode", "decode"]}},
            "inputs": [{"name": "text", "type": "string"}], "outputs": [{"name": "result", "type": "string"}],
        }
