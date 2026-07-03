"""
Detection-only benchmark — no LLM required.

Runs all 50 faults through the Monitor Agent (regex detection layer only)
and records whether each error was detected, what type was detected,
and whether the detected type matches the expected error.

Outputs results to evaluation/detection_results.json and prints a summary table.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

# Ensure src is on path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from evaluation.faults.inject import ALL_FAULTS
from agentblocks.heal.agents.monitor import MonitorAgent


TIMEOUT_FAULTS = {"logic_error_05"}  # infinite loop — skip execution


def run_detection_benchmark(output_file="evaluation/detection_results.json"):
    results = []

    for i, fault_fn in enumerate(ALL_FAULTS):
        fault_name = fault_fn.__name__
        work_dir = tempfile.mkdtemp(prefix=f"healix_det_{fault_name}_")
        os.makedirs(f"{work_dir}/data", exist_ok=True)

        try:
            metadata = fault_fn(work_dir)
            expected_category = metadata["fault"]
            expected_error = metadata.get("error", "")

            # Skip infinite loop fault
            if fault_name in TIMEOUT_FAULTS:
                results.append({
                    "fault": fault_name,
                    "category": expected_category,
                    "expected_error": expected_error,
                    "detected": False,
                    "detected_error_type": None,
                    "status": "skipped_infinite_loop",
                })
                print(f"  [{i+1:02d}/50] {fault_name:<35} SKIPPED (infinite loop)")
                continue

            # Run pipeline
            t0 = time.perf_counter()
            proc = subprocess.run(
                ["python3", "pipeline.py"],
                capture_output=True, text=True,
                cwd=work_dir, timeout=10,
            )
            elapsed = time.perf_counter() - t0

            if proc.returncode == 0:
                results.append({
                    "fault": fault_name,
                    "category": expected_category,
                    "expected_error": expected_error,
                    "detected": False,
                    "detected_error_type": None,
                    "status": "pipeline_succeeded",
                })
                print(f"  [{i+1:02d}/50] {fault_name:<35} ⚠️  pipeline did not fail")
                continue

            # Feed output to Monitor
            combined = proc.stdout + proc.stderr
            monitor = MonitorAgent(sensitivity="medium")
            monitor.track_command("python3 pipeline.py")
            monitor.feed(combined + "\n")
            error_ctx = monitor.consume_error()

            detected = error_ctx is not None
            detected_type = error_ctx.error_type if error_ctx else None

            status_icon = "✅" if detected else "❌"
            print(f"  [{i+1:02d}/50] {fault_name:<35} {status_icon}  detected={detected}  type={detected_type or '—':<30} expected={expected_error}")

            results.append({
                "fault": fault_name,
                "category": expected_category,
                "expected_error": expected_error,
                "detected": detected,
                "detected_error_type": detected_type,
                "status": "success",
                "pipeline_time_s": round(elapsed, 3),
                "stderr_length": len(proc.stderr),
            })

        except subprocess.TimeoutExpired:
            results.append({
                "fault": fault_name,
                "category": metadata.get("fault", "?"),
                "expected_error": metadata.get("error", ""),
                "detected": False,
                "detected_error_type": None,
                "status": "timeout",
            })
            print(f"  [{i+1:02d}/50] {fault_name:<35} ⏱️  timeout")

        except Exception as e:
            results.append({
                "fault": fault_name,
                "category": metadata.get("fault", "?") if 'metadata' in dir() else "?",
                "expected_error": "",
                "detected": False,
                "detected_error_type": None,
                "status": f"error: {e}",
            })
            print(f"  [{i+1:02d}/50] {fault_name:<35} ❌  error: {e}")

        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    Path(output_file).write_text(json.dumps(results, indent=2))
    _print_summary(results)
    print(f"\nResults saved → {output_file}")
    return results


def _print_summary(results):
    total = len(results)
    runnable = [r for r in results if r["status"] not in ("skipped_infinite_loop", "pipeline_succeeded")]
    detected = [r for r in runnable if r["detected"]]

    print(f"\n{'='*65}")
    print(f"  HEALIX DETECTION BENCHMARK — SUMMARY")
    print(f"{'='*65}")
    print(f"  Total faults:          {total}")
    print(f"  Runnable (excl. skip): {len(runnable)}")
    print(f"  Detected:              {len(detected)}  ({len(detected)/len(runnable):.1%})")
    print(f"  Missed:                {len(runnable) - len(detected)}")

    # Per-category
    by_cat = defaultdict(lambda: {"total": 0, "runnable": 0, "detected": 0})
    for r in results:
        cat = r["category"]
        by_cat[cat]["total"] += 1
        if r["status"] not in ("skipped_infinite_loop", "pipeline_succeeded"):
            by_cat[cat]["runnable"] += 1
            if r["detected"]:
                by_cat[cat]["detected"] += 1

    print(f"\n  {'Category':<30} {'Total':>6} {'Run':>5} {'Det':>5} {'Rate':>6}")
    print(f"  {'-'*52}")
    for cat, d in sorted(by_cat.items()):
        rate = f"{d['detected']/d['runnable']:.0%}" if d["runnable"] else "—"
        print(f"  {cat:<30} {d['total']:>6} {d['runnable']:>5} {d['detected']:>5} {rate:>6}")

    # Missed faults
    missed = [r for r in runnable if not r["detected"]]
    if missed:
        print(f"\n  Missed faults ({len(missed)}):")
        for r in missed:
            print(f"    - {r['fault']}  (expected: {r['expected_error']})")


if __name__ == "__main__":
    print("\nRunning Healix detection-only benchmark (no LLM required)...\n")
    run_detection_benchmark()
