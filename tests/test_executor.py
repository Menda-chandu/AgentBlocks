"""Tests for WorkflowExecutor — focusing on bugs we're fixing in this PR."""

import asyncio
from pathlib import Path

import pytest
import yaml

from agentblocks.engine.executor import WorkflowExecutor
from agentblocks.engine.registry import registry


# Make sure built-in nodes are loaded for every test (mirrors CLI startup)
registry.discover_builtin_nodes()


def _write_yaml(tmp_path: Path, data: dict) -> Path:
    p = tmp_path / "wf.yaml"
    p.write_text(yaml.safe_dump(data, sort_keys=False))
    return p


@pytest.mark.asyncio
class TestWhileLoop:
    """Bug #4: while loops actually iterate now, stopping on a condition."""

    async def test_while_terminates_on_condition(self, tmp_path):
        # Body emits the current loop index as a string. The while-loop stops
        # when that string equals "3" (i.e. on iteration index=3, total = 4 iters).
        wf = {
            "workflow": {
                "name": "while-terminate",
                "nodes": [
                    {"id": "loop", "type": "loop",
                     "config": {
                         "loop_type": "while",
                         "max_iterations": 10,
                         "condition_type": "not_equals",
                         "field": "emit.result",
                         "value": "3",
                     }},
                    {"id": "emit", "type": "template",
                     "config": {"template": "{{ loop.index }}"}},
                ],
                "edges": [{"from": "loop", "to": "emit"}],
            }
        }
        path = _write_yaml(tmp_path, wf)
        executor = WorkflowExecutor(path, enable_logging=False)
        results = await executor.execute()

        # Should have iterated 4 times: index=0,1,2,3 — stopping when
        # not_equals("3", "3") → False.
        emit_results = results["emit"]
        assert isinstance(emit_results, list), \
            f"expected list of per-iteration results, got: {emit_results}"
        rendered = [r["result"] for r in emit_results]
        assert rendered == ["0", "1", "2", "3"], f"unexpected sequence: {rendered}"
        assert results["loop"]["iterations"] == 4

    async def test_while_respects_max_iterations(self, tmp_path):
        # condition that never becomes false → max_iterations should bound it
        wf = {
            "workflow": {
                "name": "while-bound",
                "nodes": [
                    {"id": "loop", "type": "loop",
                     "config": {
                         "loop_type": "while",
                         "max_iterations": 3,
                         "condition_type": "equals",
                         "field": "emit.result",
                         "value": "x",  # body never emits "x" → condition is False
                                          # wait — that means stop on iter 1
                     }},
                    {"id": "emit", "type": "template",
                     "config": {"template": "y"}},
                ],
                "edges": [{"from": "loop", "to": "emit"}],
            }
        }
        # Tweaking: condition evaluates to False → loop stops after 1 iter,
        # which is correct behavior (just not exercising max_iterations).
        # Use a condition that's ALWAYS true so max_iterations kicks in:
        wf["workflow"]["nodes"][0]["config"]["condition_type"] = "is_not_empty"
        # field "emit.result" → "y" → is_not_empty = True → keep going
        path = _write_yaml(tmp_path, wf)
        executor = WorkflowExecutor(path, enable_logging=False)
        results = await executor.execute()

        assert results["loop"]["iterations"] == 3, \
            f"expected exactly 3 iterations (capped), got {results['loop']['iterations']}"


@pytest.mark.asyncio
class TestParallelExecution:
    """Bug #1: --parallel was a no-op. Independent nodes now overlap via asyncio.gather."""

    @staticmethod
    def _two_delay_workflow():
        return {
            "workflow": {
                "name": "parallel-delay-test",
                "nodes": [
                    {"id": "a", "type": "delay", "config": {"seconds": 0.5}},
                    {"id": "b", "type": "delay", "config": {"seconds": 0.5}},
                    {"id": "join", "type": "shell_command",
                     "config": {"command": "echo done"},
                     "inputs": [{"from": "a.delayed"}, {"from": "b.delayed"}]},
                ],
                "edges": [
                    {"from": "a", "to": "join"},
                    {"from": "b", "to": "join"},
                ],
            }
        }

    async def test_parallel_overlaps_independent_nodes(self, tmp_path):
        import time
        path = _write_yaml(tmp_path, self._two_delay_workflow())
        executor = WorkflowExecutor(path, enable_logging=False)

        start = time.perf_counter()
        await executor.execute(parallel=True)
        elapsed = time.perf_counter() - start
        # Two 0.5s delays at the same level should finish in ~0.5s, not 1.0s.
        assert elapsed < 0.85, f"Expected parallel <0.85s, got {elapsed:.3f}s"

    async def test_sequential_runs_in_order(self, tmp_path):
        import time
        path = _write_yaml(tmp_path, self._two_delay_workflow())
        executor = WorkflowExecutor(path, enable_logging=False)

        start = time.perf_counter()
        await executor.execute(parallel=False)
        elapsed = time.perf_counter() - start
        # Sequential: two 0.5s delays + overhead ~ at least 0.95s
        assert elapsed >= 0.95, f"Expected sequential >=0.95s, got {elapsed:.3f}s"


