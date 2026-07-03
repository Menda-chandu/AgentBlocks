from typing import Any, Dict
from agentblocks.engine.node import Node
from pathlib import Path
import json


class FileIONode(Node):
    """Node for file I/O operations"""
    
    node_type = "file_io"
    
    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        # Executor's engine.templating has already substituted {{node.path}}
        # placeholders in the config.
        operation = self.config.get("operation", "read")
        filepath = self.config.get("path", "")

        path = Path(filepath)
        
        if operation == "read":
            if not path.exists():
                raise FileNotFoundError(f"File not found: {filepath}")
            
            content = path.read_text()
            
            # Try to parse as JSON if it's a .json file
            if path.suffix == ".json":
                try:
                    content = json.loads(content)
                except:
                    pass
            
            return {"content": content, "path": str(path)}
        
        elif operation == "write":
            # Get content from inputs first, then fall back to config
            content = inputs.get("content")
            if content is None:
                # Try to get any data from inputs (for piping results)
                if inputs:
                    content = inputs
                else:
                    content = self.config.get("content", "")
            
            # Create parent directories if needed
            path.parent.mkdir(parents=True, exist_ok=True)
            
            # If content is dict/list and file is .json, write as JSON
            if path.suffix == ".json" and isinstance(content, (dict, list)):
                path.write_text(json.dumps(content, indent=2))
            else:
                path.write_text(str(content))
            
            return {"path": str(path), "success": True}
        
        elif operation == "append":
            content = inputs.get("content", self.config.get("content", ""))
            
            path.parent.mkdir(parents=True, exist_ok=True)
            
            with open(path, "a") as f:
                f.write(str(content))
            
            return {"path": str(path), "success": True}
        
        elif operation == "delete":
            if path.exists():
                path.unlink()
                return {"path": str(path), "deleted": True}
            return {"path": str(path), "deleted": False}
        
        elif operation == "list":
            if not path.exists():
                raise FileNotFoundError(f"Directory not found: {filepath}")
            
            if path.is_dir():
                files = [str(f) for f in path.iterdir()]
                return {"files": files, "count": len(files)}
            else:
                raise ValueError(f"Not a directory: {filepath}")
        
        else:
            raise ValueError(f"Unknown operation: {operation}")
    
    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "file_io",
            "description": "File I/O operations (read, write, append, delete, list)",
            "config": {
                "operation": {
                    "type": "string",
                    "enum": ["read", "write", "append", "delete", "list"]
                },
                "path": {"type": "string"},
                "content": {"type": "string", "optional": True}
            },
            "inputs": [],
            "outputs": [{"name": "result", "type": "any"}]
        }
