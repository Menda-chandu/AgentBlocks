from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, FileResponse
from typing import Dict, Any
from pathlib import Path
import yaml
import tempfile

from agentblocks.engine.registry import registry
from agentblocks.engine.executor import WorkflowExecutor
from agentblocks.engine.logger import ExecutionLogger
from agentblocks.engine.version_control import WorkflowVersionControl

app = FastAPI(title="AgentBlocks API")

registry.discover_builtin_nodes()
registry.discover_preset_agents()
custom_nodes_path = Path.home() / ".agentblocks" / "nodes"
if custom_nodes_path.exists():
    registry.discover_custom_nodes(custom_nodes_path)
# UI-built custom agents — discovered at module load and again on POST /api/agents
from agentblocks.agents.custom.loader import discover_custom_agents
discover_custom_agents(registry)

FRONTEND_DIR = Path(__file__).parent.parent / "frontend"
VISUAL_EDITOR = FRONTEND_DIR / "editor.html"
VISUAL_EDITOR_LEGACY = FRONTEND_DIR / "editor-legacy.html"


# --- Per-node category, example snippets, and "common next" suggestions ---
#
# Drives the new visual editor's palette, inspector docs tab, and
# discoverability hints. Custom plugins fall back to "data" category and
# get no example/common_next entries (they show description only).

NODE_CATEGORIES = {
    "http_request": "network",
    "web_scraper": "network",
    "llm_call": "ai",
    "self_heal": "ai",
    # Preset agents
    "researcher": "ai",
    "summarizer": "ai",
    "extractor": "ai",
    "coder": "ai",
    "conditional": "flow",
    "switch": "flow",
    "loop": "flow",
    "delay": "flow",
    "file_io": "system",
    "shell_command": "system",
    "env_var": "system",
}

