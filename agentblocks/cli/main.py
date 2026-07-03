import click
import asyncio
from pathlib import Path
from agentblocks.engine.registry import registry
from agentblocks.engine.executor import WorkflowExecutor
import yaml
import json


@click.group()
def cli():
    """AgentBlocks - Create and execute agentic workflows from CLI"""
    # Discover nodes on startup
    registry.discover_builtin_nodes()
    registry.discover_preset_agents()

    # Discover custom Python-coded nodes if they exist
    custom_nodes_path = Path.home() / ".agentblocks" / "nodes"
    if custom_nodes_path.exists():
        registry.discover_custom_nodes(custom_nodes_path)

    # Discover UI-built custom agents (~/.agentblocks/agents/*.json)
    from agentblocks.agents.custom.loader import discover_custom_agents
    discover_custom_agents(registry)


@cli.command()
@click.argument("name")
def init(name):
    """Initialize a new workflow"""
    workflow_path = Path(f"{name}.yaml")
    
    if workflow_path.exists():
        click.echo(f"Error: {name}.yaml already exists")
        return
    
    template = {
        "workflow": {
            "name": name,
            "description": "A new workflow",
            "nodes": [
                {
                    "id": "example_node",
                    "type": "http_request",
                    "config": {
                        "url": "https://api.example.com/data",
                        "method": "GET"
                    },
                    "outputs": [
                        {"name": "data", "type": "any"}
                    ]
                }
            ],
            "edges": []
        }
    }
    
    with open(workflow_path, "w") as f:
        yaml.dump(template, f, default_flow_style=False, sort_keys=False)
    
    click.echo(f"Created workflow: {workflow_path}")
    click.echo(f"Edit the file and run: agentblocks run {name}.yaml")


@cli.command()
@click.argument("workflow_path", type=click.Path(exists=True))
@click.option("--output", "-o", help="Output file for results (JSON)")
@click.option("--parallel/--sequential", default=True, help="Enable parallel execution")
@click.option("--input", "-i", "input_pairs", multiple=True, help="Workflow input as key=value (repeatable)")
@click.option("--self-heal", "self_heal", is_flag=True, default=False,
              help="Invoke self-healing diagnostic+repair on node failure")
def run(workflow_path, output, parallel, input_pairs, self_heal):
    """Execute a workflow"""
    click.echo(f"Running workflow: {workflow_path}")
    click.echo(f"Execution mode: {'parallel' if parallel else 'sequential'}")
    if self_heal:
        click.echo("Self-heal: enabled")

    executor = WorkflowExecutor(Path(workflow_path), self_heal=self_heal)
    
    # Parse --input key=value pairs
    provided_inputs = {}
    for pair in input_pairs:
        if "=" not in pair:
            click.echo(f"✗ Invalid input format '{pair}', expected key=value", err=True)
            return
        key, value = pair.split("=", 1)
        provided_inputs[key] = value
    
    # Prompt for missing required inputs
    input_defs = executor.workflow_data.get("workflow", {}).get("inputs", [])
    for inp in input_defs:
        name = inp["name"]
        if name not in provided_inputs and "default" not in inp:
            desc = inp.get("description", name)
            type_hint = inp.get("type", "string")
            provided_inputs[name] = click.prompt(f"  {desc} ({type_hint})")
    
    try:
        results = asyncio.run(executor.execute(parallel=parallel, workflow_inputs=provided_inputs))
        
        click.echo("\n✓ Workflow completed successfully")
        click.echo("\nResults:")
        click.echo(json.dumps(results, indent=2))
        
        if output:
            with open(output, "w") as f:
                json.dump(results, f, indent=2)
            click.echo(f"\nResults saved to: {output}")
    
    except Exception as e:
        click.echo(f"\n✗ Workflow failed: {str(e)}", err=True)
        raise


@cli.command()
@click.argument("workflow_path", type=click.Path(exists=True))
def validate(workflow_path):
    """Validate a workflow file"""
    try:
        with open(workflow_path) as f:
            workflow = yaml.safe_load(f)
        
        # Basic validation
        if "workflow" not in workflow:
            click.echo("✗ Missing 'workflow' key", err=True)
            return
        
        wf = workflow["workflow"]
        
        if "nodes" not in wf:
            click.echo("✗ Missing 'nodes' in workflow", err=True)
            return
        
        # Validate node types
        for node in wf["nodes"]:
            node_type = node.get("type")
            if not node_type:
                click.echo(f"✗ Node {node.get('id')} missing 'type'", err=True)
                return
            
            try:
                registry.get(node_type)
            except ValueError:
                click.echo(f"✗ Unknown node type: {node_type}", err=True)
                return
        
        click.echo("✓ Workflow is valid")
    
    except Exception as e:
        click.echo(f"✗ Validation failed: {str(e)}", err=True)


