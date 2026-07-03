import asyncio
import os
from typing import Dict, Any, List, Set
from collections import defaultdict, deque
import yaml
from pathlib import Path
from agentblocks.engine.registry import registry
from agentblocks.engine.node import NodeLimits
from agentblocks.engine.logger import ExecutionLogger
from agentblocks.engine.templating import substitute as _substitute_templates


class WorkflowExecutor:
    """Executes workflows defined in YAML"""
    
    def __init__(self, workflow_path: Path, enable_logging: bool = True, self_heal: bool = False):
        self.workflow_path = workflow_path
        self.workflow_data = self._load_workflow()
        self.nodes = {}
        self.edges = []
        self.results = {}
        self.logger = ExecutionLogger() if enable_logging else None
        self.self_heal = self_heal
    
    def resolve_workflow_inputs(self, provided: Dict[str, Any] = None) -> Dict[str, Any]:
        """Resolve workflow-level inputs against schema defaults, return final values."""
        provided = provided or {}
        input_defs = self.workflow_data.get("workflow", {}).get("inputs", [])
        resolved = {}
        
        for inp in input_defs:
            name = inp["name"]
            if name in provided:
                resolved[name] = self._coerce(provided[name], inp.get("type", "string"))
            elif "default" in inp:
                resolved[name] = inp["default"]
            else:
                raise ValueError(f"Missing required workflow input: '{name}' — {inp.get('description', '')}")
        
        for k, v in provided.items():
            if k not in resolved:
                resolved[k] = v
        
        return resolved
    
    @staticmethod
    def _coerce(value: Any, type_hint: str) -> Any:
        if not isinstance(value, str):
            return value
        if type_hint == "number":
            return float(value) if "." in value else int(value)
        if type_hint == "boolean":
            return value.lower() in ("true", "1", "yes")
        return value
        
    def _load_workflow(self) -> Dict[str, Any]:
        with open(self.workflow_path) as f:
            return yaml.safe_load(f)
    
    def _build_graph(self):
        workflow = self.workflow_data.get("workflow", {})
        nodes_def = workflow.get("nodes", [])
        edges_def = workflow.get("edges", [])
        
        for node_def in nodes_def:
            node_id = node_def["id"]
            node_type = node_def["type"]
            config = dict(node_def.get("config", {}))
            limits_data = node_def.get("limits", {})
            limits = NodeLimits(**limits_data) if limits_data else None
            
            node_class = registry.get(node_type)
            self.nodes[node_id] = node_class(node_id, config, limits)
        
        self.edges = edges_def
    
    def _resolve_inputs(self, node_def: Dict[str, Any]) -> Dict[str, Any]:
        """Resolve input references from previous node outputs"""
        inputs = {}
        inputs_def = node_def.get("inputs", [])
        
        for input_def in inputs_def:
            from_ref = input_def.get("from", "")
            if "." in from_ref:
                node_id, output_name = from_ref.split(".", 1)
                if node_id in self.results:
                    inputs.update(self.results[node_id])
        
        config = node_def.get("config", {})
        for key, value in config.items():
            inputs[key] = _substitute_templates(value, self.results)

        return inputs
    
    async def _execute_node(self, node_id: str, node_def: Dict[str, Any]):
        """Execute a single node with retry logic"""
        node = self.nodes[node_id]
        inputs = self._resolve_inputs(node_def)
        
        # Temporarily override config with resolved values, restore after
        original_config = dict(node.config)
        for key, value in inputs.items():
            if key in node.config:
                node.config[key] = value
        
        if self.logger:
            self.logger.log_node_start(node_id, node_def["type"], inputs)
        
        retries = node.limits.retries
        error = None
        
        for attempt in range(retries + 1):
            try:
                if node.limits.timeout:
                    result = await asyncio.wait_for(
                        node.execute(inputs), timeout=node.limits.timeout)
                else:
                    result = await node.execute(inputs)
                
                self.results[node_id] = result
                
                if self.logger:
                    self.logger.log_node_end(node_id, result)
                
                node.config = original_config
                return result
            except Exception as e:
                error = str(e)
                if attempt < retries:
                    await asyncio.sleep(node.limits.retry_delay)
                else:
                    # Final failure — invoke self-heal if enabled
                    if self.self_heal or node.limits.self_heal:
                        heal_result = await self._invoke_heal(node_id, node_def, error, inputs)
                        if heal_result.get("fixed"):
                            try:
                                result = await node.execute(inputs)
                                self.results[node_id] = result
                                if self.logger:
                                    self.logger.log_node_end(node_id, result)
                                node.config = original_config
                                return result
                            except Exception as retry_err:
                                error = str(retry_err)
                    if self.logger:
                        self.logger.log_node_end(node_id, None, error)
                    node.config = original_config
                    raise Exception(f"Node {node_id} failed: {error}")

    async def _invoke_heal(self, node_id: str, node_def: Dict[str, Any],
                            error: str, inputs: Dict[str, Any]) -> Dict[str, Any]:
        """Invoke the Healix diagnostic+repair pipeline for a failed node.

        Returns a dict with at minimum: fixed (bool).
        """
        try:
            from agentblocks.config.settings import AppSettings
            from agentblocks.heal.core.orchestrator import Orchestrator
            from agentblocks.heal.models.error_context import ErrorContext

            settings = AppSettings.load()
            node_type = node_def.get("type", "unknown")
            command = inputs.get("command", "") or str(node_def.get("config", {}).get("command", ""))

            error_ctx = ErrorContext(
                command=command or f"[agentblocks node:{node_id} type:{node_type}]",
                exit_code=1,
                error_type="NodeExecutionError",
                error_message=error,
                stderr_output=error,
                stdout_tail="",
                working_directory=os.getcwd(),
                terminal_output_buffer=(
                    f"AgentBlocks workflow node '{node_id}' (type: {node_type}) failed.\n"
                    f"Node config: {node_def.get('config', {})}\n"
                    f"Inputs: {inputs}\n"
                    f"Error: {error}"
                ),
                detected_language="python",
            )

            orch = Orchestrator(
                settings=settings.heal,
                auto_accept=True,
                diagnose_only=False,
                retry=False,
            )

            print(f"\n  [heal] Node '{node_id}' failed — invoking self-heal...\n")
            fixed = await orch.handle_error(error_ctx, os.getcwd())
            return {"fixed": fixed}

        except Exception as e:
            print(f"  [heal] Self-heal invocation failed: {e}")
            return {"fixed": False}

    # --- Graph helpers ---

    def _build_adjacency(self) -> Dict[str, List[dict]]:
        """Build adjacency list from edges, preserving edge metadata."""
        graph = defaultdict(list)
        for edge in self.edges:
            graph[edge["from"]].append(edge)
        return graph

    def _downstream_nodes(self, start_id: str, graph: Dict[str, List[dict]]) -> Set[str]:
        """Get all nodes reachable from start_id."""
        visited = set()
        queue = deque([start_id])
        while queue:
            nid = queue.popleft()
            for edge in graph.get(nid, []):
                target = edge["to"]
                if target not in visited:
                    visited.add(target)
                    queue.append(target)
        return visited

    def _get_skipped_nodes(self) -> Set[str]:
        """Determine which nodes to skip based on conditional/switch branch results."""
        skipped = set()
        graph = self._build_adjacency()
        nodes_def = {n["id"]: n for n in self.workflow_data["workflow"]["nodes"]}

        for node_id, node_def in nodes_def.items():
            if node_def["type"] not in ("conditional", "switch"):
                continue
            if node_id not in self.results:
                continue

            branch = self.results[node_id].get("branch", "true")
            
            for edge in graph.get(node_id, []):
                edge_branch = edge.get("branch")
                if edge_branch is not None and edge_branch != branch:
                    # This edge's branch doesn't match — skip its target and everything downstream
                    skipped.add(edge["to"])
                    skipped.update(self._downstream_nodes(edge["to"], graph))

        return skipped

    # --- Loop execution ---

    async def _execute_loop_body(self, loop_node_id: str, nodes_def: Dict[str, Dict]):
        """Re-execute downstream nodes once per loop item.

        Dispatches to `_execute_while_loop_body` for `loop_type: while`."""
        loop_result = self.results[loop_node_id]
        if loop_result.get("loop_type") == "while":
            await self._execute_while_loop_body(loop_node_id, nodes_def)
            return

        graph = self._build_adjacency()
        items = loop_result.get("results", loop_result.get("items", []))
        
        # Find the immediate downstream body nodes
        body_node_ids = [edge["to"] for edge in graph.get(loop_node_id, [])]
        if not body_node_ids:
            return

        # Collect the full sub-graph that forms the loop body
        all_body_ids = set(body_node_ids)
        for nid in body_node_ids:
            all_body_ids.update(self._downstream_nodes(nid, graph))

        # Topological sort of just the body nodes
        body_order = [n for n in self._topological_sort_all() if n in all_body_ids]

        # Save original results so we can restore after
        original_results = dict(self.results)

        all_iteration_results = []

        for idx, item in enumerate(items):
            # Inject current loop item as the loop node's result
            self.results[loop_node_id] = {"item": item, "index": idx, "count": len(items)}
            
            # Clear body node results from previous iteration
            for nid in all_body_ids:
                self.results.pop(nid, None)

            print(f"  Loop iteration {idx + 1}/{len(items)}")

            for nid in body_order:
                if nid in nodes_def:
                    await self._execute_node(nid, nodes_def[nid])

            # Collect this iteration's results
            iteration = {nid: self.results.get(nid) for nid in all_body_ids}
            all_iteration_results.append(iteration)

        # Store aggregated results: each body node gets a list of its per-iteration results
        for nid in all_body_ids:
            self.results[nid] = [it.get(nid) for it in all_iteration_results]

        # Restore loop node result to the full summary
        self.results[loop_node_id] = {
            "iterations": len(items),
            "items": items,
            "results": all_iteration_results
        }

    async def _execute_while_loop_body(self, loop_node_id: str, nodes_def: Dict[str, Dict]):
        """Run a body sub-pipeline repeatedly until a condition becomes false
        or `max_iterations` is hit. The condition is evaluated against the
        union of the body nodes' results from the most recent iteration.

        The `field` is a dot-path that gets walked across that union dict,
        so a typical setup looks like:
            field: counter.value      # → reads {{counter.value}} from last iter
            condition_type: less_than
            value: 5
        """
        from agentblocks.engine.conditions import evaluate, resolve_field

        graph = self._build_adjacency()
        loop_cfg = self.results[loop_node_id]
        max_iterations = int(loop_cfg.get("max_iterations", 100))
        condition_type = loop_cfg.get("condition_type", "is_not_empty")
        field = loop_cfg.get("field", "")
        value = loop_cfg.get("value")

        body_node_ids = [edge["to"] for edge in graph.get(loop_node_id, [])]
        if not body_node_ids:
            return

        all_body_ids = set(body_node_ids)
        for nid in body_node_ids:
            all_body_ids.update(self._downstream_nodes(nid, graph))
        body_order = [n for n in self._topological_sort_all() if n in all_body_ids]

        all_iteration_results = []
        idx = 0
        while idx < max_iterations:
            # Publish the per-iteration loop state. Body nodes can reference
            # {{<loop_id>.index}} just like with range/foreach.
            self.results[loop_node_id] = {
                "loop_type": "while",
                "index": idx,
                "iteration": idx + 1,
            }
            # Clear body node results from previous iteration
            for nid in all_body_ids:
                self.results.pop(nid, None)

            print(f"  While iteration {idx + 1} (max {max_iterations})")
            for nid in body_order:
                if nid in nodes_def:
                    await self._execute_node(nid, nodes_def[nid])

            iteration = {nid: self.results.get(nid) for nid in all_body_ids}
            all_iteration_results.append(iteration)

            # Evaluate stop-condition against the body's combined output.
            combined = {}
            for nid, res in iteration.items():
                if isinstance(res, dict):
                    combined[nid] = res
            input_value = resolve_field(combined, field)
            should_continue = evaluate(condition_type, input_value, value,
                                       field=field, inputs=combined)

            idx += 1
            if not should_continue:
                break

        # Aggregate body results as arrays (mirrors foreach/range behavior)
        for nid in all_body_ids:
            self.results[nid] = [it.get(nid) for it in all_iteration_results]

        self.results[loop_node_id] = {
            "loop_type": "while",
            "iterations": len(all_iteration_results),
            "results": all_iteration_results,
        }

    def _topological_sort_all(self) -> List[str]:
        """Topological sort of all nodes."""
        in_degree = defaultdict(int)
        graph = defaultdict(list)
        
        for edge in self.edges:
            graph[edge["from"]].append(edge["to"])
            in_degree[edge["to"]] += 1
        
        for node_id in self.nodes:
            if node_id not in in_degree:
                in_degree[node_id] = 0
        
        queue = deque([n for n in self.nodes if in_degree[n] == 0])
        result = []
        
        while queue:
            node = queue.popleft()
            result.append(node)
            for neighbor in graph[node]:
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    queue.append(neighbor)
        
        if len(result) != len(self.nodes):
            raise ValueError("Workflow contains cycles")
        
        return result

    # --- Main execution ---

    def _get_execution_levels(self) -> List[List[str]]:
        """Group nodes into levels for parallel execution"""
        in_degree = defaultdict(int)
        graph = defaultdict(list)
        
        for edge in self.edges:
            graph[edge["from"]].append(edge["to"])
            in_degree[edge["to"]] += 1
        
        for node_id in self.nodes:
            if node_id not in in_degree:
                in_degree[node_id] = 0
        
        levels = []
        remaining = set(self.nodes.keys())
        
        while remaining:
            current_level = [node for node in remaining if in_degree[node] == 0]
            if not current_level:
                raise ValueError("Workflow contains cycles")
            levels.append(current_level)
            for node in current_level:
                remaining.remove(node)
                for neighbor in graph[node]:
                    in_degree[neighbor] -= 1
        
        return levels
    
    async def execute(self, parallel: bool = True, workflow_inputs: Dict[str, Any] = None) -> Dict[str, Any]:
        """Execute the workflow"""
        self.results["inputs"] = self.resolve_workflow_inputs(workflow_inputs)
        self._build_graph()
        
        workflow_name = self.workflow_data.get("workflow", {}).get("name", "unnamed")
        if self.logger:
            self.logger.start_execution(workflow_name, self.workflow_path)
        
        nodes_def = {n["id"]: n for n in self.workflow_data["workflow"]["nodes"]}
        graph = self._build_adjacency()

        # Track which nodes are loop bodies (handled by loop execution)
        loop_body_nodes = set()
        for nid, ndef in nodes_def.items():
            if ndef["type"] == "loop":
                body_ids = [e["to"] for e in graph.get(nid, [])]
                for bid in body_ids:
                    loop_body_nodes.add(bid)
                    loop_body_nodes.update(self._downstream_nodes(bid, graph))

        error = None
        try:
            skipped: Set[str] = set()

            if parallel:
                # Level-by-level execution. Independent nodes within a level
                # run concurrently via asyncio.gather().
                levels = self._get_execution_levels()
            else:
                # Sequential mode: each level holds one node, preserving the
                # current deterministic order for debugging.
                levels = [[nid] for nid in self._topological_sort_all()]

            for level in levels:
                # Filter the level: drop skipped nodes and loop-body nodes.
                runnable = []
                for node_id in level:
                    if node_id in skipped:
                        print(f"Skipping node: {node_id} (conditional branch)")
                        self.results[node_id] = {"skipped": True}
                        continue
                    if node_id in loop_body_nodes:
                        # handled later by _execute_loop_body
                        continue
                    runnable.append(node_id)

                if not runnable:
                    continue

                # Execute this level.
                if parallel and len(runnable) > 1:
                    print(f"Executing level: {runnable}")
                    await asyncio.gather(
                        *(self._execute_node(nid, nodes_def[nid]) for nid in runnable)
                    )
                else:
                    for nid in runnable:
                        print(f"Executing node: {nid}")
                        await self._execute_node(nid, nodes_def[nid])

                # Post-level: apply skip-cascades from any conditional/switch
                # nodes that just fired, then run loop bodies for any loop nodes.
                for nid in runnable:
                    if nodes_def[nid]["type"] in ("conditional", "switch"):
                        branch = self.results[nid].get("branch", "true")
                        for edge in graph.get(nid, []):
                            edge_branch = edge.get("branch")
                            if edge_branch is not None and edge_branch != branch:
                                skipped.add(edge["to"])
                                skipped.update(
                                    self._downstream_nodes(edge["to"], graph)
                                )

                for nid in runnable:
                    if nodes_def[nid]["type"] == "loop":
                        await self._execute_loop_body(nid, nodes_def)

        except Exception as e:
            error = str(e)
            raise
        finally:
            if self.logger:
                log_file = self.logger.end_execution(self.results, error)
                if log_file:
                    print(f"Execution log saved: {log_file}")
        
        return self.results
