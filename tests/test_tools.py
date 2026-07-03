"""Tests for all tools."""

import os
import tempfile
import pytest

from agentblocks.agents.tools.file_reader import FileReaderTool
from agentblocks.agents.tools.directory_explorer import DirectoryExplorerTool
from agentblocks.agents.tools.grep_search import GrepSearchTool
from agentblocks.agents.tools.command_runner import CommandRunnerTool
from agentblocks.agents.tools.git_inspector import GitInspectorTool
from agentblocks.agents.tools.dependency_checker import DependencyCheckerTool
from agentblocks.agents.tools.file_patcher import FilePatcherTool


@pytest.fixture
def work_dir():
    d = tempfile.mkdtemp()
    os.makedirs(f"{d}/sub", exist_ok=True)
    with open(f"{d}/test.py", "w") as f:
        f.write("line1\nline2\nline3\nline4\nline5\n")
    with open(f"{d}/sub/data.csv", "w") as f:
        f.write("a,b\n1,2\n")
    yield d


class TestFileReader:
    @pytest.mark.asyncio
    async def test_read_full(self, work_dir):
        tool = FileReaderTool(work_dir)
        result = await tool.execute({"path": "test.py"})
        assert "line1" in result
        assert "line5" in result

    @pytest.mark.asyncio
    async def test_read_range(self, work_dir):
        tool = FileReaderTool(work_dir)
        result = await tool.execute({"path": "test.py", "start_line": 2, "end_line": 3})
        assert "line2" in result
        assert "line3" in result
        assert "line1" not in result

    @pytest.mark.asyncio
    async def test_access_denied(self, work_dir):
        tool = FileReaderTool(work_dir)
        result = await tool.execute({"path": "/etc/passwd"})
        assert "Access denied" in result

    @pytest.mark.asyncio
    async def test_file_not_found(self, work_dir):
        tool = FileReaderTool(work_dir)
        result = await tool.execute({"path": "nonexistent.py"})
        assert "not found" in result


class TestDirectoryExplorer:
    @pytest.mark.asyncio
    async def test_list(self, work_dir):
        tool = DirectoryExplorerTool(work_dir)
        result = await tool.execute({"path": "."})
        assert "test.py" in result
        assert "sub" in result


class TestGrepSearch:
    @pytest.mark.asyncio
    async def test_find_pattern(self, work_dir):
        tool = GrepSearchTool(work_dir)
        result = await tool.execute({"pattern": "line3"})
        assert "test.py" in result
        assert "line3" in result

    @pytest.mark.asyncio
    async def test_no_match(self, work_dir):
        tool = GrepSearchTool(work_dir)
        result = await tool.execute({"pattern": "zzzznotfound"})
        assert "No matches" in result


class TestCommandRunner:
    @pytest.mark.asyncio
    async def test_run_command(self, work_dir):
        tool = CommandRunnerTool(work_dir)
        result = await tool.execute({"command": "echo hello"})
        assert "hello" in result

    @pytest.mark.asyncio
    async def test_blocked_command(self, work_dir):
        tool = CommandRunnerTool(work_dir)
        result = await tool.execute({"command": "rm -rf /"})
        assert "Blocked" in result


class TestFilePatcher:
    @pytest.mark.asyncio
    async def test_patch(self, work_dir):
        tool = FilePatcherTool(work_dir)
        result = await tool.execute({
            "path": "test.py",
            "old_content": "line2",
            "new_content": "PATCHED",
        })
        assert "Successfully" in result
        content = open(f"{work_dir}/test.py").read()
        assert "PATCHED" in content
        assert os.path.exists(f"{work_dir}/test.py.healix.bak")

    @pytest.mark.asyncio
    async def test_patch_not_found(self, work_dir):
        tool = FilePatcherTool(work_dir)
        result = await tool.execute({
            "path": "test.py",
            "old_content": "nonexistent_text",
            "new_content": "replacement",
        })
        assert "could not find" in result


class TestToolSchemas:
    def test_all_tools_have_schema(self, work_dir):
        tools = [
            FileReaderTool(work_dir),
            DirectoryExplorerTool(work_dir),
            GrepSearchTool(work_dir),
            CommandRunnerTool(work_dir),
            GitInspectorTool(work_dir),
            DependencyCheckerTool(work_dir),
            FilePatcherTool(work_dir),
        ]
        for tool in tools:
            schema = tool.schema()
            assert schema["type"] == "function"
            assert "name" in schema["function"]
            assert "description" in schema["function"]
            assert "parameters" in schema["function"]
