import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from agentblocks.config.settings import AB_DIR

SESSIONS_DIR = AB_DIR / "sessions"
HISTORY_PATH = AB_DIR / "history" / "repairs.json"


class SessionLogger:
    """Logs errors, diagnoses, and repairs for a monitoring session."""

    def __init__(self, session_id: Optional[str] = None):
        self.session_id = session_id or datetime.now().strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:6]
        self.start_time = datetime.now()
        self.events: list[dict] = []
        self._ensure_dirs()

    def _ensure_dirs(self):
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
        HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)

    @property
    def log_path(self) -> Path:
        return SESSIONS_DIR / f"{self.session_id}.json"

    def log_error(self, error_type: str, error_message: str, command: str, working_dir: str):
        self.events.append({
            "type": "error",
            "timestamp": datetime.now().isoformat(),
            "error_type": error_type,
            "error_message": error_message,
            "command": command,
            "working_directory": working_dir,
        })
        self._save()

    def log_diagnosis(self, fault_category: str, confidence: float, root_cause: str,
                      affected_files: list[str], steps: int,
                      input_tokens: int = 0, output_tokens: int = 0):
        self.events.append({
            "type": "diagnosis",
            "timestamp": datetime.now().isoformat(),
            "fault_category": fault_category,
            "confidence": confidence,
            "root_cause": root_cause,
            "affected_files": affected_files,
            "investigation_steps": steps,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
        })
        self._save()

    def log_repair(self, files_patched: list[str], verified: Optional[bool], explanation: str):
        event = {
            "type": "repair",
            "timestamp": datetime.now().isoformat(),
            "files_patched": files_patched,
            "verified": verified,
            "explanation": explanation,
        }
        self.events.append(event)
        self._save()
        self._append_history(event)

    def log_skipped(self, stage: str):
        self.events.append({
            "type": "skipped",
            "timestamp": datetime.now().isoformat(),
            "stage": stage,
        })
        self._save()

    def _save(self):
        data = {
            "session_id": self.session_id,
            "start_time": self.start_time.isoformat(),
            "events": self.events,
        }
        with open(self.log_path, "w") as f:
            json.dump(data, f, indent=2)

    def _append_history(self, repair_event: dict):
        """Append to the global repair history."""
        history = []
        if HISTORY_PATH.exists():
            try:
                history = json.loads(HISTORY_PATH.read_text())
            except (json.JSONDecodeError, OSError):
                pass

        repair_event["session_id"] = self.session_id
        history.append(repair_event)

        with open(HISTORY_PATH, "w") as f:
            json.dump(history, f, indent=2)

    @staticmethod
    def list_sessions() -> list[dict]:
        """List all past sessions with summary info."""
        sessions = []
        if not SESSIONS_DIR.exists():
            return sessions
        for path in sorted(SESSIONS_DIR.glob("*.json"), reverse=True):
            try:
                data = json.loads(path.read_text())
                errors = sum(1 for e in data.get("events", []) if e["type"] == "error")
                repairs = sum(1 for e in data.get("events", []) if e["type"] == "repair")
                sessions.append({
                    "session_id": data["session_id"],
                    "start_time": data["start_time"],
                    "errors": errors,
                    "repairs": repairs,
                    "path": str(path),
                })
            except (json.JSONDecodeError, KeyError):
                continue
        return sessions

    @staticmethod
    def load_session(session_id: str) -> Optional[dict]:
        """Load a specific session log."""
        path = SESSIONS_DIR / f"{session_id}.json"
        if path.exists():
            return json.loads(path.read_text())
        # Try partial match
        for p in SESSIONS_DIR.glob(f"{session_id}*.json"):
            return json.loads(p.read_text())
        return None

    @staticmethod
    def load_history() -> list[dict]:
        """Load the global repair history."""
        if HISTORY_PATH.exists():
            try:
                return json.loads(HISTORY_PATH.read_text())
            except (json.JSONDecodeError, OSError):
                pass
        return []
