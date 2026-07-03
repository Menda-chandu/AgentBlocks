"""
Healix Detector Timing & Stress Benchmark

Tests three things the previous benchmark missed:

1. TIMING — how long does detection take across chunk sizes and noise levels?
   Real concern: 1-byte chunks means thousands of feed() calls. Is it slow?

2. WINDOW OVERFLOW — the raw_window is capped at 20,000 chars and trimmed to
   15,000 when it overflows. If there's enough noise BEFORE the error, the error
   gets pushed out of the window entirely and is NEVER detected.
   Find the exact line count where detection breaks.

3. INTERLEAVED EVICTION — the real failure mode:
   Feed error LINE 1 in chunks → feed enough noise to evict line 1 from raw_window
   → feed error LINE 2. The multi-line pattern needs both lines in raw_window
   simultaneously. If line 1 is evicted before line 2 arrives, detection fails.

   This only affects errors with NO single-line fallback. Python tracebacks survive
   because `KeyError: 'temperature'` matches a single-line pattern on text_block.
   Rust new-format panics DO NOT have a single-line fallback — they are the
   vulnerable case.

   Rust new format (1.73+):
     thread 'main' panicked at index out of bounds: ...    ← line 1
     src/main.rs:4:20                                      ← line 2
   Pattern _PANIC_NEW needs BOTH lines in raw_window.
   Pattern _PANIC (old) requires quotes — won't match new format.
   No other fallback exists.
"""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from agentblocks.heal.agents.monitor import MonitorAgent

PYTHON_TRACEBACK = """\
Traceback (most recent call last):
  File "pipeline.py", line 12, in <module>
    result = df["temperature"].mean()
KeyError: 'temperature'
"""

TRACEBACK_LEN = len(PYTHON_TRACEBACK)
NOISE_LINE = "[INFO] Processing record {i}: value={v:.2f}, status=ok, checksum=verified\n"
NOISE_LINE_LEN = len(NOISE_LINE.format(i=9999, v=1.5))  # ~70 chars

# Raw window constants (from pty_proxy / monitor source)
RAW_WINDOW_MAX = 20_000
RAW_WINDOW_TRIM = 15_000


def _make_output(n_noise_lines: int, error_position: str = "after") -> str:
    """Build output with error either after or before the noise."""
    noise = "".join(NOISE_LINE.format(i=i, v=i * 1.5) for i in range(n_noise_lines))
    if error_position == "after":
        return noise + PYTHON_TRACEBACK
    else:
        return PYTHON_TRACEBACK + noise


def _run(output: str, chunk_size: int | None, command: str = "python3 pipeline.py"):
    monitor = MonitorAgent(sensitivity="medium")
    monitor.track_command(command)
    t0 = time.perf_counter()
    if chunk_size is None:
        monitor.feed(output)
    else:
        for i in range(0, len(output), chunk_size):
            monitor.feed(output[i:i + chunk_size])
    elapsed = time.perf_counter() - t0
    ctx = monitor.consume_error()
    return ctx is not None, elapsed


# ─────────────────────────────────────────────────────────────
# Part 1: Timing across chunk sizes (clean traceback, no noise)
# ─────────────────────────────────────────────────────────────

def run_timing_by_chunk(reps=50):
    print("\n── Part 1: Detection latency by chunk size (no noise, 50 reps) ──\n")
    print(f"  {'Chunk size':<18} {'Detected':>9} {'feed() calls':>13} {'Avg ms':>9} {'Min ms':>9} {'Max ms':>9}")
    print(f"  {'-'*69}")

    results = []
    for chunk_size in [None, 256, 64, 16, 4, 1]:
        n_calls = (len(PYTHON_TRACEBACK) + (chunk_size or len(PYTHON_TRACEBACK)) - 1) // (chunk_size or len(PYTHON_TRACEBACK))
        times = []
        detected = False
        for _ in range(reps):
            ok, elapsed = _run(PYTHON_TRACEBACK, chunk_size)
            detected = ok
            times.append(elapsed * 1000)  # ms

        label = f"{chunk_size}B" if chunk_size else "all-at-once"
        avg = sum(times) / len(times)
        print(f"  {label:<18} {'✅' if detected else '❌':>9} {n_calls:>13} {avg:>9.3f} {min(times):>9.3f} {max(times):>9.3f}")
        results.append({
            "chunk_size": chunk_size,
            "n_feed_calls": n_calls,
            "detected": detected,
            "avg_ms": round(avg, 4),
            "min_ms": round(min(times), 4),
            "max_ms": round(max(times), 4),
        })
    return results


