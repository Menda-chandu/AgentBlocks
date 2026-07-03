from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional
from pydantic import BaseModel


class NodeConfig(BaseModel):
    """Base configuration for nodes"""
    pass


class NodeLimits(BaseModel):
    """Execution limits for nodes"""
    timeout: Optional[int] = None
    retries: int = 0
    retry_delay: int = 1
    self_heal: bool = False


class NodeInput(BaseModel):
    name: str
    type: str
    required: bool = True


class NodeOutput(BaseModel):
    name: str
    type: str


class Node(ABC):
    """Base class for all nodes"""
    
    def __init__(self, node_id: str, config: Dict[str, Any], limits: Optional[NodeLimits] = None):
        self.node_id = node_id
        self.config = config
        self.limits = limits or NodeLimits()
    
    @abstractmethod
    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        """Execute the node with given inputs"""
        pass
    
    @classmethod
    @abstractmethod
    def get_schema(cls) -> Dict[str, Any]:
        """Return node schema for validation"""
        pass
    
    def validate_inputs(self, inputs: Dict[str, Any]) -> bool:
        """Validate inputs against schema"""
        schema = self.get_schema()
        required_inputs = [inp["name"] for inp in schema.get("inputs", []) if inp.get("required", True)]
        return all(inp in inputs for inp in required_inputs)