NODE_EXAMPLES = {
    "http_request": (
        "- id: fetch\n"
        "  type: http_request\n"
        "  config:\n"
        "    url: \"https://api.github.com/users/torvalds\"\n"
        "    method: GET"
    ),
    "llm_call": (
        "- id: think\n"
        "  type: llm_call\n"
        "  config:\n"
        "    provider: groq\n"
        "    system_prompt: \"Be concise.\"\n"
        "    prompt: \"Summarize: {{fetch.data}}\""
    ),
    "transform": (
        "- id: extract\n"
        "  type: transform\n"
        "  config:\n"
        "    operation: extract\n"
        "    fields: [\"data.name\", \"data.followers\"]\n"
        "  inputs:\n"
        "    - from: fetch.data"
    ),
    "file_io": (
        "- id: save\n"
        "  type: file_io\n"
        "  config:\n"
        "    operation: write\n"
        "    path: \"./out.json\"\n"
        "  inputs:\n"
        "    - from: fetch.data"
    ),
    "conditional": (
        "- id: check\n"
        "  type: conditional\n"
        "  config:\n"
        "    condition_type: greater_than\n"
        "    field: data.followers\n"
        "    value: 1000\n"
        "  inputs:\n"
        "    - from: fetch.data"
    ),
    "switch": (
        "- id: route\n"
        "  type: switch\n"
        "  config:\n"
        "    field: status_code\n"
        "    cases:\n"
        "      \"200\": ok\n"
        "      \"404\": not_found\n"
        "    default: error"
    ),
    "loop": (
        "- id: counter\n"
        "  type: loop\n"
        "  config:\n"
        "    loop_type: range\n"
        "    start: 1\n"
        "    end: 4"
    ),
    "template": (
        "- id: report\n"
        "  type: template\n"
        "  config:\n"
        "    template: \"{{ data.name }} has {{ data.followers }} followers\"\n"
        "  inputs:\n"
        "    - from: fetch.data"
    ),
    "shell_command": (
        "- id: run\n"
        "  type: shell_command\n"
        "  config:\n"
        "    command: \"uname -a\"\n"
        "    timeout: 10"
    ),
    "self_heal": (
        "- id: heal_if_failed\n"
        "  type: self_heal\n"
        "  config:\n"
        "    auto_accept: true\n"
        "    language_hint: python\n"
        "  inputs:\n"
        "    - from: run.stdout\n"
        "    - from: run.stderr\n"
        "    - from: run.exit_code"
    ),
    "regex": (
        "- id: extract_emails\n"
        "  type: regex\n"
        "  config:\n"
        "    operation: find_all\n"
        "    pattern: \"[\\\\w.+-]+@[\\\\w-]+\\\\.[\\\\w.]+\""
    ),
    "csv_processor": (
        "- id: parse\n"
        "  type: csv_processor\n"
        "  config:\n"
        "    operation: parse\n"
        "    delimiter: \",\""
    ),
    "json_path": (
        "- id: get_name\n"
        "  type: json_path\n"
        "  config:\n"
        "    path: data.users[0].name"
    ),
    "text_processor": (
        "- id: count\n"
        "  type: text_processor\n"
        "  config:\n"
        "    operation: word_count"
    ),
    "hash": (
        "- id: fp\n"
        "  type: hash\n"
        "  config:\n"
        "    algorithm: sha256"
    ),
    "base64": (
        "- id: encode\n"
        "  type: base64\n"
        "  config:\n"
        "    operation: encode"
    ),
    "web_scraper": (
        "- id: scrape\n"
        "  type: web_scraper\n"
        "  config:\n"
        "    url: \"https://example.com\"\n"
        "    extract: text"
    ),
    "env_var": (
        "- id: key\n"
        "  type: env_var\n"
        "  config:\n"
        "    name: API_KEY"
    ),
    "delay": (
        "- id: wait\n"
        "  type: delay\n"
        "  config:\n"
        "    seconds: 2"
    ),
    "timestamp": (
        "- id: now\n"
        "  type: timestamp\n"
        "  config:\n"
        "    operation: now"
    ),
    "math": (
        "- id: avg\n"
        "  type: math\n"
        "  config:\n"
        "    operation: avg"
    ),
    "aggregate": (
        "- id: sort_users\n"
        "  type: aggregate\n"
        "  config:\n"
        "    operation: sort\n"
        "    key: age\n"
        "    reverse: true"
    ),
    # Preset agents
    "researcher": (
        "- id: research\n"
        "  type: researcher\n"
        "  config:\n"
        "    task: \"Investigate how authentication is handled in this codebase.\"\n"
        "    working_dir: \".\"\n"
        "    max_iterations: 12"
    ),
    "summarizer": (
        "- id: summarize\n"
        "  type: summarizer\n"
        "  config:\n"
        "    task: \"Summarize the document below.\"\n"
        "    context: \"{{fetch.data}}\""
    ),
    "extractor": (
        "- id: extract_company\n"
        "  type: extractor\n"
        "  config:\n"
        "    task: |\n"
        "      Extract company info from this text. Schema:\n"
        "        name: string\n"
        "        founded: integer\n"
        "        ceo: string\n"
        "    context: \"{{fetch.data}}\""
    ),
    "coder": (
        "- id: fix_typo\n"
        "  type: coder\n"
        "  config:\n"
        "    task: \"Find any typos in agentblocks/engine/executor.py and fix them.\"\n"
        "    working_dir: \".\"\n"
        "    max_iterations: 20"
    ),
}

NODE_COMMON_NEXT = {
    "http_request": ["transform", "conditional", "json_path", "file_io"],
    "web_scraper": ["text_processor", "regex", "file_io"],
    "llm_call": ["transform", "file_io", "template"],
    "transform": ["conditional", "template", "file_io"],
    "regex": ["transform", "hash", "file_io"],
    "csv_processor": ["transform", "file_io"],
    "json_path": ["transform", "conditional"],
    "text_processor": ["hash", "template", "file_io"],
    "hash": ["base64", "file_io"],
    "base64": ["file_io", "shell_command"],
    "template": ["file_io", "shell_command"],
    "timestamp": ["template", "math"],
    "math": ["template", "file_io"],
    "aggregate": ["transform", "file_io"],
    "conditional": ["transform", "shell_command", "file_io"],
    "switch": ["transform", "shell_command", "template"],
    "loop": ["http_request", "transform", "shell_command"],
    "delay": ["http_request", "shell_command"],
    "file_io": ["transform", "shell_command"],
    "shell_command": ["self_heal", "template", "file_io"],
    "env_var": ["http_request", "shell_command"],
    "self_heal": ["template", "shell_command"],
    # Preset agents
    "researcher": ["summarizer", "template", "file_io"],
    "summarizer": ["template", "file_io", "shell_command"],
    "extractor": ["transform", "template", "file_io"],
    "coder": ["shell_command", "self_heal", "template"],
}


def _node_category(node_type: str) -> str:
    return NODE_CATEGORIES.get(node_type, "data")


# --- Visual editor served directly ---

@app.get("/visual")
async def visual_editor():
    if not VISUAL_EDITOR.exists():
        raise HTTPException(status_code=404, detail="Visual editor not found")
    return HTMLResponse(content=VISUAL_EDITOR.read_text())