# ─────────────────────────────────────────────────────────────
# Part 2: Timing vs noise level (all-at-once feed)
# ─────────────────────────────────────────────────────────────

def run_timing_by_noise(reps=20):
    print("\n── Part 2: Detection latency by noise volume (all-at-once) ──\n")
    print(f"  {'Noise lines':<14} {'Output size':>12} {'Detected':>9} {'Avg ms':>9}")
    print(f"  {'-'*48}")

    results = []
    for n in [0, 10, 50, 100, 200, 500]:
        output = _make_output(n)
        size = len(output)
        times = []
        detected = False
        for _ in range(reps):
            ok, elapsed = _run(output, None)
            detected = ok
            times.append(elapsed * 1000)
        avg = sum(times) / len(times)
        print(f"  {n:<14} {size:>12,} {'✅' if detected else '❌':>9} {avg:>9.3f}")
        results.append({
            "noise_lines": n,
            "output_bytes": size,
            "detected": detected,
            "avg_ms": round(avg, 4),
        })
    return results


# ─────────────────────────────────────────────────────────────
# Part 3: Window overflow — find where detection breaks
# The raw window trims to 15,000 chars when it exceeds 20,000.
# If ALL the noise arrives before the error, and the noise is
# large enough to push the error out of the retained 15,000 chars,
# the error is gone.
# ─────────────────────────────────────────────────────────────

def run_window_overflow():
    print("\n── Part 3: Window overflow — find detection failure threshold ──\n")
    print(f"  Raw window max: {RAW_WINDOW_MAX:,} chars  |  Trim target: {RAW_WINDOW_TRIM:,} chars")
    print(f"  Noise line length: ~{NOISE_LINE_LEN} chars")
    print(f"  Traceback length: {TRACEBACK_LEN} chars\n")

    # Theoretical overflow: noise fills window, then error is appended AFTER.
    # After overflow, window = last 15,000 chars of (noise + error).
    # Error is at the END, so it's always in the retained window.
    # Detection fails if error is at the BEGINNING and noise comes after.

    print(f"  Scenario A: error AFTER noise (error is at tail — always in window)")
    print(f"  {'Noise lines':<14} {'Noise bytes':>12} {'Window state':>20} {'Detected':>9}")
    print(f"  {'-'*59}")

    results_overflow = []
    for n in [0, 50, 100, 150, 200, 250, 300, 400, 500]:
        output = _make_output(n, error_position="after")
        noise_bytes = n * NOISE_LINE_LEN
        if noise_bytes + TRACEBACK_LEN <= RAW_WINDOW_MAX:
            window_state = "fits in window"
        elif noise_bytes > RAW_WINDOW_MAX:
            window_state = "OVERFLOW — trimmed"
        else:
            window_state = "near limit"

        ok, elapsed = _run(output, None)
        print(f"  {n:<14} {noise_bytes:>12,} {window_state:>20} {'✅' if ok else '❌ MISS':>9}")
        results_overflow.append({
            "scenario": "error_after_noise",
            "noise_lines": n, "noise_bytes": noise_bytes,
            "window_state": window_state, "detected": ok,
        })

    print(f"\n  Scenario B: error BEFORE noise (error is at head — gets trimmed out)")
    print(f"  {'Noise lines':<14} {'Noise bytes':>12} {'Window state':>20} {'Detected':>9}")
    print(f"  {'-'*59}")

    for n in [0, 50, 100, 150, 200, 250, 300, 400, 500]:
        output = _make_output(n, error_position="before")
        noise_bytes = n * NOISE_LINE_LEN
        total = noise_bytes + TRACEBACK_LEN
        if total <= RAW_WINDOW_MAX:
            window_state = "fits in window"
        elif total > RAW_WINDOW_MAX:
            # After trim, window = last 15,000 chars
            # Error is at start, noise is at end
            # If noise alone > 15,000, error is completely gone
            if noise_bytes >= RAW_WINDOW_TRIM:
                window_state = "ERROR EVICTED"
            else:
                window_state = "OVERFLOW — trimmed"
        else:
            window_state = "near limit"

        ok, elapsed = _run(output, None)
        print(f"  {n:<14} {noise_bytes:>12,} {window_state:>20} {'✅' if ok else '❌ MISS':>9}")
        results_overflow.append({
            "scenario": "error_before_noise",
            "noise_lines": n, "noise_bytes": noise_bytes,
            "window_state": window_state, "detected": ok,
        })

    return results_overflow


