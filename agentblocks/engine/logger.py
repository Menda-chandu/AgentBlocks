import json
import secrets
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List


class ExecutionLogger:
    """Logger for workflow execution history"""
    
    def __init__(self, log_dir: Path = None):
        self.log_dir = log_dir or Path.home() / ".agentblocks" / "logs"
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.current_execution = None
    
    def start_execution(self, workflow_name: str, workflow_path: str) -> str:
        """Start logging a new execution"""
        execution_id = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(3)
        
        self.current_execution = {
            "execution_id": execution_id,
            "workflow_name": workflow_name,
            "workflow_path": str(workflow_path),
            "start_time": datetime.now().isoformat(),
            "end_time": None,
            "status": "running",
            "nodes": [],
            "errors": [],
            "results": {}
        }
        
        return execution_id
    
    def log_node_start(self, node_id: str, node_type: str, inputs: Dict[str, Any]):
        """Log node execution start"""
        if not self.current_execution:
            return
        
        node_log = {
            "node_id": node_id,
            "node_type": node_type,
            "start_time": datetime.now().isoformat(),
            "end_time": None,
            "status": "running",
            "inputs": inputs,
            "outputs": None,
            "error": None
        }
        
        self.current_execution["nodes"].append(node_log)
    
    def log_node_end(self, node_id: str, outputs: Dict[str, Any], error: str = None):
        """Log node execution end"""
        if not self.current_execution:
            return
        
        # Find the node log
        for node_log in self.current_execution["nodes"]:
            if node_log["node_id"] == node_id and node_log["end_time"] is None:
                node_log["end_time"] = datetime.now().isoformat()
                node_log["status"] = "failed" if error else "success"
                node_log["outputs"] = outputs
                node_log["error"] = error
                break
    
    def end_execution(self, results: Dict[str, Any], error: str = None):
        """End logging execution"""
        if not self.current_execution:
            return
        
        self.current_execution["end_time"] = datetime.now().isoformat()
        self.current_execution["status"] = "failed" if error else "success"
        self.current_execution["results"] = results
        
        if error:
            self.current_execution["errors"].append({
                "time": datetime.now().isoformat(),
                "error": error
            })
        
        # Save to file
        log_file = self.log_dir / f"{self.current_execution['execution_id']}.json"
        with open(log_file, "w") as f:
            json.dump(self.current_execution, f, indent=2)
        
        # Also update the index
        self._update_index()
        
        return log_file
    
    def _update_index(self):
        """Update the execution index"""
        index_file = self.log_dir / "index.json"
        
        # Load existing index
        if index_file.exists():
            with open(index_file) as f:
                index = json.load(f)
        else:
            index = {"executions": []}
        
        # Add current execution summary
        index["executions"].insert(0, {
            "execution_id": self.current_execution["execution_id"],
            "workflow_name": self.current_execution["workflow_name"],
            "start_time": self.current_execution["start_time"],
            "end_time": self.current_execution["end_time"],
            "status": self.current_execution["status"],
            "node_count": len(self.current_execution["nodes"])
        })
        
        # Keep only last 100 executions
        index["executions"] = index["executions"][:100]
        
        # Save index
        with open(index_file, "w") as f:
            json.dump(index, f, indent=2)
    
    def log_heal_attempt(self, node_id: str, heal_result: Dict[str, Any]):
        """Record a self-heal attempt against a failed node."""
        if not self.current_execution:
            return
        for node_log in self.current_execution["nodes"]:
            if node_log["node_id"] == node_id and node_log["end_time"] is None:
                node_log.setdefault("heal_attempts", []).append({
                    "timestamp": datetime.now().isoformat(),
                    "fault_category": heal_result.get("fault_category"),
                    "confidence": heal_result.get("confidence"),
                    "patches_applied": heal_result.get("patches_applied", []),
                    "fixed": heal_result.get("fixed", False),
                })
                break

    def get_execution_history(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Get execution history"""
        index_file = self.log_dir / "index.json"
        
        if not index_file.exists():
            return []
        
        with open(index_file) as f:
            index = json.load(f)
        
        return index["executions"][:limit]
    
    def get_execution_details(self, execution_id: str) -> Dict[str, Any]:
        """Get detailed execution log"""
        log_file = self.log_dir / f"{execution_id}.json"
        
        if not log_file.exists():
            return None
        
        with open(log_file) as f:
            return json.load(f)
