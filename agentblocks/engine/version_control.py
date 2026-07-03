import subprocess
from pathlib import Path
from typing import List, Dict, Any, Optional
from datetime import datetime
import yaml


class WorkflowVersionControl:
    """Git-based version control for workflows"""
    
    def __init__(self, workflows_dir: Path = None):
        self.workflows_dir = workflows_dir or Path.home() / ".agentblocks" / "workflows"
        self.workflows_dir.mkdir(parents=True, exist_ok=True)
        self._init_git_repo()
    
    def _init_git_repo(self):
        """Initialize git repository if not exists"""
        git_dir = self.workflows_dir / ".git"
        
        if not git_dir.exists():
            try:
                subprocess.run(
                    ["git", "init"],
                    cwd=self.workflows_dir,
                    capture_output=True,
                    check=True
                )
                
                # Create .gitignore
                gitignore = self.workflows_dir / ".gitignore"
                gitignore.write_text("*.pyc\n__pycache__/\n.DS_Store\n")
                
                # Initial commit
                subprocess.run(
                    ["git", "add", ".gitignore"],
                    cwd=self.workflows_dir,
                    capture_output=True
                )
                subprocess.run(
                    ["git", "commit", "-m", "Initial commit"],
                    cwd=self.workflows_dir,
                    capture_output=True
                )
            except subprocess.CalledProcessError:
                pass  # Git not available or already initialized
    
    def save_workflow(self, name: str, workflow_data: Dict[str, Any], message: str = None) -> bool:
        """Save and commit a workflow"""
        workflow_file = self.workflows_dir / f"{name}.yaml"
        
        # Save workflow
        with open(workflow_file, "w") as f:
            yaml.dump(workflow_data, f, default_flow_style=False, sort_keys=False)
        
        # Git commit
        try:
            subprocess.run(
                ["git", "add", f"{name}.yaml"],
                cwd=self.workflows_dir,
                capture_output=True,
                check=True
            )
            
            commit_message = message or f"Update workflow: {name}"
            subprocess.run(
                ["git", "commit", "-m", commit_message],
                cwd=self.workflows_dir,
                capture_output=True,
                check=True
            )
            
            return True
        
        except subprocess.CalledProcessError:
            return False
    
    def get_workflow_history(self, name: str, limit: int = 10) -> List[Dict[str, Any]]:
        """Get commit history for a workflow"""
        try:
            result = subprocess.run(
                ["git", "log", f"--max-count={limit}", "--pretty=format:%H|%an|%ae|%ad|%s", f"{name}.yaml"],
                cwd=self.workflows_dir,
                capture_output=True,
                text=True,
                check=True
            )
            
            history = []
            for line in result.stdout.strip().split("\n"):
                if not line:
                    continue
                
                parts = line.split("|")
                if len(parts) >= 5:
                    history.append({
                        "commit": parts[0],
                        "author": parts[1],
                        "email": parts[2],
                        "date": parts[3],
                        "message": parts[4]
                    })
            
            return history
        
        except subprocess.CalledProcessError:
            return []
    
    def get_workflow_version(self, name: str, commit: str) -> Optional[Dict[str, Any]]:
        """Get a specific version of a workflow"""
        try:
            result = subprocess.run(
                ["git", "show", f"{commit}:{name}.yaml"],
                cwd=self.workflows_dir,
                capture_output=True,
                text=True,
                check=True
            )
            
            return yaml.safe_load(result.stdout)
        
        except subprocess.CalledProcessError:
            return None
    
    def diff_versions(self, name: str, commit1: str = "HEAD", commit2: str = "HEAD~1") -> str:
        """Get diff between two versions"""
        try:
            result = subprocess.run(
                ["git", "diff", commit2, commit1, "--", f"{name}.yaml"],
                cwd=self.workflows_dir,
                capture_output=True,
                text=True,
                check=True
            )
            
            return result.stdout
        
        except subprocess.CalledProcessError:
            return ""
    
    def restore_version(self, name: str, commit: str) -> bool:
        """Restore a workflow to a specific version"""
        try:
            # Get the old version
            workflow_data = self.get_workflow_version(name, commit)
            
            if not workflow_data:
                return False
            
            # Save it as a new commit
            return self.save_workflow(
                name,
                workflow_data,
                f"Restore workflow to version {commit[:7]}"
            )
        
        except Exception:
            return False
    
    def list_workflows(self) -> List[str]:
        """List all versioned workflows"""
        return [f.stem for f in self.workflows_dir.glob("*.yaml")]
    
    def create_tag(self, tag_name: str, message: str = None) -> bool:
        """Create a git tag"""
        try:
            tag_message = message or f"Tag: {tag_name}"
            subprocess.run(
                ["git", "tag", "-a", tag_name, "-m", tag_message],
                cwd=self.workflows_dir,
                capture_output=True,
                check=True
            )
            return True
        
        except subprocess.CalledProcessError:
            return False
    
    def list_tags(self) -> List[str]:
        """List all tags"""
        try:
            result = subprocess.run(
                ["git", "tag", "-l"],
                cwd=self.workflows_dir,
                capture_output=True,
                text=True,
                check=True
            )
            
            return [tag for tag in result.stdout.strip().split("\n") if tag]
        
        except subprocess.CalledProcessError:
            return []
