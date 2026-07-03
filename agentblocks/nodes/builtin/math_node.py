from typing import Any, Dict, List
from agentblocks.engine.node import Node


class MathNode(Node):
    """Math operations on numbers and arrays"""
    node_type = "math"

    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        operation = self.config.get("operation", "add")

        # Array operations
        if operation in ("sum", "avg", "min", "max", "count"):
            items = inputs.get("items", inputs.get("data", []))
            if not isinstance(items, list):
                items = [items]
            nums = [float(x) for x in items if self._is_number(x)]
            if not nums:
                return {"result": 0, "count": 0}
            ops = {"sum": sum(nums), "avg": sum(nums) / len(nums), "min": min(nums), "max": max(nums), "count": len(nums)}
            return {"result": ops[operation], "count": len(nums)}

        # Binary operations
        a = float(inputs.get("a", self.config.get("a", 0)))
        b = float(inputs.get("b", self.config.get("b", 0)))
        ops = {"add": a + b, "subtract": a - b, "multiply": a * b, "divide": a / b if b != 0 else 0, "modulo": a % b if b != 0 else 0, "power": a ** b}

        if operation not in ops:
            raise ValueError(f"Unknown math operation: {operation}")
        result = ops[operation]
        return {"result": int(result) if result == int(result) else result}

    @staticmethod
    def _is_number(x):
        try:
            float(x)
            return True
        except (ValueError, TypeError):
            return False

    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "math", "description": "Math: add, subtract, multiply, divide, sum, avg, min, max",
            "config": {"operation": {"type": "string", "enum": ["add", "subtract", "multiply", "divide", "modulo", "power", "sum", "avg", "min", "max", "count"]}, "a": {"type": "number", "optional": True}, "b": {"type": "number", "optional": True}},
            "inputs": [{"name": "items", "type": "array", "required": False}], "outputs": [{"name": "result", "type": "number"}],
        }
