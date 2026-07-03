"""
Healix Detector Benchmark — genuine stress test of the detection layer.

Tests four dimensions the existing benchmark ignores:
  1. Multi-language  — Go, Rust, Java, JS, C++, Bash, Python canonical errors
  2. Chunk stress    — traceback fed in tiny PTY chunks (1, 4, 16, 64 bytes)
  3. Noise burial    — error buried after N lines of normal output (10, 50, 200)
  4. False positives — output that looks like an error but isn't

Each test case specifies:
  - label         : human-readable name
  - command       : the binary that ran (controls language routing)
  - output        : the raw terminal text to feed
  - expect_detect : True/False
  - expect_type   : expected error_type string (None if expect_detect=False)
  - expect_lang   : expected detected language (None if expect_detect=False)
  - chunk_size    : feed in chunks of this many bytes (None = feed all at once)
  - dimension     : which test dimension this belongs to
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from agentblocks.heal.agents.monitor import MonitorAgent


# ─────────────────────────────────────────────────────────────
# DIMENSION 1: Multi-language canonical errors
# ─────────────────────────────────────────────────────────────

PYTHON_TRACEBACK = """\
Traceback (most recent call last):
  File "pipeline.py", line 12, in <module>
    result = df["temperature"].mean()
  File "/usr/lib/python3/pandas/core/frame.py", line 3505, in __getitem__
    raise KeyError(key)
KeyError: 'temperature'
"""

GO_PANIC = """\
goroutine 1 [running]:
main.divide(...)
        /home/user/main.go:8
main.main()
        /home/user/main.go:14 +0x3c
panic: runtime error: integer divide by zero

goroutine 1 [running]:
main.divide(0x0)
        /home/user/main.go:8 +0x11
main.main()
        /home/user/main.go:14 +0x2f
exit status 2
"""

RUST_PANIC = """\
thread 'main' panicked at 'index out of bounds: the len is 3 but the index is 5':
src/main.rs:4:20
note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace
"""

JAVA_EXCEPTION = """\
Exception in thread "main" java.lang.NullPointerException: Cannot invoke method length() on null
	at com.example.Main.processString(Main.java:15)
	at com.example.Main.main(Main.java:8)
"""

JS_TYPEERROR = """\
/home/user/app.js:5
  return obj.name.toUpperCase();
             ^

TypeError: Cannot read properties of undefined (reading 'name')
    at processUser (/home/user/app.js:5:14)
    at Object.<anonymous> (/home/user/app.js:10:1)
    at Module._compile (node:internal/modules/cjs/loader:1364:14)
"""

CPP_SEGFAULT = """\
./build/myapp: line 1: Segmentation fault      (core dumped) ./build/myapp
"""

CPP_COMPILE_ERROR = """\
src/main.cpp:12:5: error: use of undeclared identifier 'result'
    result = compute(x);
    ^
1 error generated.
"""

BASH_COMMAND_NOT_FOUND = """\
pipeline.sh: line 4: activate: command not found
"""

RUST_COMPILE_ERROR = """\
error[E0425]: cannot find value `reslt` in this scope
  --> src/main.rs:8:9
   |
8  |     let reslt = compute();
   |         ^^^^^ help: a local variable with a similar name exists: `result`
"""

GO_COMPILE_ERROR = """\
./main.go:10:2: undefined: fmt.Prntln
"""

JS_MODULE_NOT_FOUND = """\
Error: Cannot find module 'express'
Require stack:
- /home/user/app.js
    at Function.Module._resolveFilename (node:internal/modules/cjs/loader:1039:15)
    at Function.Module._load (node:internal/modules/cjs/loader:885:27)
