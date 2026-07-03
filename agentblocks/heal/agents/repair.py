from agentblocks.agents.core.agentic_loop import AgenticLoop
from agentblocks.agents.core.json_parser import parse_json_response
from agentblocks.heal.models.diagnosis_report import DiagnosisReport
from agentblocks.heal.models.repair_plan import FilePatch, RepairPlan
from agentblocks.heal.prompts.repair_system import REPAIR_SYSTEM_PROMPT
from agentblocks.agents.providers.base import LLMProvider
from agentblocks.agents.tools.file_reader import FileReaderTool
from agentblocks.agents.tools.grep_search import GrepSearchTool

_REPAIR_FALLBACK = {"patches": [], "explanation": "", "verification_command": ""}


class RepairAgent:
    """Generates minimal code fixes based on a DiagnosisReport.

    Only has read-only tools — it generates a RepairPlan but does NOT
    apply patches. The orchestrator handles permission + application.
    """

    def __init__(self, provider: LLMProvider, working_dir: str, on_tool_call=None):
        tools = [
            FileReaderTool(working_dir),
            GrepSearchTool(working_dir),
        ]
        self.loop = AgenticLoop(
            provider=provider,
            tools=tools,
            system_prompt=REPAIR_SYSTEM_PROMPT,
            on_tool_call=on_tool_call,
            max_iterations=10,
        )
        self.working_dir = working_dir

    async def generate_repair(self, report: DiagnosisReport, user_hint: str = "") -> RepairPlan:
        message = (
            f"Diagnosis Report:\n"
            f"  Fault: {report.fault_category}\n"
            f"  Summary: {report.error_summary}\n"
            f"  Root Cause: {report.root_cause}\n"
            f"  Affected Files: {', '.join(report.affected_files)}\n"
            f"  Affected Lines: {report.affected_lines}\n"
            f"  Repair Strategy: {report.repair_strategy}\n\n"
            f"Original error: {report.error_context.error_type}: {report.error_context.error_message}\n"
            f"Command that failed: {report.error_context.command}"
        )
        if user_hint:
            message += (
                f"\n\nUSER-SPECIFIED FIX (mandatory — overrides all other rules):\n"
                f"{user_hint}\n\n"
                f"Implement this exactly as described. Do not reinterpret, optimize, or simplify it."
            )

        result = await self.loop.run(message)
        data = parse_json_response(result["response"], _REPAIR_FALLBACK)

        patches = []
        for p in data.get("patches", []):
            patches.append(
                FilePatch(
                    filepath=p["filepath"],
                    original_content=p["old_content"],
                    patched_content=p["new_content"],
                    diff_text="",
                    description=p.get("description", ""),
                )
            )

        return RepairPlan(
            patches=patches,
            explanation=data.get("explanation", ""),
            verification_command=data.get("verification_command", report.error_context.command),
        )
