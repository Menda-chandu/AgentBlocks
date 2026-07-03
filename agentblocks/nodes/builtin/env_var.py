from typing import Any, Dict
from agentblocks.engine.node import Node
import os


class EnvVarNode(Node):
    """Read environment variables"""
    node_type = "env_var"

    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        names = self.config.get("names", [])
        prefix = self.config.get("prefix", "")

        if names:
            result = {name: os.getenv(name, self.config.get("default", "")) for name in names}
        elif prefix:
            result = {k: v for k, v in os.environ.items() if k.startswith(prefix)}
        else:
            name = self.config.get("name", "")
            result = {"value": os.getenv(name, self.config.get("default", ""))}

        return result

    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "env_var", "description": "Read environment variables by name or prefix",
            "config": {"name": {"type": "string", "optional": True}, "names": {"type": "array", "optional": True}, "prefix": {"type": "string", "optional": True}, "default": {"type": "string", "optional": True}},
            "inputs": [], "outputs": [{"name": "value", "type": "any"}],
        }
