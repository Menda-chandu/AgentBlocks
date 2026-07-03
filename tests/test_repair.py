"""Tests for the Repair agent (mocked LLM)."""

import json
import pytest

from agentblocks.heal.agents.repair import RepairAgent
from agentblocks.heal.models.diagnosis_report import DiagnosisReport
from agentblocks.heal.models.error_context import ErrorContext


class MockProvider:
    def __init__(self, responses):
        self._responses = iter(responses)
        from agentblocks.agents.providers.base import TokenUsage
        self.total_usage = TokenUsage()

    async def chat(self, system, messages, tools=None, temperature=0.1):
        return next(self._responses)

    def extract_tool_calls(self, response):
        return [c for c in response["content"] if c["type"] == "tool_use"]

    def extract_text(self, response):
        return "\n".join(c["text"] for c in response["content"] if c["type"] == "text")

    def format_tool_results(self, results):
        return {"role": "tool", "content": results}


class TestRepairAgent:
    def _make_report(self):
        return DiagnosisReport(
            fault_category="Schema Drift",
            confidence=0.95,
            error_summary="Column mismatch",
            root_cause="CSV uses temp_celsius, code uses temperature",
            repair_strategy="Change column name",
            affected_files=["pipeline.py"],
            affected_lines={"pipeline.py": [7]},
            error_context=ErrorContext(
                command="python pipeline.py", exit_code=1,
                error_type="KeyError", error_message="'temperature'",
                working_directory="/tmp/test",
            ),
        )

    @pytest.mark.asyncio
    async def test_generates_patch(self):
        repair_json = json.dumps({
            "patches": [{
                "filepath": "pipeline.py",
                "old_content": "df['temp_celsius']",
                "new_content": "df['temp_celsius']",
                "description": "Fix column name",
            }],
            "explanation": "Changed column reference to match CSV",
            "verification_command": "python pipeline.py",
        })
        provider = MockProvider([{"content": [{"type": "text", "text": repair_json}]}])
        agent = RepairAgent(provider=provider, working_dir="/tmp/test")
        plan = await agent.generate_repair(self._make_report())

        assert len(plan.patches) == 1
        assert plan.patches[0].filepath == "pipeline.py"
        assert plan.verification_command == "python pipeline.py"

    @pytest.mark.asyncio
    async def test_empty_patches_on_failure(self):
        provider = MockProvider([{"content": [{"type": "text", "text": "I cannot fix this."}]}])
        agent = RepairAgent(provider=provider, working_dir="/tmp/test")
        plan = await agent.generate_repair(self._make_report())

        assert len(plan.patches) == 0
