"""Metrics computation for evaluation results."""

import json
from collections import Counter, defaultdict
from pathlib import Path

from agentblocks.heal.prompts.fault_taxonomy import FAULT_CATEGORIES


def compute_metrics(results_file="evaluation/results.json") -> dict:
    """Compute evaluation metrics from benchmark results."""
    results = json.loads(Path(results_file).read_text())
    total = len(results)

    detected = sum(1 for r in results if r.get("detected"))
    diagnosed = sum(1 for r in results if r.get("diagnosed"))
    correct = sum(1 for r in results if r.get("correct_category"))

    # Per-category metrics
    by_category = defaultdict(lambda: {"total": 0, "detected": 0, "diagnosed": 0, "correct": 0})
    for r in results:
        cat = r.get("category", "Unknown")
        by_category[cat]["total"] += 1
        if r.get("detected"):
            by_category[cat]["detected"] += 1
        if r.get("diagnosed"):
            by_category[cat]["diagnosed"] += 1
        if r.get("correct_category"):
            by_category[cat]["correct"] += 1

    # Confusion matrix data
    confusion = defaultdict(Counter)
    for r in results:
        if r.get("diagnosed"):
            actual = r.get("category", "Unknown")
            predicted = r.get("diagnosed_category", "Unknown")
            confusion[actual][predicted] += 1

    # Average confidence and steps
    confidences = [r["confidence"] for r in results if "confidence" in r]
    steps = [r["steps"] for r in results if "steps" in r]

    return {
        "total": total,
        "detection_rate": detected / total if total else 0,
        "diagnosis_rate": diagnosed / total if total else 0,
        "accuracy": correct / diagnosed if diagnosed else 0,
        "overall_accuracy": correct / total if total else 0,
        "avg_confidence": sum(confidences) / len(confidences) if confidences else 0,
        "avg_steps": sum(steps) / len(steps) if steps else 0,
        "by_category": dict(by_category),
        "confusion_matrix": {k: dict(v) for k, v in confusion.items()},
    }


def print_metrics(metrics: dict):
    """Print metrics in a readable format."""
    print(f"\n{'='*60}")
    print(f"  HEALIX EVALUATION RESULTS")
    print(f"{'='*60}")
    print(f"  Total faults:      {metrics['total']}")
    print(f"  Detection rate:    {metrics['detection_rate']:.1%}")
    print(f"  Diagnosis rate:    {metrics['diagnosis_rate']:.1%}")
    print(f"  Category accuracy: {metrics['accuracy']:.1%}")
    print(f"  Overall accuracy:  {metrics['overall_accuracy']:.1%}")
    print(f"  Avg confidence:    {metrics['avg_confidence']:.2f}")
    print(f"  Avg steps:         {metrics['avg_steps']:.1f}")

    print(f"\n  Per-Category Breakdown:")
    print(f"  {'Category':<25} {'Total':>5} {'Det':>5} {'Diag':>5} {'Correct':>7}")
    print(f"  {'-'*47}")
    for cat in FAULT_CATEGORIES:
        d = metrics["by_category"].get(cat, {})
        print(f"  {cat:<25} {d.get('total',0):>5} {d.get('detected',0):>5} "
              f"{d.get('diagnosed',0):>5} {d.get('correct',0):>7}")
    print()


if __name__ == "__main__":
    m = compute_metrics()
    print_metrics(m)
