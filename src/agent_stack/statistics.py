"""Descriptive scores and paired family-clustered bootstrap intervals."""

import math
import random
from collections import defaultdict


def interval(values):
    ordered = sorted(values)
    return {
        "low": ordered[int(0.025 * (len(ordered) - 1))],
        "high": ordered[int(0.975 * (len(ordered) - 1))],
    }


def describe(cases):
    healthy = [c for c in cases if c["healthy"]]
    latencies = sorted(c["latency_seconds"] for c in cases)
    complete = bool(cases) and all(c["accounting"]["complete"] for c in cases)
    known = sum(c["accounting"]["known_cost_usd"] for c in cases)
    successes = sum(c["success"] for c in healthy)
    return {
        "attempts": len(cases),
        "graded": len(healthy),
        "successes": successes,
        "pass_rate": successes / len(healthy) if healthy else None,
        "distinct_tasks": len({c["task_id"] for c in cases}),
        "infrastructure_failures": len(cases) - len(healthy),
        "budget_exhaustions": sum(
            c.get("task_failure") == "agent_budget_exhausted" for c in healthy
        ),
        "cost_usd": known if complete else None,
        "cost_per_success_usd": known / successes if complete and successes else None,
        "latency_mean_seconds": sum(latencies) / len(latencies) if latencies else None,
        "latency_p95_seconds": latencies[math.ceil(0.95 * len(latencies)) - 1]
        if latencies
        else None,
        "grading_seconds": sum(c.get("grading_seconds", 0) for c in cases),
        "known_approval_cost_usd": sum(
            call["cost_usd"] or 0
            for c in cases
            for call in c["accounting"]["calls"]
            if call["role"] == "auxiliary:approval"
        ),
    }


def campaign_statistics(cases, manifest, cost_complete, samples=10000):
    summaries = {
        condition: describe([c for c in cases if c["condition"] == condition])
        for condition in ("baseline", "routed")
    }
    grouped = {}
    for field in ("category", "difficulty", "repeat"):
        grouped[field] = {
            str(value): {
                cond: describe(
                    [c for c in cases if c.get(field) == value and c["condition"] == cond]
                )
                for cond in summaries
            }
            for value in sorted({c[field] for c in cases})
        }
    paired = defaultdict(dict)
    for case in cases:
        paired[(case["task_id"], case["repeat"])][case["condition"]] = case
    expected_pairs = len(manifest["task_ids"]) * manifest["repeats"]
    expected_keys = {
        (task, repeat) for task in manifest["task_ids"] for repeat in range(manifest["repeats"])
    }
    ready = (
        len(cases) == expected_pairs * 2
        and set(paired) == expected_keys
        and all(
            set(pair) == {"baseline", "routed"} and all(c["healthy"] for c in pair.values())
            for pair in paired.values()
        )
    )
    result = {
        "summary": summaries,
        "groups": grouped,
        "expected_agent_runs": expected_pairs * 2,
        "completed_agent_runs": sum(s["graded"] for s in summaries.values()),
        "distinct_tasks": len(manifest["task_ids"]),
        "families": len({c["family"] for c in manifest.get("cases", cases)}),
        "repeats": manifest["repeats"],
        "intervals": None,
        "purpose": "exploratory",
        "suite": manifest["suite"],
        "split": manifest["split"],
    }
    b, r = summaries["baseline"]["pass_rate"], summaries["routed"]["pass_rate"]
    result["accuracy_difference_pp"] = (
        100 * (r - b) if ready and b is not None and r is not None else None
    )
    if not ready:
        return result
    clusters = defaultdict(lambda: defaultdict(lambda: [0, 0, 0, 0.0, 0.0]))
    for pair in paired.values():
        b, r = pair["baseline"], pair["routed"]
        bucket = clusters[b["category"]][b["family"]]
        for i, value in enumerate(
            [
                int(b["success"]),
                int(r["success"]),
                1,
                b["accounting"]["known_cost_usd"],
                r["accounting"]["known_cost_usd"],
            ]
        ):
            bucket[i] += value
    rng = random.Random(manifest["seed"])
    accuracy, savings = [], []
    for _ in range(samples):
        total = [0.0] * 5
        for families in clusters.values():
            rows = list(families.values())
            for row in rng.choices(rows, k=len(rows)):
                total = [a + b for a, b in zip(total, row, strict=True)]
        accuracy.append(100 * (total[1] - total[0]) / total[2])
        if cost_complete and total[3] > 0:
            savings.append(100 * (total[3] - total[4]) / total[3])
    result["intervals"] = {
        "method": "paired stratified family-cluster bootstrap",
        "samples": samples,
        "seed": manifest["seed"],
        "confidence": 0.95,
        "accuracy_difference_pp": interval(accuracy),
        "savings_percent": interval(savings) if savings else None,
    }
    return result
