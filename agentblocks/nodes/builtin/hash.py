from typing import Any, Dict
from agentblocks.engine.node import Node
import hashlib


class HashNode(Node):
    """Hash strings or file contents"""
    node_type = "hash"

    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        text = str(inputs.get("text", inputs.get("data", "")))
        algorithm = self.config.get("algorithm", "sha256")

        algos = {"md5": hashlib.md5, "sha1": hashlib.sha1, "sha256": hashlib.sha256, "sha512": hashlib.sha512}
        if algorithm not in algos:
            raise ValueError(f"Unknown hash algorithm: {algorithm}")

        h = algos[algorithm](text.encode()).hexdigest()
        return {"hash": h, "algorithm": algorithm, "length": len(h)}

    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "hash", "description": "Hash strings with MD5, SHA1, SHA256, SHA512",
            "config": {"algorithm": {"type": "string", "enum": ["md5", "sha1", "sha256", "sha512"]}},
            "inputs": [{"name": "text", "type": "string"}], "outputs": [{"name": "hash", "type": "string"}],
        }
