from typing import Dict, Type, List
from agentblocks.engine.node import Node
import importlib
import inspect
from pathlib import Path


class NodeRegistry:
    """Registry for all available nodes"""
    
    def __init__(self):
        self._nodes: Dict[str, Type[Node]] = {}
    
    def register(self, node_type: str, node_class: Type[Node]):
        """Register a node type"""
        self._nodes[node_type] = node_class
    
    def get(self, node_type: str) -> Type[Node]:
        """Get a node class by type"""
        if node_type not in self._nodes:
            raise ValueError(f"Unknown node type: {node_type}")
        return self._nodes[node_type]
    
    def list_nodes(self) -> List[str]:
        """List all registered node types"""
        return list(self._nodes.keys())
    
    def discover_builtin_nodes(self):
        """Auto-discover built-in nodes"""
        builtin_path = Path(__file__).parent.parent / "nodes" / "builtin"
        for file in builtin_path.glob("*.py"):
            if file.name.startswith("_"):
                continue
            module_name = f"agentblocks.nodes.builtin.{file.stem}"
            module = importlib.import_module(module_name)

            for name, obj in inspect.getmembers(module):
                if inspect.isclass(obj) and issubclass(obj, Node) and obj != Node:
                    node_type = getattr(obj, "node_type", file.stem)
                    self.register(node_type, obj)

    def discover_preset_agents(self):
        """Auto-discover preset agent nodes from agentblocks/agents/presets/.

        Each module in presets/ defines a Node subclass with a node_type. We skip
        prompts/ (just system-prompt strings) and base.py (the abstract substrate).
        """
        presets_path = Path(__file__).parent.parent / "agents" / "presets"
        if not presets_path.exists():
            return
        for file in presets_path.glob("*.py"):
            if file.name.startswith("_") or file.name == "base.py":
                continue
            module_name = f"agentblocks.agents.presets.{file.stem}"
            module = importlib.import_module(module_name)

            for name, obj in inspect.getmembers(module):
                if inspect.isclass(obj) and issubclass(obj, Node) and obj != Node:
                    node_type = getattr(obj, "node_type", "")
                    # Skip the abstract base — it has node_type = ""
                    if not node_type:
                        continue
                    self.register(node_type, obj)

    def discover_custom_nodes(self, custom_path: Path):
        """Auto-discover custom nodes from user directory"""
        if not custom_path.exists():
            return

        for file in custom_path.glob("*.py"):
            if file.name.startswith("_"):
                continue
            spec = importlib.util.spec_from_file_location(file.stem, file)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)

            for name, obj in inspect.getmembers(module):
                if inspect.isclass(obj) and issubclass(obj, Node) and obj != Node:
                    node_type = getattr(obj, "node_type", file.stem)
                    self.register(node_type, obj)


# Global registry instance
registry = NodeRegistry()
