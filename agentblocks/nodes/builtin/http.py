from typing import Any, Dict
from agentblocks.engine.node import Node
import httpx


class HTTPNode(Node):
    """Node for HTTP requests"""
    
    node_type = "http_request"
    
    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        # By the time we run, the executor has already substituted every
        # {{node.path}} placeholder in the config via engine.templating.
        url = self.config.get("url", "")
        method = self.config.get("method", "GET").upper()
        headers = self.config.get("headers", {})
        params = self.config.get("params", {})
        body = self.config.get("body")

        async with httpx.AsyncClient() as client:
            response = await client.request(
                method=method,
                url=url,
                headers=headers,
                params=params,
                json=body if isinstance(body, dict) else None,
                content=body if isinstance(body, str) else None
            )
            
            # Try to parse as JSON, fallback to text
            try:
                data = response.json()
            except:
                data = response.text
            
            return {
                "status_code": response.status_code,
                "headers": dict(response.headers),
                "data": data
            }
    
    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "http_request",
            "description": "Make HTTP requests",
            "config": {
                "url": {"type": "string"},
                "method": {"type": "string", "enum": ["GET", "POST", "PUT", "DELETE", "PATCH"]},
                "headers": {"type": "object", "optional": True},
                "params": {"type": "object", "optional": True},
                "body": {"type": "any", "optional": True}
            },
            "inputs": [],
            "outputs": [
                {"name": "status_code", "type": "integer"},
                {"name": "headers", "type": "object"},
                {"name": "data", "type": "any"}
            ]
        }
