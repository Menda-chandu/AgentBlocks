import json
import asyncio
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List, Optional
from croniter import croniter
import time


class WorkflowScheduler:
    """Scheduler for running workflows on cron-like schedules"""
    
    def __init__(self, config_dir: Path = None):
        self.config_dir = config_dir or Path.home() / ".agentblocks" / "schedules"
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.config_file = self.config_dir / "schedules.json"
        self.schedules = self._load_schedules()
        self.running = False
    
    def _load_schedules(self) -> Dict[str, Any]:
        """Load schedules from config file"""
        if self.config_file.exists():
            with open(self.config_file) as f:
                return json.load(f)
        return {"schedules": []}
    
    def _save_schedules(self):
        """Save schedules to config file"""
        with open(self.config_file, "w") as f:
            json.dump(self.schedules, f, indent=2)
    
    def add_schedule(
        self,
        name: str,
        workflow_path: str,
        cron_expression: str,
        enabled: bool = True,
        parallel: bool = True
    ) -> Dict[str, Any]:
        """Add a new schedule"""
        # Validate cron expression
        try:
            croniter(cron_expression)
        except Exception as e:
            raise ValueError(f"Invalid cron expression: {e}")
        
        schedule = {
            "name": name,
            "workflow_path": workflow_path,
            "cron_expression": cron_expression,
            "enabled": enabled,
            "parallel": parallel,
            "created_at": datetime.now().isoformat(),
            "last_run": None,
            "next_run": None,
            "run_count": 0
        }
        
        # Calculate next run
        schedule["next_run"] = self._get_next_run(cron_expression)
        
        # Check if schedule with this name exists
        existing = [s for s in self.schedules["schedules"] if s["name"] == name]
        if existing:
            # Update existing
            idx = self.schedules["schedules"].index(existing[0])
            self.schedules["schedules"][idx] = schedule
        else:
            # Add new
            self.schedules["schedules"].append(schedule)
        
        self._save_schedules()
        return schedule
    
    def remove_schedule(self, name: str) -> bool:
        """Remove a schedule"""
        original_len = len(self.schedules["schedules"])
        self.schedules["schedules"] = [
            s for s in self.schedules["schedules"] if s["name"] != name
        ]
        
        if len(self.schedules["schedules"]) < original_len:
            self._save_schedules()
            return True
        return False
    
    def enable_schedule(self, name: str) -> bool:
        """Enable a schedule"""
        for schedule in self.schedules["schedules"]:
            if schedule["name"] == name:
                schedule["enabled"] = True
                self._save_schedules()
                return True
        return False
    
    def disable_schedule(self, name: str) -> bool:
        """Disable a schedule"""
        for schedule in self.schedules["schedules"]:
            if schedule["name"] == name:
                schedule["enabled"] = False
                self._save_schedules()
                return True
        return False
    
    def list_schedules(self) -> List[Dict[str, Any]]:
        """List all schedules"""
        return self.schedules["schedules"]
    
    def _get_next_run(self, cron_expression: str) -> str:
        """Calculate next run time"""
        cron = croniter(cron_expression, datetime.now())
        return cron.get_next(datetime).isoformat()
    
    async def _execute_workflow(self, schedule: Dict[str, Any]):
        """Execute a scheduled workflow"""
        from agentblocks.engine.executor import WorkflowExecutor
        
        workflow_path = Path(schedule["workflow_path"])
        
        if not workflow_path.exists():
            print(f"⚠️  Workflow not found: {workflow_path}")
            return
        
        print(f"▶️  Running scheduled workflow: {schedule['name']}")
        
        try:
            executor = WorkflowExecutor(workflow_path)
            await executor.execute(parallel=schedule.get("parallel", True))
            
            # Update schedule
            schedule["last_run"] = datetime.now().isoformat()
            schedule["run_count"] += 1
            schedule["next_run"] = self._get_next_run(schedule["cron_expression"])
            self._save_schedules()
            
            print(f"✓ Completed: {schedule['name']}")
        
        except Exception as e:
            print(f"✗ Failed: {schedule['name']} - {str(e)}")
    
    async def run(self):
        """Run the scheduler (blocking)"""
        self.running = True
        print("🕐 Scheduler started")
        print(f"📋 Monitoring {len(self.schedules['schedules'])} schedule(s)")
        
        while self.running:
            now = datetime.now()
            
            for schedule in self.schedules["schedules"]:
                if not schedule.get("enabled", True):
                    continue
                
                next_run = datetime.fromisoformat(schedule["next_run"])
                
                if now >= next_run:
                    await self._execute_workflow(schedule)
            
            # Sleep for 30 seconds before checking again
            await asyncio.sleep(30)
    
    def stop(self):
        """Stop the scheduler"""
        self.running = False
        print("🛑 Scheduler stopped")
