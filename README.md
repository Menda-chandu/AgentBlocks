# AgentBlocks 🧩

A YAML-driven workflow engine with built-in self-healing. Define a chain of
steps — fetch an API, branch on a result, call an LLM, save a file — and the
engine handles execution order, parallelism, retries, conditional skipping,
loop iteration, and logging. When a step fails, the optional heal pipeline
can investigate the error with an LLM agent and patch your code.

It sits between heavyweight orchestrators (Airflow, Prefect — too much infra)
and LLM-only frameworks (LangChain, AutoGen — too LLM-specific). One
lightweight tool that handles HTTP, file I/O, LLM orchestration, conditionals,
loops, and self-healing.

```
                ┌─────────────────────────┐
                │  CLI  /  Web UI          │
                └─────────────┬───────────┘
                              │
                ┌─────────────▼───────────┐
                │    WorkflowExecutor     │   parses YAML, builds DAG, runs nodes
                └─────────────┬───────────┘
                              │
        ┌─────────────────────┼─────────────────────┐
        │                     │                     │
   ┌────▼────┐          ┌─────▼─────┐         ┌─────▼─────┐
   │ 22 Node │          │  Logger   │         │ Heal Sub  │
   │ classes │          │ Metrics   │         │  agents   │
   └─────────┘          └───────────┘         └───────────┘
```

## Install

```bash
git clone <repo>
cd AgentBlocks
pip install -e .
```

Optional extras:
```bash
pip install -e ".[aws]"    # Bedrock support
pip install -e ".[dev]"    # pytest, black, ruff
```

## Quick start

```bash
agentblocks init my-workflow                              # scaffold a YAML
agentblocks run my-workflow.yaml                          # run it
agentblocks run my-workflow.yaml -i username=torvalds     # with inputs
agentblocks run my-workflow.yaml --sequential             # disable parallelism
```

Missing required inputs are prompted interactively.

## Workflow format

Every workflow is a YAML file with three sections — `inputs`, `nodes`, `edges`.

```yaml
workflow:
  name: github-lookup

  inputs:
    - name: username
      type: string
      description: GitHub user to look up
      default: torvalds

  nodes:
    - id: fetch
      type: http_request
      config:
        url: "https://api.github.com/users/{{inputs.username}}"
        method: GET

    - id: report
      type: template
      config:
        template: "{{ data.name }} has {{ data.followers }} followers"
      inputs:
        - from: fetch.data

  edges:
    - from: fetch
      to: report
```

### Data flow

| Mechanism | Example | What happens |
|---|---|---|
| Templates | `"https://api.github.com/users/{{inputs.username}}"` | Inline `{{node.deep.path}}` substitution in any config string. Walks dotted paths. |
| `from:` references | `inputs: [{ from: fetch.data }]` | Merges the entire upstream node's result dict into this node's inputs. |
| Workflow inputs | `{{inputs.<name>}}` | User-provided values via `-i key=value` or interactive prompt. |

### Edges and execution order

Edges define the DAG. The executor topologically sorts nodes into **levels**;
nodes at the same level run **in parallel** via `asyncio.gather()`. Pass
`--sequential` to disable for deterministic debugging.

### Conditional branching

```yaml
- id: check
  type: conditional
  config:
    condition_type: greater_than
    field: data.followers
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

After the conditional executes, edges with a `branch:` field that doesn't
match the result mark their target — and everything downstream — as skipped.
The same skip cascade applies to `switch` (multi-way branching).

### Loops

Three loop types:

- `range` — iterate over `start`/`end`/`step` integers
- `foreach` — iterate over an `items` array fed in via `inputs:`
- `while` — iterate until a stop condition becomes false (bounded by
  `max_iterations`, default 100)

Inside the body, `{{loop_id.item}}` is the current value and
`{{loop_id.index}}` is the iteration counter. After all iterations finish,
each body node's result becomes a list of per-iteration outputs.

## Built-in nodes (22)

| Category | Type | Description |
|---|---|---|
| Network | `http_request` | HTTP via httpx (GET/POST/PUT/DELETE/PATCH) |
| Network | `web_scraper` | Scrape pages — text, links, or raw HTML |
| AI | `llm_call` | Ollama, OpenAI, Anthropic, Groq, Bedrock |
| AI | `self_heal` | Diagnose and repair a command failure with the heal pipeline |
| Data | `transform` | passthrough, extract, map, filter, json_parse, json_stringify |
| Data | `regex` | match, find_all, replace, split |
| Data | `csv_processor` | parse, to_csv, filter |
| Data | `json_path` | dotted-path query into nested JSON |
| Data | `text_processor` | upper, lower, trim, split, join, replace, truncate, word_count, … |
| Data | `hash` | md5, sha1, sha256, sha512 |
| Data | `base64` | encode, decode |
| Data | `template` | render Jinja2 templates |
| Data | `timestamp` | now, add, parse, diff |
| Data | `math` | add/subtract/…/sum/avg/min/max/count |
| Data | `aggregate` | sort, deduplicate, group_by, flatten, reverse, slice |
| Flow | `conditional` | 2-way branching with 12 condition types |
| Flow | `switch` | N-way branching by case |
| Flow | `loop` | range / foreach / while |
| Flow | `delay` | pause for N seconds |
| System | `file_io` | read, write, append, delete, list |
| System | `shell_command` | run a shell command, capture stdout/stderr/exit |
| System | `env_var` | read environment variables |

`agentblocks list-nodes` prints them with descriptions.
`agentblocks list-nodes` + the `/api/nodes` endpoint return the JSON schema
for each.

## CLI commands

```
agentblocks init <name>                          Scaffold a workflow
agentblocks run <file> [options]                 Execute a workflow
  -i, --input key=value                            Pass workflow inputs (repeatable)
  --parallel / --sequential                        Execution mode (default: parallel)
  --self-heal                                      Invoke heal pipeline on node failure
  -o, --output <file>                              Save results to JSON