# ─────────────────────────────────────────────────────────────
# Part 4: Interleaved eviction — the real failure mode
#
# Feed: [noise] → [error line 1] → [noise burst > 15,000 chars] → [error line 2]
# If the noise burst between the two error lines is large enough to evict
# line 1 from raw_window, the multi-line pattern can never match.
#
# Two error types compared:
#   Python KeyError — HAS single-line fallback (KeyError: 'x' on its own line)
#   Rust new-format panic — NO single-line fallback
# ─────────────────────────────────────────────────────────────

# Rust 1.73+ panic: two lines, no single-line fallback
RUST_PANIC_LINE1 = "thread 'main' panicked at index out of bounds: the len is 3 but the index is 5:\n"
RUST_PANIC_LINE2 = "src/main.rs:4:20\n"

# Same panic but line 1 has NO trailing newline.
# The monitor skips detection entirely when there's no \n in the chunk
# (see feed(): `if "\n" not in text_chunk: return`).
# Line 1 sits in the accumulator unprocessed while the burst evicts it from raw_window.
# When line 2 arrives with \n, text_block = line1+line2 but raw_window has no line1.
# _PANIC_NEW needs line1 in raw_window — fails.
# _PANIC (old format) needs quotes — fails.
# No single-line fallback: genuine miss.
RUST_PANIC_LINE1_NO_NL = "thread 'main' panicked at index out of bounds: the len is 3 but the index is 5:"

# Python traceback split across two feeds:
# line 1 = everything up to and including the middle context
# line 2 = the final "KeyError: 'temperature'" line
PYTHON_TB_LINE1 = (
    "Traceback (most recent call last):\n"
    "  File \"pipeline.py\", line 12, in <module>\n"
    "    result = df[\"temperature\"].mean()\n"
)
PYTHON_TB_LINE2 = "KeyError: 'temperature'\n"


def _feed_interleaved(
    command: str,
    error_line1: str,
    error_line2: str,
    noise_between_lines: int,
    chunk_size: int = 64,
) -> tuple[bool, str | None]:
    """
    Feed: 50 lines noise → error_line1 → N lines noise (eviction burst) → error_line2.
    Returns (detected, error_type).
    """
    monitor = MonitorAgent(sensitivity="medium")
    monitor.track_command(command)

    # Some baseline noise before the error (realistic: process was running)
    baseline = "".join(NOISE_LINE.format(i=i, v=i * 1.5) for i in range(50))
    for i in range(0, len(baseline), chunk_size):
        monitor.feed(baseline[i:i + chunk_size])

    # Error line 1 arrives
    monitor.feed(error_line1)

    # Noise burst between the two lines — this is what evicts line 1
    burst = "".join(NOISE_LINE.format(i=i + 50, v=i * 1.5) for i in range(noise_between_lines))
    for i in range(0, len(burst), chunk_size):
        monitor.feed(burst[i:i + chunk_size])

    # Error line 2 arrives
    monitor.feed(error_line2)

    ctx = monitor.consume_error()
    return ctx is not None, (ctx.error_type if ctx else None)


