from agentblocks.agents.core.agentic_loop import AgenticLoop
from agentblocks.agents.core.json_parser import parse_json_response
from agentblocks.heal.models.diagnosis_report import DiagnosisReport
from agentblocks.heal.models.error_context import ErrorContext
from agentblocks.heal.prompts.diagnostician_system import get_diagnostician_prompt
from agentblocks.agents.providers.base import LLMProvider
from agentblocks.agents.tools.command_runner import CommandRunnerTool
from agentblocks.agents.tools.dependency_checker import DependencyCheckerTool
from agentblocks.agents.tools.directory_explorer import DirectoryExplorerTool
from agentblocks.agents.tools.file_reader import FileReaderTool
from agentblocks.agents.tools.git_inspector import GitInspectorTool
from agentblocks.agents.tools.grep_search import GrepSearchTool

_DIAG_FALLBACK = {
    "fault_category": "Unknown",
    "confidence": 0.0,
    "error_summary": "",
    "root_cause": "Could not determine root cause.",
    "repair_strategy": "Manual investigation needed.",
}


class DiagnosticianAgent:
    """Investigates errors using a ReAct agentic loop with read-only tools."""

    def __init__(self, provider: LLMProvider, working_dir: str, on_tool_call=None, max_steps=15,
                 language: str | None = None):
        tools = [
            FileReaderTool(working_dir),
            DirectoryExplorerTool(working_dir),
            GrepSearchTool(working_dir),
            CommandRunnerTool(working_dir),
            GitInspectorTool(working_dir),
            DependencyCheckerTool(working_dir),
        ]
        self.loop = AgenticLoop(
            provider=provider,
            tools=tools,
            system_prompt=get_diagnostician_prompt(language),
            on_tool_call=on_tool_call,
            max_iterations=max_steps,
        )

    async def diagnose(self, error_ctx: ErrorContext) -> DiagnosisReport:
        message = (
            f"Language: {error_ctx.detected_language or 'unknown'}\n"
            f"Error occurred while running: {error_ctx.command}\n"
            f"Working directory: {error_ctx.working_directory}\n"
            f"Error type: {error_ctx.error_type}\n"
            f"Error message: {error_ctx.error_message}\n\n"
            f"Traceback:\n{error_ctx.traceback or 'N/A'}\n\n"
            f"Recent terminal output:\n{error_ctx.stderr_output[-1500:]}"
        )
        if error_ctx.terminal_output_buffer:
            message += f"\n\nAdditional context:\n{error_ctx.terminal_output_buffer}"

        result = await self.loop.run(message)
        data = parse_json_response(result["response"], _DIAG_FALLBACK)

        return DiagnosisReport(
            fault_category=data.get("fault_category", "Unknown"),
            confidence=data.get("confidence", 0.0),
            error_summary=data.get("error_summary", ""),
            root_cause=data.get("root_cause", ""),
            repair_strategy=data.get("repair_strategy", ""),
            affected_files=data.get("affected_files", []),
            affected_lines=data.get("affected_lines", {}),
            evidence=data.get("evidence", []),
            investigation_steps=result["iterations"],
            error_context=error_ctx,
        )