agentblocks validate <file>                      Structural validation
agentblocks list-nodes                           List node types
agentblocks create-node <name>                   Scaffold a custom node
agentblocks web [--port N] [--visual]            Start web UI (default port 8000)
agentblocks history [--limit N]                  Recent executions
agentblocks logs <execution_id>                  Per-node detail
agentblocks metrics [--days N]                   Aggregated stats
agentblocks schedule <name> <file> <cron>        Cron-schedule a workflow
agentblocks schedules                            List schedules
agentblocks unschedule <name>                    Remove a schedule
agentblocks run-scheduler                        Start the scheduler daemon
agentblocks save <file> [-m message]             Commit to version history
agentblocks versions <name> [--limit N]          Version log
agentblocks restore <name> <commit> [--to file]  Restore a version (auto-syncs local file)
agentblocks templates                            List built-in templates
agentblocks use-template <template> <name>       Create from template
agentblocks heal ...                             Self-healing subsystem (see below)
```

## Self-healing

When a node fails, the heal pipeline can diagnose and patch your code with an
LLM agent. Two ways in:

```bash
# 1. Per-run flag — heal kicks in for any node failure
agentblocks run workflow.yaml --self-heal

# 2. Standalone — diagnose any command
agentblocks heal diagnose -c "python pipeline.py"
agentblocks heal diagnose -c "python pipeline.py" --yes   # non-interactive
echo "$some_log" | agentblocks heal diagnose --stdin
agentblocks heal explain "python pipeline.py"             # read-only explainer
agentblocks heal rollback                                 # restore *.healix.bak
agentblocks heal log                                      # session history
agentblocks heal config                                   # provider setup wizard
```

Configure the heal LLM provider once with `agentblocks heal config` (writes
`~/.agentblocks/config.yaml`).

## LLM providers

Set API keys as environment variables:

```bash
export OPENAI_API_KEY="..."
export ANTHROPIC_API_KEY="..."
export GROQ_API_KEY="..."
```

Or per node:

```yaml
- id: analyze
  type: llm_call
  config:
    provider: openai             # openai | anthropic | groq | ollama | bedrock
    model: gpt-4
    system_prompt: "You are a concise tech writer."
    prompt: "Summarize: {{fetch.data}}"
    api_key: "..."               # optional override
```

Default models — openai → gpt-4, groq → llama-3.3-70b-versatile,
anthropic → claude-3-sonnet, ollama → whatever's in `~/.agentblocks/config.yaml`.

## Custom nodes

```bash
agentblocks create-node my-node
```

…scaffolds `~/.agentblocks/nodes/my-node.py`. Implement two methods:

```python
from agentblocks.engine.node import Node

class CustomNode(Node):
    node_type = "my-node"

    async def execute(self, inputs):
        return {"result": inputs.get("data", "")}

    @classmethod
    def get_schema(cls):
        return {
            "type": "my-node",
            "description": "What it does",
            "config": {},
            "inputs": [{"name": "data", "type": "string"}],
            "outputs": [{"name": "result", "type": "string"}],
        }
