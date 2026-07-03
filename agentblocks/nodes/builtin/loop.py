from typing import Any, Dict, List
from agentblocks.engine.node import Node


class LoopNode(Node):
    """Node for iterating over collections"""
    
    node_type = "loop"
    
    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        loop_type = self.config.get("loop_type", "foreach")
        
        if loop_type == "foreach":
            # Iterate over an array. Return raw items in `results` so the
            # executor's per-iteration substitution at executor.py:_execute_loop_body
            # sees raw values (not wrapper dicts). Mirrors the shape of `range` mode.
            items = inputs.get("items", [])
            if not isinstance(items, list):
                items = [items]

            return {
                "results": items,
                "count": len(items),
                "items": items,
            }
        
        elif loop_type == "range":
            start = self.config.get("start", 0)
            end = self.config.get("end", 10)
            step = self.config.get("step", 1)
            
            items = list(range(start, end, step))
            results = [{"index": i, "value": v} for i, v in enumerate(items)]
            
            return {
                "results": items,
                "count": len(items),
                "items": items
            }
        
        elif loop_type == "while":
            # The loop node itself just publishes config and a starting iteration
            # marker. The executor's _execute_while_loop_body actually runs the
            # body and stops when the condition becomes false (or max_iterations
            # is reached).
            return {
                "loop_type": "while",
                "max_iterations": self.config.get("max_iterations", 100),
                "condition_type": self.config.get("condition_type", "is_not_empty"),
                "field": self.config.get("field", ""),
                "value": self.config.get("value"),
                # Initial counter — body nodes can read {{<loop_id>.index}}
                "index": 0,
                "items": [],
                "results": [],
            }
        
        else:
            raise ValueError(f"Unknown loop type: {loop_type}")
    
    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "loop",
            "description": "Iterate over collections or ranges",
            "config": {
                "loop_type": {
                    "type": "string",
                    "enum": ["foreach", "range", "while"]
                },
                "start": {"type": "integer", "optional": True},
                "end": {"type": "integer", "optional": True},
                "step": {"type": "integer", "optional": True},
                "max_iterations": {"type": "integer", "optional": True},
                "condition_type": {"type": "string", "optional": True,
                                   "description": "For while-loops: same enum as conditional node"},
                "field": {"type": "string", "optional": True,
                          "description": "For while-loops: dotted-path to read between iterations"},
                "value": {"type": "any", "optional": True,
                          "description": "For while-loops: compare-against value"},
            },
            "inputs": [
                {"name": "items", "type": "array", "required": False}
            ],
            "outputs": [
                {"name": "results", "type": "array"},
                {"name": "count", "type": "integer"}
            ]
        }
