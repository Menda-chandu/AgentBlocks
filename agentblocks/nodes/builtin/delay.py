from typing import Any, Dict
from agentblocks.engine.node import Node
import asyncio


class DelayNode(Node):
    """Sleep/pause execution"""
    node_type = "delay"

    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        seconds = self.config.get("seconds", 1)
        await asyncio.sleep(seconds)
        return {"delayed": seconds}

    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "delay", "description": "Pause execution for N seconds (rate limiting, pacing)",
            "config": {"seconds": {"type": "number"}},
            "inputs": [], "outputs": [{"name": "delayed", "type": "number"}],
        }
