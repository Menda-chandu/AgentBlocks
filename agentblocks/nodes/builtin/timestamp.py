from typing import Any, Dict
from agentblocks.engine.node import Node
from datetime import datetime, timedelta, timezone


class TimestampNode(Node):
    """Generate timestamps and do date math"""
    node_type = "timestamp"

    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        operation = self.config.get("operation", "now")
        fmt = self.config.get("format", "%Y-%m-%dT%H:%M:%SZ")

        now = datetime.now(timezone.utc)

        if operation == "now":
            return {"timestamp": now.strftime(fmt), "epoch": int(now.timestamp()), "iso": now.isoformat()}
        elif operation == "add":
            days = self.config.get("days", 0)
            hours = self.config.get("hours", 0)
            minutes = self.config.get("minutes", 0)
            result = now + timedelta(days=days, hours=hours, minutes=minutes)
            return {"timestamp": result.strftime(fmt), "epoch": int(result.timestamp()), "iso": result.isoformat()}
        elif operation == "parse":
            date_str = str(inputs.get("text", inputs.get("data", "")))
            parsed = datetime.strptime(date_str, fmt)
            return {"timestamp": parsed.strftime(fmt), "epoch": int(parsed.timestamp()), "iso": parsed.isoformat()}
        elif operation == "diff":
            start = str(inputs.get("start", ""))
            end = str(inputs.get("end", now.strftime(fmt)))
            d1 = datetime.strptime(start, fmt)
            d2 = datetime.strptime(end, fmt)
            delta = d2 - d1
            return {"days": delta.days, "seconds": int(delta.total_seconds()), "hours": round(delta.total_seconds() / 3600, 2)}
        else:
            raise ValueError(f"Unknown timestamp operation: {operation}")

    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "timestamp", "description": "Generate timestamps, date math, parse dates",
            "config": {"operation": {"type": "string", "enum": ["now", "add", "parse", "diff"]}, "format": {"type": "string", "optional": True}, "days": {"type": "integer", "optional": True}, "hours": {"type": "integer", "optional": True}, "minutes": {"type": "integer", "optional": True}},
            "inputs": [], "outputs": [{"name": "timestamp", "type": "string"}, {"name": "epoch", "type": "integer"}],
        }