class TestTemplating:
    """Bug #5: nested {{node.deep.path}} now resolves correctly."""

    def test_top_level_substitution(self):
        from agentblocks.engine.templating import substitute
        results = {"fetch": {"data": "hello"}}
        assert substitute("v={{fetch.data}}", results) == "v=hello"

    def test_nested_path_substitution(self):
        from agentblocks.engine.templating import substitute
        results = {"fetch": {"data": {"name": "octocat", "followers": 22565}}}
        assert substitute("name={{fetch.data.name}}", results) == "name=octocat"
        assert substitute(
            "{{fetch.data.name}}/{{fetch.data.followers}}", results
        ) == "octocat/22565"

    def test_inputs_virtual_node(self):
        from agentblocks.engine.templating import substitute
        results = {"inputs": {"username": "torvalds"}}
        assert substitute("u={{inputs.username}}", results) == "u=torvalds"

    def test_missing_node_leaves_placeholder_unchanged(self):
        from agentblocks.engine.templating import substitute
        assert substitute("{{nope.x}}", {}) == "{{nope.x}}"

    def test_missing_path_segment_leaves_placeholder_unchanged(self):
        from agentblocks.engine.templating import substitute
        results = {"fetch": {"data": {"name": "x"}}}
        assert substitute("{{fetch.data.missing}}", results) == "{{fetch.data.missing}}"

    def test_no_recursive_substitution(self):
        from agentblocks.engine.templating import substitute
        # If a value happens to contain {{...}}, do NOT re-resolve it.
        results = {"a": {"v": "{{b.v}}"}, "b": {"v": "boom"}}
        assert substitute("{{a.v}}", results) == "{{b.v}}"

    def test_non_string_input_passes_through(self):
        from agentblocks.engine.templating import substitute
        assert substitute(42, {}) == 42
        assert substitute(None, {}) is None


@pytest.mark.asyncio
class TestNestedTemplateInWorkflow:
    """End-to-end: a workflow uses {{node.deep.path}} in a node config."""

    async def test_nested_template_in_node_config(self, tmp_path):
        wf = {
            "workflow": {
                "name": "nested-template-test",
                "nodes": [
                    # produce a nested dict
                    {"id": "produce", "type": "transform",
                     "config": {"operation": "passthrough"},
                     "inputs": [{"from": "inputs.x"}]},
                    # consume {{produce.data.name}} via templating
                    {"id": "echo", "type": "shell_command",
                     "config": {"command": "printf %s {{produce.data.name}}"}},
                ],
                "edges": [{"from": "produce", "to": "echo"}],
            }
        }
        path = _write_yaml(tmp_path, wf)
        executor = WorkflowExecutor(path, enable_logging=False)
        # Pre-seed produce's result by feeding `data` via workflow inputs.
        # passthrough returns inputs as-is, so we'll use a different setup:
        # write the value directly via a transform.map that builds the nested dict.
        wf2 = {
            "workflow": {
                "name": "nested-template-test-2",
                "inputs": [
                    {"name": "name", "type": "string", "default": "octocat"},
                ],
                "nodes": [
                    # build a dict via passthrough - actually transform's passthrough
                    # returns whatever was in inputs, so just rely on workflow inputs
                    # being available to {{inputs.name}}; that already worked.
                    # Better: synthesize a nested dict via the `template` node? That
                    # outputs {result: ...} which is single-level. We'll use json_parse.
                    {"id": "produce", "type": "transform",
                     "config": {"operation": "json_parse", "field": "raw"},
                     "inputs": [{"from": "inputs.raw"}]},
                    {"id": "echo", "type": "shell_command",
                     "config": {"command": "printf %s {{produce.parsed.name}}"}},
                ],
                "edges": [{"from": "produce", "to": "echo"}],
            }
        }
        path = _write_yaml(tmp_path, wf2)
        executor = WorkflowExecutor(path, enable_logging=False)
        results = await executor.execute(workflow_inputs={"raw": '{"name": "octocat"}'})

        assert results["produce"]["parsed"] == {"name": "octocat"}
        assert results["echo"]["stdout"] == "octocat", \
            f"nested template did not resolve: {results['echo']}"