@cli.command()
def list_nodes():
    """List all available node types"""
    nodes = registry.list_nodes()
    
    click.echo("Available node types:")
    for node_type in sorted(nodes):
        node_class = registry.get(node_type)
        schema = node_class.get_schema()
        description = schema.get("description", "No description")
        click.echo(f"  • {node_type}: {description}")


@cli.command()
@click.option("--port", "-p", default=8000, help="Port to run web interface on")
@click.option("--visual", is_flag=True, help="Open visual editor instead of dashboard")
@click.option("--no-browser", is_flag=True, default=False,
              help="Don't automatically open the default browser")
def web(port, visual, no_browser):
    """Start the web interface (auto-opens in your default browser)"""
    import threading
    import time
    import webbrowser
    import uvicorn
    from agentblocks.web.backend.app import app

    path = "/visual" if visual else "/"
    url = f"http://localhost:{port}{path}"

    if visual:
        click.echo(f"Starting visual editor — {url}")
    else:
        click.echo(f"Starting web interface — {url}")

    # Open the browser shortly after the server is up. We can't reliably hook
    # into uvicorn's startup event from here without restructuring, so we use
    # a small delay-based thread — same pattern Flask, Streamlit, and Jupyter use.
    if not no_browser:
        def _open():
            time.sleep(1.2)
            try:
                webbrowser.open_new_tab(url)
            except Exception:
                pass
        threading.Thread(target=_open, daemon=True).start()

    uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning")


@cli.command()
@click.argument("name")
def create_node(name):
    """Create a custom node template"""
    custom_nodes_path = Path.home() / ".agentblocks" / "nodes"
    custom_nodes_path.mkdir(parents=True, exist_ok=True)
    
    node_file = custom_nodes_path / f"{name}.py"
    
    if node_file.exists():
        click.echo(f"Error: {name}.py already exists")
        return
    
    template = '''from typing import Any, Dict
from agentblocks.engine.node import Node


class CustomNode(Node):
    """Custom node - describe what it does"""
    
    node_type = "{name}"
    
    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        # Your implementation here
        result = inputs.get("input_data", "")
        
        return {{
            "output": result
        }}
    
    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {{
            "type": "{name}",
            "description": "Custom node description",
            "config": {{}},
            "inputs": [
                {{"name": "input_data", "type": "string"}}
            ],
            "outputs": [
                {{"name": "output", "type": "string"}}
            ]
        }}
'''
    
    node_file.write_text(template.format(name=name))
    click.echo(f"Created custom node template: {node_file}")
    click.echo(f"Edit the file and restart agentblocks to use it")


@cli.command()
@click.option("--limit", "-n", default=10, help="Number of executions to show")
def history(limit):
    """Show execution history"""
    from agentblocks.engine.logger import ExecutionLogger
    
    logger = ExecutionLogger()
    executions = logger.get_execution_history(limit)
    
    if not executions:
        click.echo("No execution history found")
        return
    
    click.echo(f"Recent executions (last {len(executions)}):\n")
    
    for exec_info in executions:
        status_icon = "✓" if exec_info["status"] == "success" else "✗"
        click.echo(f"{status_icon} {exec_info['execution_id']} - {exec_info['workflow_name']}")
        click.echo(f"   Started: {exec_info['start_time']}")
        click.echo(f"   Status: {exec_info['status']} ({exec_info['node_count']} nodes)")
        click.echo()


@cli.command()
@click.argument("execution_id")
def logs(execution_id):
    """Show detailed logs for an execution"""
    from agentblocks.engine.logger import ExecutionLogger
    
    logger = ExecutionLogger()
    details = logger.get_execution_details(execution_id)
    
    if not details:
        click.echo(f"Execution {execution_id} not found", err=True)
        return
    
    click.echo(f"Execution: {details['execution_id']}")
    click.echo(f"Workflow: {details['workflow_name']}")
    click.echo(f"Status: {details['status']}")
    click.echo(f"Started: {details['start_time']}")
    click.echo(f"Ended: {details['end_time']}")
    click.echo()
    
    click.echo("Node Execution:")
    for node in details["nodes"]:
        status_icon = "✓" if node["status"] == "success" else "✗"
        click.echo(f"  {status_icon} {node['node_id']} ({node['node_type']})")
        click.echo(f"     Status: {node['status']}")
        if node.get("error"):
            click.echo(f"     Error: {node['error']}")
    
    if details.get("errors"):
        click.echo("\nErrors:")
        for error in details["errors"]:
            click.echo(f"  • {error['error']}")


