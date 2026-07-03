# Compatibility shim — redirects to the unified settings module.
# All heal internals that import from agentblocks.heal.config.settings
# get the same classes that power the merged AppSettings.
from agentblocks.config.settings import (  # noqa: F401
    AB_DIR as HEALIX_DIR,
    HealSettings as AppSettings,
    MonitorSettings,
    DiagnosticianSettings,
    RepairSettings,
)

# Keep these path constants for any code that references them directly
from agentblocks.config.settings import AB_DIR, CONFIG_PATH, PID_PATH  # noqa: F401
