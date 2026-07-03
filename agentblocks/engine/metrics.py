import json
from pathlib import Path
from typing import Dict, Any, List
from datetime import datetime, timedelta
from collections import defaultdict


class MetricsCollector:
    """Collect and analyze workflow execution metrics"""
    
    def __init__(self, logs_dir: Path = None):
        self.logs_dir = logs_dir or Path.home() / ".agentblocks" / "logs"
    
    def get_execution_stats(self, days: int = 7) -> Dict[str, Any]:
        """Get execution statistics for the last N days"""
        cutoff_date = datetime.now() - timedelta(days=days)
        
        stats = {
            "total_executions": 0,
            "successful": 0,
            "failed": 0,
            "success_rate": 0.0,
            "avg_duration_seconds": 0.0,
            "workflows": defaultdict(lambda: {
                "executions": 0,
                "successes": 0,
                "failures": 0,
                "avg_duration": 0.0
            }),
            "nodes": defaultdict(lambda: {
                "executions": 0,
                "successes": 0,
                "failures": 0,
                "avg_duration": 0.0
            }),
            "daily_executions": defaultdict(int)
        }
        
        # Read all log files
        for log_file in self.logs_dir.glob("*.json"):
            if log_file.name == "index.json":
                continue
            
            try:
                with open(log_file) as f:
                    log_data = json.load(f)
                
                # Check if within date range
                start_time = datetime.fromisoformat(log_data["start_time"])
                if start_time < cutoff_date:
                    continue
                
                # Overall stats
                stats["total_executions"] += 1
                
                if log_data["status"] == "success":
                    stats["successful"] += 1
                else:
                    stats["failed"] += 1
                
                # Duration
                if log_data["end_time"]:
                    end_time = datetime.fromisoformat(log_data["end_time"])
                    duration = (end_time - start_time).total_seconds()
                    
                    # Update average duration
                    current_avg = stats["avg_duration_seconds"]
                    n = stats["total_executions"]
                    stats["avg_duration_seconds"] = (current_avg * (n - 1) + duration) / n
                
                # Workflow stats
                workflow_name = log_data["workflow_name"]
                wf_stats = stats["workflows"][workflow_name]
                wf_stats["executions"] += 1
                
                if log_data["status"] == "success":
                    wf_stats["successes"] += 1
                else:
                    wf_stats["failures"] += 1
                
                if log_data["end_time"]:
                    end_time = datetime.fromisoformat(log_data["end_time"])
                    duration = (end_time - start_time).total_seconds()
                    current_avg = wf_stats["avg_duration"]
                    n = wf_stats["executions"]
                    wf_stats["avg_duration"] = (current_avg * (n - 1) + duration) / n
                
                # Node stats
                for node in log_data.get("nodes", []):
                    node_type = node["node_type"]
                    node_stats = stats["nodes"][node_type]
                    node_stats["executions"] += 1
                    
                    if node["status"] == "success":
                        node_stats["successes"] += 1
                    else:
                        node_stats["failures"] += 1
                    
                    if node["start_time"] and node["end_time"]:
                        start = datetime.fromisoformat(node["start_time"])
                        end = datetime.fromisoformat(node["end_time"])
                        duration = (end - start).total_seconds()
                        current_avg = node_stats["avg_duration"]
                        n = node_stats["executions"]
                        node_stats["avg_duration"] = (current_avg * (n - 1) + duration) / n
                
                # Daily executions
                date_key = start_time.strftime("%Y-%m-%d")
                stats["daily_executions"][date_key] += 1
            
            except Exception:
                continue
        
        # Calculate success rate
        if stats["total_executions"] > 0:
            stats["success_rate"] = (stats["successful"] / stats["total_executions"]) * 100
        
        # Convert defaultdicts to regular dicts
        stats["workflows"] = dict(stats["workflows"])
        stats["nodes"] = dict(stats["nodes"])
        stats["daily_executions"] = dict(stats["daily_executions"])
        
        return stats
    
    def get_node_performance(self) -> List[Dict[str, Any]]:
        """Get performance metrics for each node type"""
        stats = self.get_execution_stats(days=30)
        
        performance = []
        for node_type, node_stats in stats["nodes"].items():
            success_rate = 0.0
            if node_stats["executions"] > 0:
                success_rate = (node_stats["successes"] / node_stats["executions"]) * 100
            
            performance.append({
                "node_type": node_type,
                "executions": node_stats["executions"],
                "success_rate": success_rate,
                "avg_duration": node_stats["avg_duration"],
                "failures": node_stats["failures"]
            })
        
        # Sort by executions
        performance.sort(key=lambda x: x["executions"], reverse=True)
        
        return performance
    
    def get_workflow_performance(self) -> List[Dict[str, Any]]:
        """Get performance metrics for each workflow"""
        stats = self.get_execution_stats(days=30)
        
        performance = []
        for workflow_name, wf_stats in stats["workflows"].items():
            success_rate = 0.0
            if wf_stats["executions"] > 0:
                success_rate = (wf_stats["successes"] / wf_stats["executions"]) * 100
            
            performance.append({
                "workflow": workflow_name,
                "executions": wf_stats["executions"],
                "success_rate": success_rate,
                "avg_duration": wf_stats["avg_duration"],
                "failures": wf_stats["failures"]
            })
        
        # Sort by executions
        performance.sort(key=lambda x: x["executions"], reverse=True)
        
        return performance
    
    def get_error_summary(self, days: int = 7) -> List[Dict[str, Any]]:
        """Get summary of errors"""
        cutoff_date = datetime.now() - timedelta(days=days)
        errors = []
        
        for log_file in self.logs_dir.glob("*.json"):
            if log_file.name == "index.json":
                continue
            
            try:
                with open(log_file) as f:
                    log_data = json.load(f)
                
                start_time = datetime.fromisoformat(log_data["start_time"])
                if start_time < cutoff_date:
                    continue
                
                if log_data["status"] == "failed":
                    for node in log_data.get("nodes", []):
                        if node.get("error"):
                            errors.append({
                                "workflow": log_data["workflow_name"],
                                "node": node["node_id"],
                                "node_type": node["node_type"],
                                "error": node["error"],
                                "time": node["start_time"]
                            })
            
            except Exception:
                continue
        
        return errors
