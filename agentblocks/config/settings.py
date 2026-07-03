from pathlib import Path
from typing import Literal, Optional

import yaml
from pydantic import BaseModel, Field

AB_DIR = Path.home() / ".agentblocks"
CONFIG_PATH = AB_DIR / "config.yaml"
PID_PATH = AB_DIR / "session.pid"


class MonitorSettings(BaseModel):
    auto_detect: bool = True
    sensitivity: Literal["high", "medium", "low"] = "medium"


class DiagnosticianSettings(BaseModel):
    max_investigation_steps: int = 15
    default_access_scope: Literal["cwd", "recursive", "ask"] = "recursive"
    show_investigation_live: bool = True


class RepairSettings(BaseModel):
    max_retry_attempts: int = 2
    auto_verify: bool = True
    create_backups: bool = True


class HealSettings(BaseModel):
    """All heal-subsystem LLM and agent settings."""
    provider: Literal["ollama", "groq", "openai", "anthropic"] = "ollama"
    model: str = "llama3.1:8b"
    timeout: int = 120

    ollama_base_url: str = "http://localhost:11434"
    groq_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    anthropic_api_key: Optional[str] = None

    monitor: MonitorSettings = Field(default_factory=MonitorSettings)
    diagnostician: DiagnosticianSettings = Field(default_factory=DiagnosticianSettings)
    repair: RepairSettings = Field(default_factory=RepairSettings)


class AppSettings(BaseModel):
    """Unified settings for AgentBlocks + Heal subsystem."""
    # Workflow engine paths
    log_dir: str = str(AB_DIR / "logs")
    workflows_dir: str = str(AB_DIR / "workflows")
    nodes_dir: str = str(AB_DIR / "nodes")
    schedules_dir: str = str(AB_DIR / "schedules")

    # Self-heal subsystem settings
    heal: HealSettings = Field(default_factory=HealSettings)

    @classmethod
    def load(cls) -> "AppSettings":
        if CONFIG_PATH.exists():
            with open(CONFIG_PATH) as f:
                data = yaml.safe_load(f) or {}
            return cls(**data)
        cls._migrate_from_healix()
        return cls()

    def save(self):
        AB_DIR.mkdir(parents=True, exist_ok=True)
        with open(CONFIG_PATH, "w") as f:
            yaml.dump(self.model_dump(exclude_none=True), f, default_flow_style=False)

    @classmethod
    def _migrate_from_healix(cls) -> bool:
        """Migrate an existing ~/.healix/config.yaml into ~/.agentblocks/config.yaml.
        Returns True if migration occurred."""
        old_path = Path.home() / ".healix" / "config.yaml"
        if not old_path.exists() or CONFIG_PATH.exists():
            return False
        try:
            with open(old_path) as f:
                old = yaml.safe_load(f) or {}
            settings = cls()
            heal_data = {}
            for key in ("provider", "model", "timeout", "ollama_base_url",
                        "groq_api_key", "openai_api_key", "anthropic_api_key",
                        "monitor", "diagnostician", "repair"):
                if key in old:
                    heal_data[key] = old[key]
            if heal_data:
                settings.heal = HealSettings(**{**settings.heal.model_dump(), **heal_data})
            settings.save()
            return True
        except Exception:
            return False