@app.get("/visual-legacy")
async def visual_editor_legacy():
    """The previous visual editor — kept temporarily for users who want
    the old workflow. Will be removed after the new editor stabilizes."""
    if not VISUAL_EDITOR_LEGACY.exists():
        raise HTTPException(status_code=404, detail="Legacy visual editor not found")
    return HTMLResponse(content=VISUAL_EDITOR_LEGACY.read_text())


# --- API routes (must be before catch-all) ---

@app.get("/api/nodes")
async def get_nodes():
    nodes = []
    for node_type in sorted(registry.list_nodes()):
        cls = registry.get(node_type)
        schema = cls.get_schema()
        nodes.append({
            "type": node_type,
            "description": schema.get("description", ""),
            "schema": schema,
            "category": _node_category(node_type),
            "example": NODE_EXAMPLES.get(node_type, ""),
            "common_next": NODE_COMMON_NEXT.get(node_type, []),
        })
    return nodes


@app.post("/api/validate")
async def validate_workflow(request: Dict[str, str]):
    try:
        workflow = yaml.safe_load(request.get("yaml_content", ""))
        if "workflow" not in workflow:
            raise HTTPException(status_code=400, detail="Missing 'workflow' key")
        for node in workflow["workflow"].get("nodes", []):
            if not node.get("type"):
                raise HTTPException(status_code=400, detail=f"Node {node.get('id')} missing 'type'")
            try:
                registry.get(node["type"])
            except ValueError:
                raise HTTPException(status_code=400, detail=f"Unknown node type: {node['type']}")
        return {"valid": True}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/execute")
async def execute_workflow(request: Dict[str, Any]):
    try:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write(request.get("yaml_content", ""))
            temp_path = Path(f.name)
        executor = WorkflowExecutor(temp_path)
        results = await executor.execute(workflow_inputs=request.get("inputs", {}))
        temp_path.unlink(missing_ok=True)
        return results
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/history")
async def get_history(limit: int = 20):
    return ExecutionLogger().get_execution_history(limit)


@app.get("/api/history/{execution_id}")
async def get_execution(execution_id: str):
    details = ExecutionLogger().get_execution_details(execution_id)
    if not details:
        raise HTTPException(status_code=404, detail="Not found")
    return details


@app.get("/api/templates")
async def get_templates():
    templates_dir = Path(__file__).parent.parent.parent / "templates"
    if not templates_dir.exists():
        return []
    result = []
    for f in sorted(templates_dir.glob("*.yaml")):
        with open(f) as fh:
            data = yaml.safe_load(fh)
        result.append({"name": f.stem, "description": data.get("workflow", {}).get("description", ""), "content": open(f).read()})
    return result


EXAMPLES_DIR = Path(__file__).parent.parent.parent.parent / "examples"
USER_WORKFLOWS_DIR = Path.home() / ".agentblocks" / "workflows"


@app.get("/api/examples")
async def get_examples():
    """List built-in example workflows (read-only)"""
    if not EXAMPLES_DIR.exists():
        return []
    result = []
    for f in sorted(EXAMPLES_DIR.glob("*.yaml")):
        with open(f) as fh:
            data = yaml.safe_load(fh)
        wf = data.get("workflow", {})
        result.append({"name": f.stem, "description": wf.get("description", ""), "content": open(f).read(), "editable": False})
    return result


@app.get("/api/workflows")
async def list_user_workflows():
    """List user-saved workflows"""
    USER_WORKFLOWS_DIR.mkdir(parents=True, exist_ok=True)
    result = []
    for f in sorted(USER_WORKFLOWS_DIR.glob("*.yaml")):
        with open(f) as fh:
            data = yaml.safe_load(fh)
        wf = data.get("workflow", {})
        result.append({"name": f.stem, "description": wf.get("description", ""), "content": open(f).read(), "editable": True})
    return result


@app.post("/api/workflows/{name}")
async def save_user_workflow(name: str, request: Dict[str, Any]):
    """Save a user workflow — also commits to the git-backed version history,
    matching the CLI `agentblocks save` behavior."""
    content = request.get("content", "")
    try:
        data = yaml.safe_load(content)
    except yaml.YAMLError as e:
        raise HTTPException(status_code=400, detail=f"Invalid YAML: {e}")
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="Workflow content must be a mapping")

    message = request.get("message") or f"Update {name} via web UI"
    vc = WorkflowVersionControl()
    saved = vc.save_workflow(name, data, message)
    return {"saved": saved, "name": name}


