"""Visualization for evaluation results — generates text-based charts."""

import json
from collections import defaultdict
from pathlib import Path

from agentblocks.heal.prompts.fault_taxonomy import FAULT_CATEGORIES


def visualize(results_file="evaluation/results.json"):
    """Generate text-based visualizations of benchmark results."""
    results = json.loads(Path(results_file).read_text())

    print("\n" + "=" * 60)
    print("  DETECTION & DIAGNOSIS BY CATEGORY")
    print("=" * 60)

    by_cat = defaultdict(lambda: {"total": 0, "detected": 0, "correct": 0})
    for r in results:
        cat = r.get("category", "Unknown")
        by_cat[cat]["total"] += 1
        if r.get("detected"):
            by_cat[cat]["detected"] += 1
        if r.get("correct_category"):
            by_cat[cat]["correct"] += 1

    for cat in FAULT_CATEGORIES:
        d = by_cat.get(cat, {"total": 5, "detected": 0, "correct": 0})
        total = d["total"]
        det_pct = d["detected"] / total if total else 0
        cor_pct = d["correct"] / total if total else 0
        det_bar = "█" * int(det_pct * 20) + "░" * (20 - int(det_pct * 20))
        cor_bar = "█" * int(cor_pct * 20) + "░" * (20 - int(cor_pct * 20))
        print(f"\n  {cat}")
        print(f"    Detected:  {det_bar} {det_pct:.0%} ({d['detected']}/{total})")
        print(f"    Correct:   {cor_bar} {cor_pct:.0%} ({d['correct']}/{total})")

    # Confusion matrix
    print("\n" + "=" * 60)
    print("  CONFUSION MATRIX (rows=actual, cols=predicted)")
    print("=" * 60)

    short = [c[:8] for c in FAULT_CATEGORIES]
    confusion = defaultdict(lambda: defaultdict(int))
    for r in results:
        if r.get("diagnosed"):
            confusion[r["category"]][r.get("diagnosed_category", "?")] += 1

    header = "          " + " ".join(f"{s:>8}" for s in short)
    print(header)
    for cat in FAULT_CATEGORIES:
        row = f"  {cat[:8]:>8}"
        for cat2 in FAULT_CATEGORIES:
            val = confusion[cat].get(cat2, 0)
            row += f" {val:>8}" if val else "        ."
        print(row)

    # Summary stats
    total = len(results)
    detected = sum(1 for r in results if r.get("detected"))
    correct = sum(1 for r in results if r.get("correct_category"))
    print(f"\n  Summary: {correct}/{total} correct ({correct/total:.0%}), "
          f"{detected}/{total} detected ({detected/total:.0%})")
    print()


if __name__ == "__main__":
    visualize()