@cli.command()
@click.argument("name")
@click.argument("workflow_path", type=click.Path(exists=True))
@click.argument("cron_expression")
@click.option("--parallel/--sequential", default=True, help="Execution mode")
def schedule(name, workflow_path, cron_expression, parallel):
    """Schedule a workflow to run on a cron schedule
    
    Examples:
      agentblocks schedule daily-report workflow.yaml "0 9 * * *"
      agentblocks schedule hourly-sync workflow.yaml "0 * * * *"
    """
    from agentblocks.engine.scheduler import WorkflowScheduler
    
    scheduler = WorkflowScheduler()
    
    try:
        schedule_info = scheduler.add_schedule(
            name=name,
            workflow_path=workflow_path,
            cron_expression=cron_expression,
            parallel=parallel
        )
        
        click.echo(f"✓ Schedule created: {name}")
        click.echo(f"  Workflow: {workflow_path}")
        click.echo(f"  Cron: {cron_expression}")
        click.echo(f"  Next run: {schedule_info['next_run']}")
    
    except Exception as e:
        click.echo(f"✗ Failed to create schedule: {str(e)}", err=True)


@cli.command()
def schedules():
    """List all scheduled workflows"""
    from agentblocks.engine.scheduler import WorkflowScheduler
    
    scheduler = WorkflowScheduler()
    schedules_list = scheduler.list_schedules()
    
    if not schedules_list:
        click.echo("No schedules found")
        return
    
    click.echo(f"Scheduled workflows ({len(schedules_list)}):\n")
    
    for sched in schedules_list:
        status = "✓ enabled" if sched.get("enabled", True) else "✗ disabled"
        click.echo(f"{status} {sched['name']}")
        click.echo(f"   Workflow: {sched['workflow_path']}")
        click.echo(f"   Cron: {sched['cron_expression']}")
        click.echo(f"   Next run: {sched.get('next_run', 'N/A')}")
        click.echo(f"   Last run: {sched.get('last_run', 'Never')}")
        click.echo(f"   Run count: {sched.get('run_count', 0)}")
        click.echo()


@cli.command()
@click.argument("name")
def unschedule(name):
    """Remove a scheduled workflow"""
    from agentblocks.engine.scheduler import WorkflowScheduler
    
    scheduler = WorkflowScheduler()
    
    if scheduler.remove_schedule(name):
        click.echo(f"✓ Schedule removed: {name}")
    else:
        click.echo(f"✗ Schedule not found: {name}", err=True)


@cli.command()
def run_scheduler():
    """Start the workflow scheduler daemon"""
    from agentblocks.engine.scheduler import WorkflowScheduler
    
    scheduler = WorkflowScheduler()
    
    try:
        asyncio.run(scheduler.run())
    except KeyboardInterrupt:
        scheduler.stop()
        click.echo("\n👋 Scheduler stopped")


@cli.command()
@click.argument("workflow_name")
@click.option("--limit", "-n", default=10, help="Number of versions to show")
def versions(workflow_name, limit):
    """Show version history for a workflow"""
    from agentblocks.engine.version_control import WorkflowVersionControl
    
    vc = WorkflowVersionControl()
    history = vc.get_workflow_history(workflow_name, limit)
    
    if not history:
        click.echo(f"No version history found for: {workflow_name}")
        return
    
    click.echo(f"Version history for {workflow_name}:\n")
    
    for version in history:
        click.echo(f"commit {version['commit'][:7]}")
        click.echo(f"Author: {version['author']} <{version['email']}>")
        click.echo(f"Date:   {version['date']}")
        click.echo(f"\n    {version['message']}\n")


@cli.command()
@click.argument("workflow_name")
@click.argument("commit")
@click.option("--to", "target_path", type=click.Path(),
              help="Local file to write the restored content to "
                   "(default: ./<name>.yaml if it exists)")
def restore(workflow_name, commit, target_path):
    """Restore a workflow to a specific version.

    Creates a new commit in the version history with the old content, then
    syncs that content into your working-directory file so the local copy
    matches the repo.
    """
    from agentblocks.engine.version_control import WorkflowVersionControl

    vc = WorkflowVersionControl()

    if not vc.restore_version(workflow_name, commit):
        click.echo(f"✗ Failed to restore {workflow_name}", err=True)
        return

    repo_file = Path.home() / ".agentblocks" / "workflows" / f"{workflow_name}.yaml"
    if target_path is None:
        cwd_candidate = Path(f"{workflow_name}.yaml")
        if cwd_candidate.exists():
            target_path = str(cwd_candidate)

    if target_path:
        Path(target_path).write_text(repo_file.read_text())
        click.echo(f"✓ Restored {workflow_name} to version {commit[:7]}")
        click.echo(f"  Synced to: {target_path}")
    else:
        click.echo(f"✓ Restored in repo only (no local file matched)")
        click.echo(f"  Repo path: {repo_file}")


