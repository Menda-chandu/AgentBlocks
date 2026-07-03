"""Benchmark runner: injects each fault, runs Healix diagnose, records results."""

import asyncio
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from evaluation.faults.inject import ALL_FAULTS


def run_benchmark(provider="ollama", model="llama3.1:8b", output_file="evaluation/results.json"):
    """Run all 50 faults through Healix and record results."""
    results = []

    for i, fault_fn in enumerate(ALL_FAULTS):
        fault_name = fault_fn.__name__
        print(f"\n[{i+1:02d}/50] Running {fault_name}...")

        # Create isolated temp directory for this fault
        work_dir = tempfile.mkdtemp(prefix=f"healix_eval_{fault_name}_")
        os.makedirs(f"{work_dir}/data", exist_ok=True)

        try:
            # Inject the fault
            metadata = fault_fn(work_dir)

            # Run the pipeline to confirm it fails
            proc = subprocess.run(
                ["python3", "pipeline.py"],
                capture_output=True, text=True, cwd=work_dir, timeout=10,
            )

            if proc.returncode == 0:
                print(f"  ⚠️  Pipeline didn't fail — skipping")
                results.append({
                    "fault": fault_name, "category": metadata["fault"],
                    "status": "no_error", "detected": False, "diagnosed": False,
                })
                continue

            # Run Healix diagnose (non-interactive, capture output)
            error_output = proc.stdout + proc.stderr
            result = _run_healix_diagnose(work_dir, error_output, metadata)
            result["fault"] = fault_name
            result["category"] = metadata["fault"]
            result["expected_error"] = metadata.get("error", "")
            results.append(result)

            status = "✅" if result.get("diagnosed") else "❌"
            print(f"  {status} Category: {result.get('diagnosed_category', '?')} "
                  f"(expected: {metadata['fault']})")

        except subprocess.TimeoutExpired:
            results.append({
                "fault": fault_name, "category": metadata["fault"],
                "status": "timeout", "detected": True, "diagnosed": False,
            })
            print(f"  ⏱️  Timed out")
        except Exception as e:
            results.append({
                "fault": fault_name, "category": metadata.get("fault", "?"),
                "status": "error", "error_msg": str(e),
                "detected": False, "diagnosed": False,
            })
            print(f"  ❌ Error: {e}")
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    # Save results
    Path(output_file).write_text(json.dumps(results, indent=2))
    print(f"\nResults saved to {output_file}")
    return results


def _run_healix_diagnose(work_dir, error_output, metadata):
    """Run the Healix diagnostician programmatically (no UI)."""
    from agentblocks.heal.agents.monitor import MonitorAgent
    from agentblocks.heal.agents.diagnostician import DiagnosticianAgent
    from agentblocks.heal.config.settings import AppSettings
    from agentblocks.heal.models.error_context import ErrorContext
    from agentblocks.heal.providers.factory import create_provider

    # Detect error
    monitor = MonitorAgent()
    monitor.track_command("python3 pipeline.py")
    monitor.feed(error_output + "\n")
    error_ctx = monitor.consume_error()

    if not error_ctx:
        return {"detected": False, "diagnosed": False, "status": "not_detected"}

    error_ctx.working_directory = work_dir

    # Run diagnostician
    settings = AppSettings.load()
    provider = create_provider(settings)
    diag = DiagnosticianAgent(provider=provider, working_dir=work_dir, max_steps=10)

    try:
        report = asyncio.run(diag.diagnose(error_ctx))
        correct = report.fault_category.lower().strip() in metadata["fault"].lower()
        return {
            "detected": True,
            "diagnosed": True,
            "diagnosed_category": report.fault_category,
            "correct_category": correct,
            "confidence": report.confidence,
            "steps": report.investigation_steps,
            "root_cause": report.root_cause[:200],
            "status": "success",
        }
    except Exception as e:
        return {
            "detected": True, "diagnosed": False,
            "status": "diagnosis_failed", "error_msg": str(e),
        }


if __name__ == "__main__":
    run_benchmark()