@app.delete("/api/workflows/{name}")
async def delete_user_workflow(name: str):
    """Delete a user workflow"""
    filepath = USER_WORKFLOWS_DIR / f"{name}.yaml"
    if filepath.exists():
        filepath.unlink()
        return {"deleted": True}
    raise HTTPException(status_code=404, detail="Workflow not found")


# --- Agents: tool catalog + custom-agent CRUD ---

@app.get("/api/tools")
async def get_tools():
    """List every tool the agentic loop can use. Drives the /agents builder."""
    from agentblocks.agents.tools.registry import list_tools
    return list_tools()


@app.get("/api/agents")
async def get_agents():
    """List every UI-built custom agent on disk."""
    from agentblocks.agents.custom.loader import list_custom_agents
    return list_custom_agents()


@app.post("/api/agents/{name}")
async def save_agent(name: str, request: Dict[str, Any]):
    """Persist a custom agent spec. Body is the full JSON spec.

    Triggers a registry refresh so the new node type is immediately
    available to /api/nodes, the visual editor, and any subsequent runs.
    """
    from agentblocks.agents.custom.loader import save_custom_agent, discover_custom_agents

    # `name` (URL) takes precedence — keeps the route and the file in sync.
    spec = dict(request)
    spec["node_type"] = name
    try:
        path = save_custom_agent(spec)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Re-import: drop any prior class with this node_type from the registry
    # (no public unregister API — overwrite via re-register on next discover).
    discover_custom_agents(registry)
    return {"saved": True, "name": name, "path": str(path)}


@app.delete("/api/agents/{name}")
async def delete_agent(name: str):
    """Delete a custom agent's spec file."""
    from agentblocks.agents.custom.loader import delete_custom_agent
    if delete_custom_agent(name):
        # Drop from in-memory registry too
        if name in registry._nodes:
            del registry._nodes[name]
        return {"deleted": True, "name": name}
    raise HTTPException(status_code=404, detail="Agent not found")


# --- Workflow Assist: LLM-powered "fix or edit my workflow" ---

@app.post("/api/workflow_assist")
async def workflow_assist(request: Dict[str, Any]):
    """Ask an LLM to edit / fix / generate a workflow YAML.

    Request body:
      - yaml          (str)  current workflow YAML (may be empty)
      - prompt        (str)  what the user wants changed
      - error         (str)  optional — error context from a failed run
      - provider      (str)  optional — ollama/openai/anthropic/groq
      - model         (str)  optional — model name
      - api_key       (str)  optional — per-call API key override

    Returns:
      - yaml           proposed workflow YAML (complete, not a diff)
      - explanation    short prose summary of changes
      - changed_nodes  list of node ids that were modified
      - model          which model produced the response
      - usage          {input_tokens, output_tokens}
    """
    from agentblocks.agents.workflow_assist import assist
    from agentblocks.config.settings import AppSettings

    yaml_in   = request.get("yaml", "") or ""
    prompt    = request.get("prompt", "") or ""
    error_ctx = request.get("error")
    provider  = request.get("provider")
    model     = request.get("model")
    api_key   = request.get("api_key")

    if not prompt.strip() and not error_ctx:
        raise HTTPException(
            status_code=400,
            detail="Either 'prompt' or 'error' is required.",
        )

    # Build the catalog from the live registry — same data the visual
    # editor's palette uses, so the LLM sees exactly what's available.
    catalog = []
    for node_type in sorted(registry.list_nodes()):
        cls = registry.get(node_type)
        schema = cls.get_schema()
        catalog.append({
            "type":        node_type,
            "description": schema.get("description", ""),
            "schema":      schema,
            "category":    NODE_CATEGORIES.get(node_type, "data"),
        })

    settings = AppSettings.load()
    try:
        result = await assist(
            current_yaml=yaml_in,
            request=prompt or "Fix the workflow based on the error context.",
            catalog=catalog,
            settings=settings,
            provider=provider,
            model=model,
            api_key=api_key,
            error=error_ctx,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        # Provider errors (no API key, network, etc.) — return 500 with a
        # meaningful message that the UI can show as the response.
        raise HTTPException(status_code=500, detail=f"Assist failed: {e}")

    return result


# --- Static frontend (catch-all, must be last) ---

@app.get("/{path:path}")
async def serve_frontend(path: str = ""):
    file_path = FRONTEND_DIR / path
    if path and file_path.is_file():
        return FileResponse(file_path)
    return FileResponse(FRONTEND_DIR / "index.html")