@cli.command()
@click.argument("workflow_path", type=click.Path(exists=True))
@click.option("--message", "-m", help="Commit message")
def save(workflow_path, message):
    """Save a workflow to version control"""
    from agentblocks.engine.version_control import WorkflowVersionControl
    
    workflow_path = Path(workflow_path)
    
    with open(workflow_path) as f:
        workflow_data = yaml.safe_load(f)
    
    vc = WorkflowVersionControl()
    workflow_name = workflow_path.stem
    
    if vc.save_workflow(workflow_name, workflow_data, message):
        click.echo(f"✓ Saved {workflow_name} to version control")
    else:
        click.echo(f"✗ Failed to save {workflow_name}", err=True)


@cli.command()
@click.option("--days", "-d", default=7, help="Number of days to analyze")
def metrics(days):
    """Show workflow execution metrics and statistics"""
    from agentblocks.engine.metrics import MetricsCollector
    
    collector = MetricsCollector()
    stats = collector.get_execution_stats(days)
    
    click.echo(f"📊 Metrics for last {days} days\n")
    
    # Overall stats
    click.echo("Overall Statistics:")
    click.echo(f"  Total executions: {stats['total_executions']}")
    click.echo(f"  Successful: {stats['successful']} ({stats['success_rate']:.1f}%)")
    click.echo(f"  Failed: {stats['failed']}")
    click.echo(f"  Avg duration: {stats['avg_duration_seconds']:.2f}s")
    click.echo()
    
    # Workflow performance
    if stats['workflows']:
        click.echo("Top Workflows:")
        wf_perf = collector.get_workflow_performance()
        for wf in wf_perf[:5]:
            click.echo(f"  • {wf['workflow']}")
            click.echo(f"    Executions: {wf['executions']}, Success: {wf['success_rate']:.1f}%, Avg: {wf['avg_duration']:.2f}s")
        click.echo()
    
    # Node performance
    if stats['nodes']:
        click.echo("Node Performance:")
        node_perf = collector.get_node_performance()
        for node in node_perf:
            click.echo(f"  • {node['node_type']}")
            click.echo(f"    Executions: {node['executions']}, Success: {node['success_rate']:.1f}%, Avg: {node['avg_duration']:.2f}s")
        click.echo()
    
    # Recent errors
    errors = collector.get_error_summary(days)
    if errors:
        click.echo(f"Recent Errors ({len(errors)}):")
        for error in errors[:5]:
            click.echo(f"  • {error['workflow']} / {error['node']}")
            click.echo(f"    {error['error'][:80]}...")
        click.echo()


@cli.command()
def templates():
    """List available workflow templates"""
    from pathlib import Path
    
    templates_dir = Path(__file__).parent.parent / "templates"
    
    if not templates_dir.exists():
        click.echo("No templates found")
        return
    
    templates_list = list(templates_dir.glob("*.yaml"))
    
    if not templates_list:
        click.echo("No templates found")
        return
    
    click.echo(f"Available templates ({len(templates_list)}):\n")
    
    for template_file in sorted(templates_list):
        with open(template_file) as f:
            template_data = yaml.safe_load(f)
        
        workflow = template_data.get("workflow", {})
        name = workflow.get("name", template_file.stem)
        description = workflow.get("description", "No description")
        
        click.echo(f"  • {template_file.stem}")
        click.echo(f"    {description}")
        click.echo()


@cli.command()
@click.argument("template_name")
@click.argument("output_name")
def use_template(template_name, output_name):
    """Create a workflow from a template"""
    from pathlib import Path
    import shutil
    
    templates_dir = Path(__file__).parent.parent / "templates"
    template_file = templates_dir / f"{template_name}.yaml"
    
    if not template_file.exists():
        click.echo(f"✗ Template not found: {template_name}", err=True)
        click.echo("\nAvailable templates:")
        for t in templates_dir.glob("*.yaml"):
            click.echo(f"  • {t.stem}")
        return
    
    output_file = Path(f"{output_name}.yaml")
    
    if output_file.exists():
        click.echo(f"✗ File already exists: {output_file}", err=True)
        return
    
    shutil.copy(template_file, output_file)
    click.echo(f"✓ Created workflow from template: {output_file}")
    click.echo(f"\nEdit the file and run:")
    click.echo(f"  agentblocks run {output_file}")


# Register the heal subcommand group
from agentblocks.cli.heal_commands import heal  # noqa: E402
cli.add_command(heal)


if __name__ == "__main__":
    cli()
