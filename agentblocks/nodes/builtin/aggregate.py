from typing import Any, Dict
from agentblocks.engine.node import Node


class AggregateNode(Node):
    """Aggregate, sort, deduplicate, group arrays"""
    node_type = "aggregate"

    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        operation = self.config.get("operation", "sort")
        items = inputs.get("items", inputs.get("data", inputs.get("rows", [])))
        if not isinstance(items, list):
            items = [items]

        if operation == "sort":
            key = self.config.get("key", None)
            reverse = self.config.get("reverse", False)
            if key and items and isinstance(items[0], dict):
                result = sorted(items, key=lambda x: x.get(key, ""), reverse=reverse)
            else:
                result = sorted(items, reverse=reverse)
            return {"items": result, "count": len(result)}

        elif operation == "deduplicate":
            key = self.config.get("key", None)
            if key and items and isinstance(items[0], dict):
                seen = set()
                result = []
                for item in items:
                    v = item.get(key)
                    if v not in seen:
                        seen.add(v)
                        result.append(item)
            else:
                result = list(dict.fromkeys(items))
            return {"items": result, "count": len(result), "removed": len(items) - len(result)}

        elif operation == "group_by":
            key = self.config.get("key", "")
            groups = {}
            for item in items:
                k = str(item.get(key, "other")) if isinstance(item, dict) else str(item)
                groups.setdefault(k, []).append(item)
            return {"groups": groups, "group_count": len(groups)}

        elif operation == "flatten":
            result = []
            for item in items:
                if isinstance(item, list):
                    result.extend(item)
                else:
                    result.append(item)
            return {"items": result, "count": len(result)}

        elif operation == "reverse":
            return {"items": list(reversed(items)), "count": len(items)}

        elif operation == "slice":
            start = self.config.get("start", 0)
            end = self.config.get("end", len(items))
            result = items[start:end]
            return {"items": result, "count": len(result)}

        else:
            raise ValueError(f"Unknown aggregate operation: {operation}")

    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "aggregate", "description": "Sort, deduplicate, group_by, flatten, reverse, slice arrays",
            "config": {"operation": {"type": "string", "enum": ["sort", "deduplicate", "group_by", "flatten", "reverse", "slice"]}, "key": {"type": "string", "optional": True}, "reverse": {"type": "boolean", "optional": True}, "start": {"type": "integer", "optional": True}, "end": {"type": "integer", "optional": True}},
            "inputs": [{"name": "items", "type": "array"}], "outputs": [{"name": "items", "type": "array"}],
        }
