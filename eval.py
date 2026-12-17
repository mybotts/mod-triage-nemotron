"""Evaluate the triage bot on the labeled dataset.

Reports action and category accuracy, per-category recall, and the
coverage/accuracy tradeoff at several auto-action thresholds, plus latency.
Refuses to run in mock mode unless --allow-mock is passed, so heuristic
numbers can never be quoted as model numbers.
"""

import json
import os
import statistics
import sys

from triage import decide_message

THRESHOLDS = [0.80, 0.85, 0.90, 0.95]


def main():
    allow_mock = "--allow-mock" in sys.argv
    if os.environ.get("TRIAGE_MOCK") == "1" and not allow_mock:
        print("TRIAGE_MOCK=1 is set. Pass --allow-mock to evaluate the "
              "heuristic, or unset it to evaluate the real model.")
        return 2

    rows = []
    with open(os.path.join(os.path.dirname(__file__), "dataset.jsonl")) as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))

    results = []
    for row in rows:
        verdict = decide_message(
            row["text"],
            channel=row["channel"],
            author_age_days=row["author_age_days"],
            has_link=row["has_link"],
            mentions_everyone=row["mentions_everyone"],
        )
        results.append({"row": row, "verdict": verdict})
        print(".", end="", flush=True)
    print()

    total = len(results)
    action_right = sum(1 for r in results
                       if r["verdict"]["action"] == r["row"]["expected_action"])
    category_right = sum(1 for r in results
                         if r["verdict"]["category"] == r["row"]["expected_category"])
    latencies = sorted(r["verdict"]["latency_ms"] for r in results)

    print("Messages:            " + str(total))
    print("Action accuracy:     " + str(action_right) + "/" + str(total)
          + " = " + format(action_right / total, ".1%"))
    print("Category accuracy:   " + str(category_right) + "/" + str(total)
          + " = " + format(category_right / total, ".1%"))
    print("Latency median/p95:  " + str(int(statistics.median(latencies)))
          + " ms / " + str(latencies[int(0.95 * (total - 1))]) + " ms")
    print()
    print("Per-category recall:")
    categories = sorted({r["row"]["expected_category"] for r in results})
    for category in categories:
        subset = [r for r in results if r["row"]["expected_category"] == category]
        right = sum(1 for r in subset if r["verdict"]["category"] == category)
        print("  " + category.ljust(16) + str(right) + "/" + str(len(subset)))
    print()
    print("Auto-action tradeoff (allow/remove only):")
    for threshold in THRESHOLDS:
        auto = [r for r in results
                if r["verdict"]["action"] in ("allow", "remove")
                and r["verdict"]["action_probability"] >= threshold]
        auto_right = sum(1 for r in auto
                         if r["verdict"]["action"] == r["row"]["expected_action"])
        coverage = len(auto) / total
        accuracy = (auto_right / len(auto)) if auto else 0.0
        print("  threshold " + format(threshold, ".2f")
              + ": " + format(coverage, ".0%") + " auto-handled at "
              + format(accuracy, ".1%") + " accuracy, "
              + str(total - len(auto)) + " to human queue")
    print()
    misses = [r for r in results
              if r["verdict"]["action"] != r["row"]["expected_action"]]
    print("Action misses: " + str(len(misses)))
    for r in misses:
        print("  expected " + r["row"]["expected_action"]
              + ", got " + r["verdict"]["action"]
              + " (" + format(r["verdict"]["action_probability"], ".2f") + ")"
              + " | " + r["row"]["text"][:90])

    summary = {
        "total": total,
        "action_accuracy": action_right / total,
        "category_accuracy": category_right / total,
        "latency_median_ms": int(statistics.median(latencies)),
        "latency_p95_ms": latencies[int(0.95 * (total - 1))],
        "mock": os.environ.get("TRIAGE_MOCK") == "1",
    }
    out_path = os.path.join(os.path.dirname(__file__), "results.json")
    with open(out_path, "w") as handle:
        json.dump(summary, handle, indent=2)
    with open(os.path.join(os.path.dirname(__file__), "results_full.json"), "w") as fh:
        json.dump(results, fh, indent=2, default=str)
    print()
    print("Saved " + out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