def run_interleaved_eviction():
    print("\n── Part 4: Interleaved eviction (noise burst between error lines) ──\n")
    print(f"  raw_window cap={RAW_WINDOW_MAX:,}  trim_target={RAW_WINDOW_TRIM:,}  noise_line≈{NOISE_LINE_LEN} chars")
    print(f"  Eviction threshold: ~{RAW_WINDOW_TRIM // NOISE_LINE_LEN} lines between error lines\n")

    results = []

    for label, command, line1, line2 in [
        ("Python KeyError      (has single-line fallback)", "python3 pipeline.py", PYTHON_TB_LINE1,       PYTHON_TB_LINE2),
        ("Rust new panic \\n   (first noise line saves it)", "cargo run",          RUST_PANIC_LINE1,       RUST_PANIC_LINE2),
        ("Rust new panic no\\n (true eviction — no fallback)", "cargo run",        RUST_PANIC_LINE1_NO_NL, RUST_PANIC_LINE2),
    ]:
        print(f"  {label}")
        print(f"  {'Lines between':<16} {'Burst bytes':>12} {'raw_window state':>22} {'Detected':>9} {'Type':>25}")
        print(f"  {'-'*88}")

        for n_between in [0, 50, 100, 150, 209, 250, 300]:
            burst_bytes = n_between * NOISE_LINE_LEN
            # Will the burst alone fill the trim target?
            # raw_window after burst = [last 15,000 chars of burst] if burst > 20,000
            # line1 (small) is prepended before the burst, so it's gone if burst >= 15,000
            if burst_bytes == 0:
                win_state = "no eviction"
            elif burst_bytes < RAW_WINDOW_TRIM:
                win_state = "line1 survives"
            elif burst_bytes < RAW_WINDOW_MAX:
                win_state = "near threshold"
            else:
                win_state = "LINE1 EVICTED"

            detected, etype = _feed_interleaved(command, line1, line2, n_between)
            icon = "✅" if detected else "❌ MISS"
            print(f"  {n_between:<16} {burst_bytes:>12,} {win_state:>22} {icon:>9} {str(etype or '—'):>25}")

            results.append({
                "error": label.strip(),
                "lines_between": n_between,
                "burst_bytes": burst_bytes,
                "window_state": win_state,
                "detected": detected,
                "error_type": etype,
            })
        print()

    return results


# ─────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────

def run_all(output_file="evaluation/timing_results.json"):
    print("\n" + "="*65)
    print("  HEALIX DETECTOR TIMING & STRESS BENCHMARK")
    print("="*65)

    r1 = run_timing_by_chunk()
    r2 = run_timing_by_noise()
    r3 = run_window_overflow()
    r4 = run_interleaved_eviction()

    # Summary of findings
    print("\n" + "="*65)
    print("  KEY FINDINGS")
    print("="*65)

    # Chunk timing ratio
    all_at_once = next(r for r in r1 if r["chunk_size"] is None)
    one_byte = next(r for r in r1 if r["chunk_size"] == 1)
    ratio = one_byte["avg_ms"] / all_at_once["avg_ms"]
    print(f"  1. Chunk overhead:   {one_byte['avg_ms']:.3f}ms (1B) vs {all_at_once['avg_ms']:.3f}ms (all-at-once) — {ratio:.1f}x slower")

    # Window overflow
    evicted = [r for r in r3 if r["scenario"] == "error_before_noise" and not r["detected"]]
    if evicted:
        print(f"  2. Batch eviction:   fails at >{evicted[0]['noise_lines']} lines (single-line fallback prevented this)")
    else:
        print(f"  2. Batch eviction:   no failure — single-line fallback rescues evicted tracebacks")

    # Interleaved eviction
    rust_misses = [r for r in r4 if "Rust" in r["error"] and not r["detected"]]
    python_misses = [r for r in r4 if "Python" in r["error"] and not r["detected"]]
    rust_no_nl_misses = [r for r in r4 if "no\\n" in r["error"] and not r["detected"]]
    if rust_misses:
        threshold = rust_misses[0]["lines_between"]
        print(f"  3a. Rust new panic (with \\n): FAILS at >{threshold} lines — but _PANIC_NEW matches first noise line as location")
    else:
        print(f"  3a. Rust new panic (with \\n): no failure — _PANIC_NEW fires on first noise line after panic header")
    if rust_no_nl_misses:
        threshold = rust_no_nl_misses[0]["lines_between"]
        print(f"  3b. Rust new panic (no \\n):  FAILS at >{threshold} lines — TRUE eviction gap confirmed")
        print(f"      line1 sits in accumulator unprocessed; burst evicts it from raw_window before line2 arrives")
    else:
        print(f"  3b. Rust new panic (no \\n):  no failure observed within tested range")
    if python_misses:
        print(f"  3c. Python KeyError: FAILS at >{python_misses[0]['lines_between']} lines (unexpected)")
    else:
        print(f"  3c. Python KeyError: survives all eviction — single-line fallback on text_block")

    results = {"chunk_timing": r1, "noise_timing": r2, "window_overflow": r3, "interleaved_eviction": r4}
    Path(output_file).write_text(json.dumps(results, indent=2))
    print(f"\n  Results saved → {output_file}")


if __name__ == "__main__":
    run_all()
