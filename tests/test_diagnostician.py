"""Tests for the Diagnostician agent (mocked LLM)."""

import json
import pytest
import pytest_asyncio
from unittest.mock import AsyncMock

from agentblocks.heal.agents.diagnostician import DiagnosticianAgent
from agentblocks.heal.models.error_context import ErrorContext


class MockProvider:
    """Mock LLM provider that returns a canned diagnosis."""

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


def _text_response(text):
    return {"content": [{"type": "text", "text": text}]}


def _tool_response(name, inp, tool_id="t1"):
    return {"content": [{"type": "tool_use", "id": tool_id, "name": name, "input": inp}]}


class TestDiagnostician:
    def _make_error_ctx(self):
        return ErrorContext(
            command="python pipeline.py",
            exit_code=1,
            error_type="KeyError",
            error_message="'temperature'",
            traceback="Traceback...\nKeyError: 'temperature'",
            working_directory="/tmp/test",
        )

    @pytest.mark.asyncio
    async def test_direct_diagnosis(self):
        """LLM returns diagnosis without tool calls."""
        diagnosis_json = json.dumps({
            "fault_category": "Schema Drift",
            "confidence": 0.95,
            "error_summary": "Column mismatch",
            "root_cause": "CSV has temp_celsius, code expects temperature",
            "affected_files": ["pipeline.py"],
            "affected_lines": {"pipeline.py": [7]},
            "evidence": [{"tool": "read_file", "finding": "column mismatch"}],
            "repair_strategy": "Rename column reference",
        })
        provider = MockProvider([_text_response(diagnosis_json)])
        diag = DiagnosticianAgent(provider=provider, working_dir="/tmp/test")
        report = await diag.diagnose(self._make_error_ctx())

        assert report.fault_category == "Schema Drift"
        assert report.confidence == 0.95
        assert "pipeline.py" in report.affected_files

    @pytest.mark.asyncio
    async def test_with_tool_calls(self):
        """LLM uses a tool then returns diagnosis."""
        provider = MockProvider([
            _tool_response("read_file", {"path": "pipeline.py"}),
            _text_response(json.dumps({
                "fault_category": "Schema Drift",
                "confidence": 0.9,
                "error_summary": "Missing column",
                "root_cause": "Column renamed",
                "affected_files": ["pipeline.py"],
                "affected_lines": {},
                "evidence": [],
                "repair_strategy": "Fix column name",
            })),
        ])
        diag = DiagnosticianAgent(provider=provider, working_dir="/tmp/test")
        report = await diag.diagnose(self._make_error_ctx())

        assert report.fault_category == "Schema Drift"
        assert report.investigation_steps == 2

    @pytest.mark.asyncio
    async def test_unparseable_response(self):
        """LLM returns non-JSON — should still produce a report."""
        provider = MockProvider([_text_response("I think the error is a column mismatch.")])
        diag = DiagnosticianAgent(provider=provider, working_dir="/tmp/test")
        report = await diag.diagnose(self._make_error_ctx())

        assert report.fault_category == "Unknown"
        assert report.confidence == 0.0
