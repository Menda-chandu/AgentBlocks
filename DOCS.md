# AgentBlocks — Technical Documentation

This document is the deep-dive companion to the [README](README.md). The
README covers *what AgentBlocks does and how to use it*; this file covers
*how the internals work* — useful when you're debugging, extending, or
explaining the system.

---

## Table of contents

1. [Overview](#1-overview)
2. [Architecture](#2-architecture)
3. [The execution engine](#3-the-execution-engine)
4. [Data flow: templates and `from:` references](#4-data-flow)
5. [Conditionals, switch, and the skip cascade](#5-conditionals-and-switch)
6. [Loops: range, foreach, while](#6-loops)
7. [The 22 built-in nodes](#7-built-in-nodes)
8. [LLM providers](#8-llm-providers)
9. [Logging, history, metrics](#9-logging-history-metrics)
10. [Scheduling and versioning](#10-scheduling-and-versioning)
11. [Web UI and visual editor](#11-web-ui)
12. [Self-heal subsystem](#12-self-heal)
13. [Custom nodes](#13-custom-nodes)
14. [Project layout](#14-project-layout)
15. [Known issues](#15-known-issues)
16. [Future work](#16-future-work)

---

## 1. Overview

AgentBlocks is a CLI tool and web platform for defining and running workflows
declaratively in YAML. You describe a chain of steps — fetch an API, process
data, call an LLM, save to a file — and the engine handles execution order,
parallelism, retries, and logging.

**Key characteristics**
- YAML-native: workflows are declarative, no code required.
- CLI-first: run, validate, schedule from the terminal.
- 22 built-in node types covering HTTP, LLM, file I/O, text processing, math,
  flow control, and self-healing.
- Automatic parallelism: independent nodes run concurrently via
  `asyncio.gather()`.
- Conditional branching with skip cascades, plus full loop iteration
  (range/foreach/while).
- Web UI with visual drag-and-drop builder.
- Custom node support via Python plugins.
- Built-in self-healing: when a node fails, an LLM agent can investigate
  and patch your code.

**Tech stack** Python 3.10+, asyncio, Click (CLI), FastAPI (web), React Flow
(visual editor), Pydantic, httpx, Jinja2, croniter, secrets.

---

## 2. Architecture

```
┌─────────────────────────────────────────────────┐
│                   CLI / Web UI                   │
│       (Click commands  /  FastAPI + SPA)         │
└──────────────────────┬──────────────────────────┘
                       │
              ┌────────▼────────┐
              │ WorkflowExecutor │   parses YAML,
              │   (executor.py)  │   builds DAG,
              └────────┬────────┘   resolves inputs
                       │
        ┌──────────────┼──────────────┐
        │              │              │
   ┌────▼─────┐  ┌─────▼─────┐  ┌────▼──────┐
   │ Registry │  │  Logger   │  │  Heal     │
   │ (auto-   │  │  Metrics  │  │  pipeline │
   │ discovers│  │           │  │ (optional)│
   │  nodes)  │  │           │  │           │
   └────┬─────┘  └───────────┘  └───────────┘
        │
   ┌────▼──────────────────┐
   │  22 builtin nodes +   │
   │  custom nodes from    │
   │  ~/.agentblocks/nodes │
   └───────────────────────┘
```

### Core components

| Component | File | Responsibility |
|---|---|---|
| `WorkflowExecutor` | `engine/executor.py` | Loads YAML, builds DAG, resolves inputs, runs nodes with retry logic. Owns `self.results`. |
| `NodeRegistry` | `engine/registry.py` | Auto-discovers builtin + custom node classes via `inspect.getmembers`. |
| `Node` (abstract base) | `engine/node.py` | Contract: `async execute(inputs) → dict`, `@classmethod get_schema()`. |
| `engine/templating.py` | `engine/templating.py` | Single source of truth for `{{node.path}}` substitution. |
| `engine/conditions.py` | `engine/conditions.py` | Shared condition evaluator (12 ops) for `conditional` node and while-loops. |
| `ExecutionLogger` | `engine/logger.py` | Per-run JSON logs in `~/.agentblocks/logs/`, plus an index for fast `history` queries. |
| `MetricsCollector` | `engine/metrics.py` | Aggregates logs into success rate / avg duration / per-node performance. |
| `WorkflowScheduler` | `engine/scheduler.py` | Cron daemon, polls every 30s. |
| `WorkflowVersionControl` | `engine/version_control.py` | Git-backed workflow history at `~/.agentblocks/workflows/`. |

---

## 3. The execution engine

### The four phases of `execute()`

```
Phase 1: PREP
  • resolve_workflow_inputs()  → self.results["inputs"]
  • _build_graph()             → instantiate Node classes
  • logger.start_execution()

Phase 2: ANALYZE
  • _get_execution_levels()    → list of parallel levels (or
                                  topological sort if --sequential)
  • Mark all loop-body nodes   → handled per-iteration, not in main loop

Phase 3: EXECUTE (level by level)
  for each level:
    runnable = level minus {skipped, loop-body}
    if parallel and len(runnable) > 1:
        await asyncio.gather(*[execute_node(n) for n in runnable])
    else:
        for n in runnable: await execute_node(n)
    # After the level:
    for any conditional/switch in runnable → cascade skip
    for any loop in runnable → run its body sub-pipeline

Phase 4: WRAP-UP (in finally:)
  • logger.end_execution()
  • return self.results
```

### Topological sort and levels

Two graph traversals, both Kahn's algorithm:

- `_topological_sort_all()` — flat list, used in `--sequential` mode.
- `_get_execution_levels()` — stratified — each level is the set of nodes
  whose dependencies are all satisfied at the same time.

For `examples/parallel_workflow.yaml`:
```
Level 0: [fetch_github, fetch_torvalds, fetch_google]   # 3 in parallel
Level 1: [combine_results]
Level 2: [save_combined]
```

Cycles in the DAG are detected automatically — if any node never reaches
in-degree 0, the executor raises `Workflow contains cycles`.

### Per-node execution: `_execute_node`

Five steps:

1. **Resolve inputs.** Walk `from:` refs (merge each upstream node's whole
   result dict into a kwargs dict). Substitute `{{node.path}}` placeholders
   in every config string via `engine.templating.substitute`.
2. **Mutate `node.config` temporarily.** Inputs that match config keys
   replace them. Original config saved/restored — critical for loops where
   the same node executes N times with different values.
3. **Retry loop.** `for attempt in range(retries + 1):` with optional
   `asyncio.wait_for` timeout.
4. **On final failure: optional self-heal.** If `--self-heal` or
   `limits.self_heal: true`, build an `ErrorContext` and run the heal
   orchestrator. If it claims a fix, retry the node once.
5. **Save result + log.** `self.results[node_id] = result`, then
   `logger.log_node_end()`.

### Per-node limits

```yaml
- id: fetch
  type: http_request
  config: {...}
  limits:
    timeout: 30           # asyncio.wait_for around execute()
    retries: 2            # try up to 3 times total
    retry_delay: 1        # seconds between attempts
    self_heal: true       # invoke heal pipeline on final failure
```

---

## 4. Data flow

### Two ways to wire data — they look similar but mean different things

| Mechanism | Example | Where it works | What gets passed |
|---|---|---|---|
| Templates | `url: "https://...{{fetch.data.name}}"` | Inside any config string | The value at the dotted path, str()-cast, replaced inline |
| `from:` references | `inputs: [{ from: fetch.data }]` | The node-level `inputs:` array | The **entire** `self.results[fetch]` dict, merged into the node's kwargs |

The `.data` after `from: fetch` is **misleading** — the executor merges all
of `self.results["fetch"]`, not just the `data` key. (See
`executor.py:_resolve_inputs`.)

### Templates resolve dotted paths

`engine/templating.py` defines `substitute(text, results)`. Semantics:

- `{{node.field}}` walks `results[node][field]`.
- `{{node.deep.path}}` walks `results[node][deep][path]`.
- Optional whitespace inside the braces: `{{ node.path }}` works too.
- If any segment is missing → leave the placeholder unchanged (soft-fail).
- Resolved values are `str()`-cast.
- Single-pass: a value containing `{{...}}` is **not** re-substituted.

The virtual `inputs` node is just another key in `self.results` — that's why
`{{inputs.username}}` works the same way.

### Why config gets copied

`_build_graph()` copies the config dict (`config = dict(node_def.get("config", {}))`),
and `_execute_node` snapshots `original_config = dict(node.config)` and
restores it after every execution. This matters for **loops**: the same node
runs N times, and template substitution would otherwise permanently modify
the config after the first iteration.

---

## 5. Conditionals and switch

### `conditional` — 2-way branching

```yaml
- id: check
  type: conditional
  config:
    condition_type: greater_than    # see condition vocabulary below
    field: data.followers           # dotted path into inputs
    value: 1000
  inputs:
    - from: fetch.data

# edges:
- from: check
  to: handle_popular
  branch: "true"
- from: check
  to: handle_unknown
  branch: "false"
```

After the conditional executes, the executor walks its outgoing edges. If
`edge.branch != result.branch`, the target node and **everything downstream**
is marked `{skipped: True}`. The skip cascade is transitive (BFS).

Edges without a `branch:` field always execute.

### `switch` — N-way branching

```yaml
- id: route
  type: switch
  config:
    field: status_code
    cases:
      "200": ok
      "404": not_found
    default: error
  inputs:
    - from: fetch
```

Outputs `{branch: <case-name>, value: <field-value>, matched: bool}`.
The same skip-cascade logic applies — branches whose names don't match
the result are skipped.

### Condition vocabulary (12 ops)

Used by both `conditional` and `while`-loops, defined once in
`engine/conditions.py::evaluate`:

```
equals  not_equals  greater_than  less_than  greater_or_equal  less_or_equal
contains  not_contains  is_empty  is_not_empty  exists  not_exists
```

---

## 6. Loops

### `range` — N integer iterations

```yaml
- id: counter
  type: loop
  config:
    loop_type: range
    start: 1
    end: 4
    step: 1
```

Inside the body: `{{counter.item}}` → `1`, `2`, `3`. `{{counter.index}}` →
`0`, `1`, `2`.

### `foreach` — over an array

```yaml
- id: each_user
  type: loop
  config:
    loop_type: foreach
  inputs:
    - from: rename.items     # whatever supplies an `items` list
```

Inside the body: `{{each_user.item}}` is the raw value (string, dict, etc.)
from the array. `{{each_user.index}}` is the iteration counter.

### `while` — until a condition becomes false

```yaml
- id: loop
  type: loop
  config:
    loop_type: while
    max_iterations: 10              # safety bound
    condition_type: less_than       # any of the 12 condition ops
    field: emit.result              # walk through the body's combined output
    value: "4"
```

The body runs at least once (the stop condition is evaluated *after* each
iteration). After all iterations finish, each body node's result becomes a
list of per-iteration outputs.

### How loop bodies execute

When the executor encounters a `loop` node:

1. The loop node fires once, producing a list of items (or while-loop config).
2. The executor identifies all downstream nodes as the **loop body**.
3. For each iteration:
   - Set `self.results[loop_id]` to `{"item": current, "index": i, "count": n}`.
   - Clear body node results from the previous iteration.
   - Run all body nodes in topological order.
   - Collect this iteration's results.
4. After all iterations, body node results become arrays of per-iteration
   results; the loop node's own result becomes a summary
   (`{iterations, items, results}`).

Body nodes are skipped in the main `execute()` loop because they're flagged
in the `loop_body_nodes` set up front — they execute exclusively through
`_execute_loop_body` / `_execute_while_loop_body`.

---

## 7. Built-in nodes

Run `agentblocks list-nodes` for the live list. Each node implements
`async execute(inputs) → dict` and a `get_schema()` classmethod. A summary:

| Node | Key config | Outputs |
|---|---|---|
| `http_request` | `url`, `method`, `headers`, `body` | `status_code`, `headers`, `data` |
| `llm_call` | `provider`, `model`, `prompt`, `system_prompt` | `response`, `model`, `usage` |
| `web_scraper` | `url`, `extract` (text/links/raw) | `text`/`links`/`content`, `url` |
| `transform` | `operation`, `fields`, `mapping`, `condition` | varies |
| `regex` | `pattern`, `operation` | `matches`/`match`/`result`/`parts` |
| `csv_processor` | `operation`, `delimiter`, `field`, `value` | `rows`/`csv` |
| `json_path` | `path`, `default` | `result` |
| `text_processor` | `operation` (13 ops) | varies |
| `hash` | `algorithm` | `hash`, `algorithm`, `length` |
| `base64` | `operation` (encode/decode) | `result` |
| `template` | `template` (Jinja2 string) | `result` |
| `timestamp` | `operation` (now/add/parse/diff) | `timestamp`, `epoch`, `iso` |
| `math` | `operation`, `a`, `b` | `result` |
| `aggregate` | `operation`, `key`, `reverse` | `items`, `count` |
| `conditional` | `condition_type`, `field`, `value` | `branch`, `condition_met`, `input_value` |
| `switch` | `field`, `cases`, `default` | `branch`, `value`, `matched` |
| `loop` | `loop_type`, range/while/foreach config | `results`, `count`, `items` |
| `delay` | `seconds` | `delayed` |
| `file_io` | `operation`, `path`, `content` | varies by op |
| `shell_command` | `command`, `timeout`, `shell` | `stdout`, `stderr`, `exit_code`, `success` |
| `env_var` | `name`/`names`/`prefix`, `default` | `value` |
| `self_heal` | `command`, `auto_accept`, `language_hint` | `fixed`, `fault_category`, `session_id` |

For full per-node config + output schemas, hit `GET /api/nodes` on the web
server, or read the source — every node is a single file under
`agentblocks/nodes/builtin/`.

---

## 8. LLM providers

### Five providers via a unified abstraction

| Provider | Class | Auth |
|---|---|---|
| `ollama` | `OllamaProvider` | none (local server, default `http://localhost:11434`) |
| `openai` | `OpenAICompatibleProvider` | `OPENAI_API_KEY` env or `config.api_key` |
| `groq` | `OpenAICompatibleProvider` | `GROQ_API_KEY` env (Groq is OpenAI-compatible) |
| `anthropic` | `AnthropicProvider` | `ANTHROPIC_API_KEY` env |
| `bedrock` | direct boto3 (in `llm.py`) | AWS credentials (requires `[aws]` extra) |

The `llm_call` node delegates to `agentblocks.heal.providers` — the same
provider abstraction the heal pipeline uses. So fixing or improving one
fixes both.

### API key resolution priority

```
1. node.config.api_key
2. settings.heal.{provider}_api_key  (from ~/.agentblocks/config.yaml)
3. environment variable {PROVIDER}_API_KEY
```

Falls back to `ValueError("No API key configured for ...")` if none set.

### Token usage tracking

Every provider tracks cumulative tokens via `provider.total_usage`. The
`llm_call` node exposes them per-call as `usage.input_tokens` /
`usage.output_tokens`. Sum them across nodes with a `math` node if you
need workflow-level cost analysis.

---

## 9. Logging, history, metrics

### Two files written per execution

```
~/.agentblocks/logs/
├── 20260508_002203_a95c47.json   # full per-run detail
├── 20260508_002235_b14f29.json   # …
└── index.json                     # cap of 100 most-recent summaries
```

Execution IDs use `YYYYMMDD_HHMMSS_<6-hex-char-suffix>` — the suffix
prevents collisions for two runs in the same wall-clock second.

### CLI commands that read these

```
agentblocks history --limit 10            # reads index.json (fast)
agentblocks logs <id>                     # reads <id>.json (full detail)
agentblocks metrics --days 7              # full directory scan, aggregates
```

### Metrics aggregation

`MetricsCollector.get_execution_stats(days=N)` computes:

- Total executions / successful / failed / success rate
- Average duration (running mean over runs)
- Per-workflow stats: executions, success rate, avg duration
- Per-node-type stats: especially useful for finding bottlenecks
  (LLM calls dwarf everything else)
- Daily execution counts
- Recent error summaries

Because metrics scans every `*.json` file, it gets slower with thousands of
runs. There's no automatic log rotation — clean up manually with `find`
if you accumulate too many.

---

## 10. Scheduling and versioning

### Cron-based scheduling

```bash
agentblocks schedule daily-report workflow.yaml "0 9 * * *"
agentblocks schedules                    # list all
agentblocks unschedule daily-report      # remove
agentblocks run-scheduler                # start daemon (polls every 30s)
```

Schedules persist to `~/.agentblocks/schedules/schedules.json`. Each entry
tracks `next_run` (computed via `croniter`), `last_run`, and `run_count`.

The daemon is a single-process polling loop with 30s resolution — fine for
hourly/daily, jittery at minute granularity. No retries on failure, no per-
schedule logs (scheduled runs show up in the regular execution log).

### Git-backed versioning

```bash
agentblocks save workflow.yaml -m "Added error handling"
agentblocks versions my-workflow --limit 10
agentblocks restore my-workflow abc1234
```

Workflows live in a real git repo at `~/.agentblocks/workflows/`. The CLI
just wraps `git` subprocess calls. `restore` is forward-only — it creates
a new commit with the old content rather than rewriting history — and
**also syncs the restored content back to your local working directory** so
the two stay in sync.

The web UI's `POST /api/workflows/{name}` also commits, matching CLI
behavior.

---

## 11. Web UI

`agentblocks web` → `http://localhost:8000`. Six pages, all served from a
162-line FastAPI backend and ~900 lines of static HTML/JS (no build step):

| Page | URL | Description |
|---|---|---|
| Dashboard | `/` | Stats + recent executions + quick actions |
| Editor | `/editor` | YAML editor with template loader, validate, run, save |
| Visual | `/visual` | Drag-and-drop React Flow canvas |
| Workflows | `/workflows` | Browse examples and saved user workflows |
| Nodes | `/nodes` | Searchable node catalog with config docs |
| History | `/history` | Execution table with drill-down to per-node detail |

API endpoints:

```
GET    /api/nodes                  — list all node types with schemas
POST   /api/validate               — validate workflow YAML
POST   /api/execute                — execute workflow {yaml_content, inputs}
GET    /api/history                — list executions
GET    /api/history/{id}           — full execution detail
GET    /api/templates              — list built-in templates
GET    /api/examples               — list example workflows (read-only)
GET    /api/workflows              — list user-saved workflows
POST   /api/workflows/{name}       — save user workflow (commits to git)
DELETE /api/workflows/{name}       — delete user workflow
```

`/api/execute` writes the YAML to a per-request `tempfile.NamedTemporaryFile`,
runs the executor, then deletes it — avoids the v0.1 race where concurrent
requests would clobber a shared `/tmp/` file.

**Security note:** the web server has no authentication. It exposes
`shell_command`, `file_io`, etc. — never expose this to the public internet.

---

## 12. Self-heal

When a node (or any command) fails, the heal pipeline can investigate and
patch your code with an LLM agent. Three agents + an orchestrator + tools:

```
ErrorContext  →  Monitor (parse error, detect language)
              →  Diagnostician (LLM + read-only tools — investigate)
              →  Repair (LLM — generate patches)
              →  Verify (re-run the original command)
```

### The agentic loop (ReAct pattern)

`heal/core/agentic_loop.py` implements a textbook tool-using LLM loop:

```
loop while iteration < max:
    response = LLM.chat(system, messages, tools=tool_schemas)
    tool_calls = extract_tool_calls(response)
    if no tool calls:
        return final response       # LLM decided it's done
    for call in tool_calls:
        result = run_tool(call.name, call.input)
    append assistant response + tool results to messages
```

### Tool sets (read-only vs. write)

| Agent | Tools | Why |
|---|---|---|
| Diagnostician | read_file, list_directory, search_files, run_command, git_inspect, check_dependencies | Read-only investigation |
| Repair | file_reader, search_files, **patch_file** | Only Repair can write |

This separation is structural: diagnosis is investigation, repair is action.

### The closed-loop retry

With `--retry`, the orchestrator can roll back a failed patch, re-run the
command, build a new ErrorContext that includes "previous diagnosis was X
and it didn't work — try something else", and try again up to
`max_retry_attempts`.

### `.healix.bak` backups

Every patched file gets a sibling `.healix.bak`. `agentblocks heal rollback`
walks the working dir for these and restores them all.

### Detectors (per-language error parsers)

`heal/detectors/` has 7 language detectors — Python, JavaScript, Go, Rust,
Bash, Java, C++. Each one declares command prefixes (`python`, `python3`,
`pytest` → Python detector) and regex patterns to extract `error_type` and
`error_message`. The dispatcher prefers the command-matched detector first,
then falls back to all of them.

### Two integration points with workflows

```yaml
# Option 1: per-run flag
agentblocks run workflow.yaml --self-heal

# Option 2: explicit node in the workflow
- id: heal_if_failed
  type: self_heal
  inputs:
    - from: run_etl.stdout
    - from: run_etl.stderr
    - from: run_etl.exit_code
```

Both go through the same `Orchestrator`. See `examples/heal_workflow.yaml`.

---

## 13. Custom nodes

Drop a `.py` file in `~/.agentblocks/nodes/` and it's auto-discovered on
every CLI invocation via `inspect.getmembers` scan for `Node` subclasses.

```python
from agentblocks.engine.node import Node

class MyNode(Node):
    node_type = "my-node"        # used as `type:` in YAML

    async def execute(self, inputs):
        # self.config = the YAML config block
        # inputs = resolved upstream data + config (after templating)
        return {"result": ...}

    @classmethod
    def get_schema(cls):
        return {
            "type": "my-node",
            "description": "What it does",
            "config": {...},
            "inputs": [...],
            "outputs": [...],
        }
```

`agentblocks create-node my-node` scaffolds the file. See
`examples/custom_nodes/word_freq.py` for a more complete example.

**Limitations:**
- Restart required after editing — Python module cache.
- No dependency manifest. If your node imports `pandas`, the user needs
  pandas installed too.
- Schema is informational, not enforced.
- `execute` must be `async def`.

---

## 14. Project layout

```
AgentBlocks/
├── agentblocks/                 # The package
│   ├── cli/
│   │   ├── main.py              # Click CLI — top-level commands
│   │   └── heal_commands.py     # `agentblocks heal …` subgroup
│   ├── config/
│   │   └── settings.py          # AppSettings (~/.agentblocks/config.yaml)
│   ├── engine/
│   │   ├── node.py              # Node base class + NodeLimits
│   │   ├── registry.py          # Auto-discovers builtin + custom nodes
│   │   ├── executor.py          # DAG executor (parallel by default)
│   │   ├── templating.py        # {{node.path}} substitution
│   │   ├── conditions.py        # Shared condition evaluator
│   │   ├── logger.py            # Per-execution JSON logs
│   │   ├── metrics.py           # Aggregated stats from logs
│   │   ├── scheduler.py         # Cron daemon
│   │   └── version_control.py   # Git-backed workflow versioning
│   ├── nodes/builtin/           # 22 node implementations
│   ├── templates/               # 4 starter workflow templates
│   ├── heal/                    # Self-healing subsystem
│   │   ├── core/                #   Orchestrator, agentic loop, session
│   │   ├── agents/              #   Monitor / Diagnostician / Repair
│   │   ├── detectors/           #   Per-language error parsers
│   │   ├── providers/           #   LLM provider abstractions
│   │   ├── tools/               #   File reader, grep, patcher, …
│   │   ├── models/              #   ErrorContext, DiagnosisReport, RepairPlan
│   │   ├── prompts/             #   System prompts
│   │   └── ui/                  #   Rich panels, diff display
│   └── web/
│       ├── backend/app.py       # FastAPI server (162 lines)
│       └── frontend/            # Static SPA + React Flow editor
├── examples/                    # 16 runnable example workflows
│   ├── *.yaml                   #   github_workflow, conditional, loop, while_loop, …
│   ├── fixtures/                #   pipeline.py, users.csv (used by examples & tests)
│   └── custom_nodes/            #   word_freq.py — reference custom node
├── tests/                       # pytest suite
│   ├── test_executor.py         #   parallel / switch / foreach / while / templating
│   ├── test_logger.py           #   ID uniqueness
│   ├── test_diagnostician.py    #   heal — diagnostician agent
│   ├── test_repair.py           #   heal — repair agent
│   ├── test_monitor.py          #   heal — monitor + PTY proxy
│   ├── test_detectors.py        #   per-language error parsers
│   ├── test_providers.py        #   LLM provider abstractions
│   ├── test_tools.py            #   heal tools
│   └── test_config.py           #   AppSettings
├── evaluation/                  # Benchmarking scripts (heal accuracy & timing)
├── pyproject.toml               # Package config; entry point at agentblocks.cli.main:cli
├── README.md                    # Quick start + user guide
├── DOCS.md                      # This file
└── CHANGELOG.md                 # Version history
```

State that lives outside the repo:

```
~/.agentblocks/
├── config.yaml                  # heal provider, model, settings
├── logs/                        # per-execution JSON logs
├── nodes/                       # user custom nodes (auto-loaded)
├── workflows/                   # git-versioned saved workflows
└── schedules/schedules.json     # scheduled workflow definitions
```

---

## 15. Known issues

- **Heal CLI path quoting in `--retry` mode.** The closed-loop retry feeds
  `subprocess.run(error_ctx.command, shell=True, cwd=working_dir)` — should
  always work because the user invoked the same command, but exotic shell
  escapes haven't been exhaustively tested.
- **Visual editor config modal** intermittently fails to open due to React
  Flow event handling conflicts with the modal overlay. Workaround: use
  the YAML editor at `/editor`.
- **Web scraper SSL.** Fails on systems without proper SSL certificate
  bundles. Use a library-level `verify=False` workaround if you must.
- **Regex YAML escaping.** Backslashes need double-escaping (`\\\\d+` for
  `\d+`) — that's just YAML, not an AgentBlocks bug.
- **Pre-existing test failure** in
  `tests/test_detectors.py::TestGoDetector::test_compile_error` — the Go
  detector returns `UndefinedError` while the test expected `CompileError`.
  Untouched in v0.3.0; flagged for future work.
- **Single-process scheduler.** No distributed scheduling, no leader
  election. If the host dies, scheduled runs don't fire.
- **`while` loop has no condition introspection.** The body's combined
  output is the only thing the stop condition can read; you can't reach
  back into upstream nodes' history. Fine for typical use but worth knowing.

---

## 16. Future work

1. **Sub-workflows** — let a node reference another YAML workflow for
   composability.
2. **Checkpointing** — save state after each node so failed workflows can
   resume from the last successful step.
3. **LLM workflow generation** — `agentblocks generate "describe what you
   want"` produces YAML via LLM.
4. **Webhook triggers** — start workflows via incoming HTTP requests.
5. **Parallel map** — run a sub-workflow for each item in a list with
   configurable concurrency.
6. **Streaming LLM output** — stream responses to terminal/web UI in
   real-time.
7. **Secret management** — `agentblocks secrets set KEY` for encrypted
   secret storage instead of env vars.
8. **Log rotation** — auto-clean old execution logs by age or count.
9. **Distributed scheduler** — leader election, retry semantics, per-
   schedule logs.

---

## Appendix: end-to-end of a single workflow run

When you type `agentblocks run github_workflow.yaml`:

```
1. Click invokes cli.main:run
2. Registry discovers builtin + custom nodes (cached for the process)
3. WorkflowExecutor.__init__ loads YAML, creates ExecutionLogger
4. resolve_workflow_inputs() reads --input flags, applies defaults,
   prompts interactively for any missing required inputs
5. _build_graph() instantiates each Node class with its config
6. logger.start_execution() — writes opening log entry
7. _get_execution_levels() computes parallel groups
8. For each level:
   • Filter out skipped + loop-body nodes
   • If parallel: asyncio.gather(*[execute_node(n) for n in level])
   • Else: sequential await loop
   • For each conditional/switch in level: cascade skip downstream
   • For each loop in level: run its body sub-pipeline
9. Inside _execute_node: substitute {{...}} placeholders in config →
   execute() → store in self.results → log_node_end
10. logger.end_execution() — writes <id>.json + updates index.json
11. CLI prints results as JSON
```
