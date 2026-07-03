import os
import shutil

from agentblocks.agents.tools.base import BaseTool


class FilePatcherTool(BaseTool):
    """Apply a code modification. ONLY available to Repair Agent, after user approval."""

    name = "patch_file"
    description = (
        "Modify a file by replacing specific content. Provide the file path, "
        "the exact text to find (old_content), and the replacement (new_content). "
        "A backup is created before modifying."
    )
    parameters = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Path to the file to modify"},
            "old_content": {"type": "string", "description": "Exact text to find and replace"},
            "new_content": {"type": "string", "description": "Replacement text"},
        },
        "required": ["path", "old_content", "new_content"],
    }

    def __init__(self, allowed_directory: str):
        self.allowed_directory = os.path.abspath(allowed_directory)

    async def execute(self, params: dict) -> str:
        path = os.path.abspath(os.path.join(self.allowed_directory, params["path"]))

        if not path.startswith(self.allowed_directory):
            return "Access denied: outside allowed directory."
        if not os.path.exists(path):
            return f"File not found: {params['path']}"

        # Backup
        shutil.copy2(path, path + ".healix.bak")

        with open(path, "r") as f:
            content = f.read()

        if params["old_content"] not in content:
            return f"Error: could not find the specified text in {params['path']}. No changes made."

        new_content = content.replace(params["old_content"], params["new_content"], 1)
        with open(path, "w") as f:
            f.write(new_content)

        return f"Successfully patched {params['path']}. Backup at {params['path']}.healix.bak"