@pytest.mark.asyncio
class TestForeachUnwrap:
    """Bug #3: foreach loops used to wrap each item in {index, item, is_first, is_last}.
    Now they yield raw items, so {{loop.item}} substitutes the value directly."""

    async def test_foreach_loop_substitutes_raw_item(self, tmp_path):
        # Hand-construct a foreach loop. We inject the items list via `inputs:`
        # by way of a transform node that emits an `items` key.
        wf = {
            "workflow": {
                "name": "foreach-unwrap-test",
                "nodes": [
                    {"id": "src", "type": "transform",
                     "config": {"operation": "passthrough"}},
                    {"id": "loop", "type": "loop",
                     "config": {"loop_type": "foreach"},
                     "inputs": [{"from": "src.items"}]},
                    {"id": "echo", "type": "shell_command",
                     "config": {"command": "printf %s {{loop.item}}"}},
                ],
                "edges": [
                    {"from": "src", "to": "loop"},
                    {"from": "loop", "to": "echo"},
                ],
            }
        }
        path = _write_yaml(tmp_path, wf)
        executor = WorkflowExecutor(path, enable_logging=False)
        # Seed a virtual upstream `src` result with `items: ["a","b","c"]`
        # via the workflow_inputs (we'll pre-populate self.results).
        executor._build_graph()
        executor.results["inputs"] = {}
        executor.results["src"] = {"items": ["a", "b", "c"]}

        # Re-execute manually starting from loop. We can't easily bypass _build_graph,
        # so instead use a regular run with a transform node that produces the items.
        # Simpler: rebuild the workflow with an inline list via transform passthrough
        # of workflow inputs.
        wf2 = {
            "workflow": {
                "name": "foreach-unwrap-test-2",
                "inputs": [
                    {"name": "letters", "type": "string", "default": "a,b,c"},
                ],
                "nodes": [
                    {"id": "split", "type": "text_processor",
                     "config": {"operation": "split", "delimiter": ",",
                                "text": "{{inputs.letters}}"}},
                    # transform.map: rename `parts` → `items`
                    {"id": "rename", "type": "transform",
                     "config": {"operation": "map",
                                "mapping": {"items": "parts"}},
                     "inputs": [{"from": "split.parts"}]},
                    {"id": "loop", "type": "loop",
                     "config": {"loop_type": "foreach"},
                     "inputs": [{"from": "rename.items"}]},
                    {"id": "echo", "type": "shell_command",
                     "config": {"command": "printf %s {{loop.item}}"}},
                ],
                "edges": [
                    {"from": "split", "to": "rename"},
                    {"from": "rename", "to": "loop"},
                    {"from": "loop", "to": "echo"},
                ],
            }
        }
        path = _write_yaml(tmp_path, wf2)
        executor = WorkflowExecutor(path, enable_logging=False)
        results = await executor.execute()

        # `echo` body node became a list of per-iteration results
        echo_results = results["echo"]
        assert isinstance(echo_results, list), \
            f"expected list, got {type(echo_results).__name__}: {echo_results}"
        stdouts = [r["stdout"] for r in echo_results]
        assert stdouts == ["a", "b", "c"], \
            f"expected raw items, got: {stdouts}"


@pytest.mark.asyncio
class TestSwitchSkipCascade:
    """Bug #2: switch node now triggers the same skip-cascade as conditional."""

    async def test_switch_skips_unmatched_branches(self, tmp_path):
        # `printf` (no trailing newline) gives us a clean stdout value to switch on.
        wf = {
            "workflow": {
                "name": "switch-skip-test",
                "nodes": [
                    {"id": "src", "type": "shell_command",
                     "config": {"command": "printf source"}},
                    {"id": "route", "type": "switch",
                     "config": {"field": "stdout",
                                "cases": {"source": "a"},
                                "default": "b"},
                     "inputs": [{"from": "src.stdout"}]},
                    {"id": "branch_a", "type": "shell_command",
                     "config": {"command": "echo a-ran"}},
                    {"id": "branch_b", "type": "shell_command",
                     "config": {"command": "echo b-ran"}},
                ],
                "edges": [
                    {"from": "src", "to": "route"},
                    {"from": "route", "to": "branch_a", "branch": "a"},
                    {"from": "route", "to": "branch_b", "branch": "b"},
                ],
            }
        }
        path = _write_yaml(tmp_path, wf)
        executor = WorkflowExecutor(path, enable_logging=False)
        results = await executor.execute()

        assert results["route"]["branch"] == "a", \
            f"switch picked wrong branch: {results['route']}"
        # branch_a actually ran
        assert results["branch_a"].get("stdout", "").strip() == "a-ran"
        # branch_b was skipped (the bug we're fixing)
        assert results["branch_b"] == {"skipped": True}, \
            f"branch_b should be skipped, got: {results['branch_b']}"
