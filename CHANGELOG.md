# Changelog 🐕

All notable changes to this project. Woof.

## [0.3.0] - 2026-05-08

### Squashed Squirrels (Bug Fixes) 🐿️
- **`--parallel` actually parallelizes now.** Independent nodes at the same DAG
  level run via `asyncio.gather()` instead of sequentially in a for-loop. The
  `_get_execution_levels()` helper (which existed but was never called) is
  finally hooked up. The `parallel_workflow.yaml` example dropped from ~1.1s
  to ~0.4s on three concurrent HTTP calls.
- **`switch` node now skips wrong-branch nodes** the same way `conditional`
  does. The skip-cascade type check used to be `== "conditional"`; now it's
  `in ("conditional", "switch")` (executor.py).
- **`foreach` loops yield raw items.** They used to wrap each item in
  `{index, item, is_first, is_last}`, which broke `{{loop.item}}` substitution
  (it'd render the whole dict's `str()`). Now `loop.item` is the raw value,
  matching `range` mode's behavior.
- **`while` loops are real.** Previously a stub that just returned metadata.
  Now iterates a body sub-pipeline until a stop condition becomes false (or
  `max_iterations` is hit). Same condition vocabulary as the `conditional`
  node — `equals`, `greater_than`, `is_empty`, etc.
- **Templates support nested paths.** `{{node.deep.path}}` walks the result
  dict properly. The shallow two-level-only behavior is gone, replaced by
  a regex-based resolver in the new `engine/templating.py`. Per-node
  duplicated substitution loops in `http`, `llm`, `shell_command`, `file_io`,
  and `heal_node` were dropped — the executor now handles all `{{...}}`
  substitution before nodes execute.
- **Execution IDs no longer collide.** Logger appends `secrets.token_hex(3)`
  to the timestamp (`YYYYMMDD_HHMMSS_xxxxxx`), so two runs in the same wall-
  clock second don't overwrite each other's `<id>.json`.
- **Heal verification works on weird paths.** The verifier used to run an
  LLM-generated `verification_command` via `subprocess.run(..., shell=True)`,
  which choked on paths containing apostrophes or spaces. Now it just re-runs
  the original failing command (`error_ctx.command`) — which the user
  already invoked successfully, so the shell knows how to parse it.
- **Web `save` creates real git commits.** `POST /api/workflows/{name}` now
  delegates to `WorkflowVersionControl.save_workflow()`, matching the CLI
  `agentblocks save` behavior. (Previously it only wrote the file.)
- **`restore` syncs your local file.** The CLI used to silently update only
  the version-controlled copy at `~/.agentblocks/workflows/`; your working-
  directory file stayed stale. Now it copies the restored content back to
  `./<name>.yaml` automatically (or to a path you pass via `--to`).

### New Tricks 🦴
- **`engine/templating.py`** — single source of truth for `{{node.path}}`
  substitution. Used by the executor's `_resolve_inputs` and reusable by
  any node that wants the same semantics.
- **`engine/conditions.py`** — shared condition-evaluation helper (12 ops:
  `equals`, `not_equals`, `greater_than`, `contains`, `is_empty`, etc.).
  Used by both the `conditional` node and the new while-loop machinery.
- **New example: `examples/while_loop.yaml`** — demonstrates the new
  `loop_type: while` config.
- **`tests/test_executor.py` and `tests/test_logger.py`** — first real
  coverage for the engine layer (parallel exec, switch skip, foreach unwrap,
  while loop, nested templates, ID uniqueness — 14 new tests in total).

### Belly Rubs (Cleanup) 🐾
- Repo root went from 41 entries to 12 — deleted demo workflows we created
  during the v0.2.0 walkthrough, workflow output JSON/MD/TXT files,
  `.healix.bak` backups, the unrelated Chapter6_Software_Testing.docx and
  its generators, the legacy `agentblocks/heal/cli.py` (Typer CLI superseded
  by `cli/heal_commands.py`), and the build-artifact `agentblocks.egg-info/`.
- `pipeline.py` and `users.csv` (referenced as fixtures by examples and
  tests) moved to `examples/fixtures/`.
- Custom-node template moved to `examples/custom_nodes/word_freq.py` for
  reference instead of living silently in `~/.agentblocks/nodes/`.
- `.gitignore` updated to head off future cruft (`.healix.bak`, common
  workflow output filenames, `.claude/`).
- Bumped version 0.2.0 → 0.3.0.

### Known Squirrels (Issues) 🐿️
- The `agentblocks/heal/` subsystem still includes vestigial monitor/PTY
  code paths only exercised by `agentblocks heal start` — well-tested by
  `tests/test_monitor.py` but not by the rest of the engine integration.
- `tests/test_detectors.py::TestGoDetector::test_compile_error` fails with
  an `UndefinedError` vs `CompileError` mismatch — pre-existing, unrelated
  to the v0.3.0 changes.

## [0.2.0] - 2026-04-17 (undocumented)

The Healix self-healing tool was merged in as the `agentblocks/heal/`
subsystem, exposed via `agentblocks heal` and the `self_heal` node.

## [0.1.0] - 2026-02-27

### New Tricks 🦴
- **Workflow inputs** — teach your workflow to sit, stay, and accept `--input` treats from the CLI. Missing required inputs? We'll beg (prompt) for them.
- **Type coercion** — inputs declared as `number` or `boolean` get auto-converted. No more chewing on string types when you wanted an integer.

### Belly Rubs (Improvements) 🐾
- Fixed `pyproject.toml` build backend — was pointing at `setuptools.build_backend` which doesn't exist. Good boy `setuptools.build_meta`.
- Template `{{inputs.name}}` substitution now works in all node configs, not just HTTP URLs.
- Web API `/api/execute` uses proper temp files instead of one shared `/tmp/` file that concurrent requests would fight over like two dogs and one bone.

### Fetched (Initial Features) 🎾
- YAML-based workflow engine with DAG execution (topological sort, parallel by default)
- 6 built-in node types: `http_request`, `llm_call`, `transform`, `file_io`, `conditional`, `loop`
- Parallel execution — independent nodes run concurrently, like a pack chasing squirrels
- Execution logging and history — every run tracked in `~/.agentblocks/logs/`
- Cron-based workflow scheduling with `croniter`
- Git-backed workflow versioning — save, restore, diff
- Execution metrics and statistics
- Custom node support — drop a `.py` in `~/.agentblocks/nodes/` and it's discovered automatically
- Web UI with visual drag-and-drop editor
- 4 workflow templates: api-to-llm-analysis, batch-processing, data-pipeline, monitoring-alert
- Multi-provider LLM support: OpenAI, Anthropic, AWS Bedrock

### Known Squirrels (Issues) 🐿️
- Conditional node evaluates conditions but doesn't actually skip downstream nodes — the executor runs everything regardless of branch result
- Loop node generates iteration data but doesn't re-execute downstream nodes per item
- `_resolve_inputs` overwrites data when multiple upstream nodes have overlapping output keys (e.g. parallel HTTP requests all returning `data`)
- `while` loop type is a stub