"""

MULTI_LANGUAGE_CASES = [
    {
        "label": "Python: KeyError traceback",
        "command": "python3 pipeline.py",
        "output": PYTHON_TRACEBACK,
        "expect_detect": True,
        "expect_type": "KeyError",
        "expect_lang": "python",
        "chunk_size": None,
        "dimension": "multi-language",
    },
    {
        "label": "Python: ModuleNotFoundError",
        "command": "python3 app.py",
        "output": "Traceback (most recent call last):\n  File \"app.py\", line 1\nModuleNotFoundError: No module named 'pandas'\n",
        "expect_detect": True,
        "expect_type": "ModuleNotFoundError",
        "expect_lang": "python",
        "chunk_size": None,
        "dimension": "multi-language",
    },
    {
        "label": "Go: panic with goroutine trace",
        "command": "go run main.go",
        "output": GO_PANIC,
        "expect_detect": True,
        "expect_type": "panic",
        "expect_lang": "go",
        "chunk_size": None,
        "dimension": "multi-language",
    },
    {
        "label": "Go: compile error (undefined)",
        "command": "go run main.go",
        "output": GO_COMPILE_ERROR,
        "expect_detect": True,
        "expect_type": "UndefinedError",
        "expect_lang": "go",
        "chunk_size": None,
        "dimension": "multi-language",
    },
    {
        "label": "Rust: panic (old format)",
        "command": "cargo run",
        "output": RUST_PANIC,
        "expect_detect": True,
        "expect_type": "panic",
        "expect_lang": "rust",
        "chunk_size": None,
        "dimension": "multi-language",
    },
    {
        "label": "Rust: compile error",
        "command": "cargo build",
        "output": RUST_COMPILE_ERROR,
        "expect_detect": True,
        "expect_type": "CompileError",
        "expect_lang": "rust",
        "chunk_size": None,
        "dimension": "multi-language",
    },
    {
        "label": "Java: NullPointerException stack trace",
        "command": "java -cp . Main",
        "output": JAVA_EXCEPTION,
        "expect_detect": True,
        "expect_type": "NullPointerException",
        "expect_lang": "java",
        "chunk_size": None,
        "dimension": "multi-language",
    },
    {
        "label": "JavaScript: TypeError stack trace",
        "command": "node app.js",
        "output": JS_TYPEERROR,
        "expect_detect": True,
        "expect_type": "TypeError",
        "expect_lang": "javascript",
        "chunk_size": None,
        "dimension": "multi-language",
    },
    {
        "label": "JavaScript: Cannot find module",
        "command": "node app.js",
        "output": JS_MODULE_NOT_FOUND,
        "expect_detect": True,
        "expect_type": "ModuleNotFoundError",
        "expect_lang": "javascript",
        "chunk_size": None,
        "dimension": "multi-language",
    },
    {
        "label": "C++: segfault",
        "command": "g++ -o app main.cpp",
        "output": CPP_SEGFAULT,
        "expect_detect": True,
        "expect_type": "SegmentationFault",
        "expect_lang": "c++",
        "chunk_size": None,
        "dimension": "multi-language",
    },
    {
        "label": "C++: compile error",
        "command": "g++ -o app main.cpp",
        "output": CPP_COMPILE_ERROR,
        "expect_detect": True,
        "expect_type": "CompileError",
        "expect_lang": "c++",
        "chunk_size": None,
        "dimension": "multi-language",
    },
    {
        "label": "Bash: command not found",
        "command": "bash pipeline.sh",
        "output": BASH_COMMAND_NOT_FOUND,
        "expect_detect": True,
        "expect_type": "CommandNotFoundError",
        "expect_lang": "bash",
        "chunk_size": None,
        "dimension": "multi-language",
    },
]


# ─────────────────────────────────────────────────────────────
# DIMENSION 2: Chunk stress — same traceback, tiny PTY chunks
# ─────────────────────────────────────────────────────────────

CHUNK_STRESS_CASES = [
    {
        "label": f"Chunk stress: {size}-byte chunks",
        "command": "python3 pipeline.py",
        "output": PYTHON_TRACEBACK,
        "expect_detect": True,
        "expect_type": "KeyError",
        "expect_lang": "python",
        "chunk_size": size,
        "dimension": "chunk-stress",
    }
    for size in [1, 4, 16, 64, 256]
]

# Also test Go panic in tiny chunks (multi-line, no Python-style header)
CHUNK_STRESS_CASES += [
    {
        "label": f"Chunk stress Go panic: {size}-byte chunks",
        "command": "go run main.go",
        "output": GO_PANIC,
        "expect_detect": True,
        "expect_type": "panic",
        "expect_lang": "go",
        "chunk_size": size,
        "dimension": "chunk-stress",
    }
    for size in [1, 16, 64]
]

# Java exception in tiny chunks
CHUNK_STRESS_CASES += [
    {
        "label": f"Chunk stress Java NPE: {size}-byte chunks",
        "command": "java -cp . Main",
        "output": JAVA_EXCEPTION,
        "expect_detect": True,
        "expect_type": "NullPointerException",
        "expect_lang": "java",
        "chunk_size": size,
        "dimension": "chunk-stress",
    }
    for size in [1, 16]
]


# ─────────────────────────────────────────────────────────────
# DIMENSION 3: Noise burial — error after N lines of normal output
# ─────────────────────────────────────────────────────────────

def _make_noisy_output(n_lines: int, error: str) -> str:
    noise = "\n".join(
        f"[INFO] Processing record {i}: value={i*1.5:.2f}, status=ok" for i in range(n_lines)
    )
    return noise + "\n" + error

NOISE_CASES = [
    {
        "label": f"Noise burial: Python error after {n} normal lines",
        "command": "python3 pipeline.py",
        "output": _make_noisy_output(n, PYTHON_TRACEBACK),
        "expect_detect": True,
        "expect_type": "KeyError",
        "expect_lang": "python",
        "chunk_size": None,
        "dimension": "noise-burial",
    }
    for n in [10, 50, 100, 200]
]

NOISE_CASES += [
    {
        "label": f"Noise burial: Go panic after {n} normal lines",
        "command": "go run main.go",
        "output": _make_noisy_output(n, GO_PANIC),
        "expect_detect": True,
        "expect_type": "panic",
        "expect_lang": "go",
        "chunk_size": None,
        "dimension": "noise-burial",
    }
    for n in [50, 200]
]

# ANSI escape sequences wrapping the error
ANSI_ERROR = (
    "\x1b[32m[INFO] Build complete\x1b[0m\n"
    "\x1b[33m[WARN] Cache miss\x1b[0m\n"
    + PYTHON_TRACEBACK
    + "\x1b[31m[FATAL] Exiting\x1b[0m\n"
)

NOISE_CASES += [
    {
        "label": "ANSI escape sequences around Python traceback",
        "command": "python3 pipeline.py",
        "output": ANSI_ERROR,
        "expect_detect": True,
        "expect_type": "KeyError",
        "expect_lang": "python",
        "chunk_size": None,
        "dimension": "noise-burial",
    }
]


# ─────────────────────────────────────────────────────────────
# DIMENSION 4: False positives — must NOT trigger detection
# ─────────────────────────────────────────────────────────────

FALSE_POSITIVE_CASES = [
    {
        "label": "FP: log line saying 'no errors found'",
        "command": "python3 pipeline.py",
        "output": "[2026-04-05 12:00:01] Scan complete. No errors found. 0 warnings.\n",
        "expect_detect": False,
        "expect_type": None,
        "expect_lang": None,
        "chunk_size": None,
        "dimension": "false-positive",
    },
    {
        "label": "FP: Python comment mentioning KeyError",
        "command": "python3 pipeline.py",
        "output": (
            "Running pipeline...\n"
            "# This code handles KeyError from missing columns\n"
            "Done. 1000 rows processed.\n"
        ),
        "expect_detect": False,
        "expect_type": None,
        "expect_lang": None,
        "chunk_size": None,
        "dimension": "false-positive",
    },
    {
        "label": "FP: test suite reporting error count",
        "command": "pytest tests/",
        "output": (
            "collected 42 items\n"
            ".......................................\n"
            "42 passed, 0 errors in 3.21s\n"
        ),
        "expect_detect": False,
        "expect_type": None,
        "expect_lang": None,
        "chunk_size": None,
        "dimension": "false-positive",
    },
    {
        "label": "FP: error in a string literal printed to stdout",
        "command": "python3 pipeline.py",
        "output": (
            "Processing...\n"
            "Message: 'KeyError: temperature' was previously logged\n"
            "Pipeline complete.\n"
        ),
        "expect_detect": False,
        "expect_type": None,
        "expect_lang": None,
        "chunk_size": None,
        "dimension": "false-positive",
    },
    {
        "label": "FP: grep output containing error patterns",
        "command": "bash search.sh",
        "output": (
            "pipeline.py:45:    except KeyError:\n"
            "pipeline.py:46:        print('KeyError handled')\n"
            "utils.py:12:    # TypeError is caught upstream\n"
        ),
        "expect_detect": False,
        "expect_type": None,
        "expect_lang": None,
        "chunk_size": None,
        "dimension": "false-positive",
    },
    {
        "label": "FP: successful build with 'error' in project name",
        "command": "cargo build",
        "output": (
            "   Compiling error-handling-demo v0.1.0\n"
            "    Finished dev [unoptimized + debuginfo] target(s) in 2.31s\n"
        ),
        "expect_detect": False,
        "expect_type": None,
        "expect_lang": None,
        "chunk_size": None,
        "dimension": "false-positive",
    },
    {
        "label": "FP: JavaScript console.error call in normal output",
        "command": "node app.js",
        "output": (
            "Server started on port 3000\n"
            "console.error is available for debugging\n"
            "All routes registered successfully\n"
        ),
        "expect_detect": False,
        "expect_type": None,
        "expect_lang": None,
        "chunk_size": None,
        "dimension": "false-positive",
    },
]


# ─────────────────────────────────────────────────────────────
# Runner
# ─────────────────────────────────────────────────────────────

ALL_CASES = MULTI_LANGUAGE_CASES + CHUNK_STRESS_CASES + NOISE_CASES + FALSE_POSITIVE_CASES


def _feed(monitor: MonitorAgent, text: str, chunk_size: int | None):
    """Feed output to monitor, either all at once or in chunks."""
    if chunk_size is None:
        monitor.feed(text)
        return
    for i in range(0, len(text), chunk_size):
        monitor.feed(text[i:i + chunk_size])


def run_benchmark(output_file="evaluation/detector_results.json"):
    results = []
    passed = 0
    failed = 0

    dim_stats: dict[str, dict] = {}

    print(f"\nHealix Detector Benchmark — {len(ALL_CASES)} test cases\n")
    print(f"  {'#':<4} {'Dimension':<16} {'Label':<55} {'Result'}")
    print(f"  {'-'*100}")

    for i, case in enumerate(ALL_CASES):
        monitor = MonitorAgent(sensitivity="medium")
        monitor.track_command(case["command"])
        _feed(monitor, case["output"], case.get("chunk_size"))
        error_ctx = monitor.consume_error()

        detected = error_ctx is not None
        detected_type = error_ctx.error_type if error_ctx else None
        detected_lang = error_ctx.detected_language if error_ctx else None

        # Evaluate
        if case["expect_detect"] is False:
            ok = not detected
            result_str = "✅ PASS (no FP)" if ok else f"❌ FAIL (false positive: {detected_type})"
        else:
            type_ok = detected_type == case["expect_type"]
            lang_ok = detected_lang == case["expect_lang"]
            ok = detected and type_ok and lang_ok
            if ok:
                result_str = "✅ PASS"
            elif not detected:
                result_str = "❌ FAIL (missed)"
            elif not type_ok:
                result_str = f"❌ FAIL (type: got {detected_type}, want {case['expect_type']})"
            else:
                result_str = f"❌ FAIL (lang: got {detected_lang}, want {case['expect_lang']})"

        if ok:
            passed += 1
        else:
            failed += 1

        dim = case["dimension"]
        if dim not in dim_stats:
            dim_stats[dim] = {"pass": 0, "fail": 0}
        dim_stats[dim]["pass" if ok else "fail"] += 1

        label = case["label"][:54]
        print(f"  {i+1:<4} {dim:<16} {label:<55} {result_str}")

        results.append({
            "label": case["label"],
            "dimension": dim,
            "command": case["command"],
            "chunk_size": case.get("chunk_size"),
            "expect_detect": case["expect_detect"],
            "expect_type": case["expect_type"],
            "expect_lang": case["expect_lang"],
            "detected": detected,
            "detected_type": detected_type,
            "detected_lang": detected_lang,
            "pass": ok,
        })

    # Summary
    total = len(ALL_CASES)
    print(f"\n{'='*65}")
    print(f"  DETECTOR BENCHMARK — SUMMARY")
    print(f"{'='*65}")
    print(f"  Total:   {total}   Passed: {passed}   Failed: {failed}   ({passed/total:.1%})")
    print(f"\n  {'Dimension':<20} {'Pass':>5} {'Fail':>5} {'Rate':>6}")
    print(f"  {'-'*36}")
    for dim, s in dim_stats.items():
        t = s["pass"] + s["fail"]
        print(f"  {dim:<20} {s['pass']:>5} {s['fail']:>5} {s['pass']/t:>6.0%}")

    if failed > 0:
        print(f"\n  Failed cases:")
        for r in results:
            if not r["pass"]:
                print(f"    [{r['dimension']}] {r['label']}")
                print(f"      expected: detect={r['expect_detect']} type={r['expect_type']} lang={r['expect_lang']}")
                print(f"      got:      detect={r['detected']} type={r['detected_type']} lang={r['detected_lang']}")

    Path(output_file).write_text(json.dumps(results, indent=2))
    print(f"\n  Results saved → {output_file}")
    return results


if __name__ == "__main__":
    run_benchmark()