```

Custom nodes are auto-discovered on every CLI invocation. See
`examples/custom_nodes/word_freq.py` for a worked example (a word-frequency
counter integrated with built-in nodes in a workflow).

## Web UI

```bash
agentblocks web                  # http://localhost:8000
```

| Page | Description |
|---|---|
| `/` Dashboard | Stats, recent executions, quick actions |
| `/editor` Editor | YAML editor with template loader, validate, run, save |
| `/visual` Visual Builder | Drag-and-drop React Flow canvas |
| `/workflows` Library | Browse examples and saved workflows |
| `/nodes` Catalog | Searchable node types with config docs |
| `/history` History | Execution drill-down with per-node detail |

The web `save` button commits to the same git-backed version history as the
CLI `save` command, so workflows you save in the UI show up in
`agentblocks versions <name>`.

## Project layout

```
AgentBlocks/
├── agentblocks/                 # The package
│   ├── cli/
│   │   ├── main.py              # Click CLI — all top-level commands
│   │   └── heal_commands.py     # `agentblocks heal …` subgroup
│   ├── config/
│   │   └── settings.py          # AppSettings (~/.agentblocks/config.yaml)
│   ├── engine/
│   │   ├── node.py              # Node base class + NodeLimits
│   │   ├── registry.py          # Auto-discovers builtin + custom nodes
│   │   ├── executor.py          # DAG executor (parallel by default)
│   │   ├── templating.py        # {{node.path}} resolver
│   │   ├── conditions.py        # Shared condition evaluator
│   │   ├── logger.py            # ~/.agentblocks/logs/<id>.json
│   │   ├── metrics.py           # Aggregates logs into stats
│   │   ├── scheduler.py         # Cron daemon
│   │   └── version_control.py   # Git-backed workflow versions
│   ├── nodes/builtin/           # 22 node implementations
│   ├── templates/               # 4 starter workflow templates
│   ├── heal/                    # Self-healing subsystem
│   │   ├── core/                #   Orchestrator, agentic loop, session
│   │   ├── agents/              #   Monitor / Diagnostician / Repair
│   │   ├── detectors/           #   Per-language error parsers (7 langs)
│   │   ├── providers/           #   Ollama / OpenAI / Anthropic / Groq
│   │   ├── tools/               #   File reader, grep, patcher, …
│   │   ├── models/              #   ErrorContext, DiagnosisReport, RepairPlan
│   │   ├── prompts/             #   System prompts
│   │   └── ui/                  #   Rich panels, diff display
│   └── web/
│       ├── backend/app.py       # FastAPI server
│       └── frontend/            # Static SPA + React Flow editor
├── examples/                    # 16 runnable example workflows
│   ├── *.yaml                   #   github_workflow, conditional, loop, while_loop, …
│   ├── fixtures/                #   pipeline.py, users.csv (used by examples)
│   └── custom_nodes/            #   Reference custom-node implementations
├── tests/                       # pytest suite
│   ├── test_executor.py         # parallel, switch, foreach, while, templating
│   ├── test_logger.py           # ID uniqueness
│   └── test_*                   # heal-subsystem coverage
├── evaluation/                  # Benchmarking scripts (heal accuracy/timing)
├── pyproject.toml
├── README.md
├── DOCS.md                      # Deep-dive technical docs
└── CHANGELOG.md
```

State that lives outside the repo (per-user, created at runtime):

```
~/.agentblocks/
├── config.yaml                  # heal provider, model, settings
├── logs/                        # per-execution JSON logs
├── nodes/                       # user custom nodes (auto-loaded)
├── workflows/                   # git-versioned saved workflows
└── schedules/schedules.json     # scheduled workflow definitions
```

## Examples

`examples/` has 16 runnable workflows covering every feature:

| Example | Demonstrates |
|---|---|
| `github_workflow.yaml` | Basic HTTP → transform → file_io |
| `user_input_workflow.yaml` | `{{inputs.name}}` templating |
| `parallel_workflow.yaml` | Three concurrent HTTP calls (now actually parallel!) |
| `conditional_workflow.yaml` | 2-way branching by follower count |
| `switch_routing.yaml` | N-way branching by status code |
| `loop_workflow.yaml` | range loop over GitHub user IDs |
| `while_loop.yaml` | while loop with stop condition |
| `groq_workflow.yaml` | Groq + Llama 3.3 LLM call |
| `llm_workflow.yaml` | OpenAI summarization |
| `text_analysis.yaml` | web_scraper → text_processor |
| `data_transform.yaml` | http → json_path → csv_processor |
| `regex_and_hash.yaml` | shell → regex → hash → base64 |
| `math_and_aggregate.yaml` | loop + math + aggregate sort |
| `template_report.yaml` | Jinja2 report rendering |
| `env_and_delay.yaml` | env_var + delay + shell |
| `heal_workflow.yaml` | shell + self_heal node |

Run any of them: `agentblocks run examples/<name>.yaml`.

## Tests

```bash
pip install -e ".[dev]"
pytest tests/ -v
```

199+ tests cover the engine, the heal subsystem, providers, detectors, and
tools.

## Development

Deep-dive docs are in [`DOCS.md`](DOCS.md) — covers the execution model,
data flow internals, the heal pipeline architecture, and the web UI in detail.

## License

MIT
