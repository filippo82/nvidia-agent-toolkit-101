"""Progress and like-for-like cost comparisons from saved task attempts."""

import math
from collections import defaultdict


def evaluation_state(item, requests, result, healthy, manifest):
    if healthy:
        return "evaluated"
    if (
        item.get("infrastructure_error")
        or any(r.get("status") != 200 for r in requests)
        or result.get("mask_sample")
        or result.get("failure_kind")
        or result.get("evaluation_completed") is False
        or item.get("status") in {"completed", "error"}
        or manifest.get("status") in {"completed", "interrupted", "failed"}
        or manifest.get("finished_at")
    ):
        return "error"
    return "pending"


def comparison_progress(cases, manifest):
    pairs = [
        (task, repeat)
        for task in dict.fromkeys(manifest["task_ids"])
        for repeat in range(manifest.get("repeats", 1))
    ]
    slots = defaultdict(list)
    for case in cases:
        slots[(case["task_id"], case.get("repeat", 0), case["condition"])].append(case)
    counts = {"evaluated": 0, "error": 0, "pending": 0}
    excluded = {
        "awaiting_result": 0,
        "evaluation_error": 0,
        "incomplete_cost": 0,
        "conflicting_records": 0,
    }
    included = []
    for task, repeat in pairs:
        records = [slots[(task, repeat, condition)] for condition in ("baseline", "routed")]
        states = []
        for group in records:
            state = (
                "error"
                if len(group) > 1
                else group[0].get(
                    "evaluation_state", "evaluated" if group[0]["healthy"] else "error"
                )
                if group
                else "pending"
            )
            counts[state] += 1
            states.append(state)
        if any(len(group) > 1 for group in records):
            excluded["conflicting_records"] += 1
        elif "error" in states:
            excluded["evaluation_error"] += 1
        elif "pending" in states:
            excluded["awaiting_result"] += 1
        else:
            pair = [group[0] for group in records]
            if all(priced(case) for case in pair):
                included.append(pair)
            else:
                excluded["incomplete_cost"] += 1
    status = manifest.get("status") or (
        "completed"
        if manifest.get("finished_at") and counts["evaluated"] == len(pairs) * 2
        else "interrupted"
        if manifest.get("finished_at")
        else "unknown"
    )
    progress = {
        "status": status,
        "expected_attempts": len(pairs) * 2,
        "evaluated_attempts": counts["evaluated"],
        "error_attempts": counts["error"],
        "awaiting_result_attempts": counts["pending"],
    }
    summaries = {}
    for i, condition in enumerate(("baseline", "routed")):
        summaries[condition] = {
            "cost_usd": math.fsum(pair[i]["accounting"]["cost_usd"] for pair in included)
            if included
            else None,
            "successes": sum(pair[i]["success"] for pair in included),
            "attempts": len(included),
        }
    b, r = summaries["baseline"]["cost_usd"], summaries["routed"]["cost_usd"]
    savings = b - r if included else None
    comparison = {
        "scope": "complete"
        if included and len(included) == len(pairs)
        else "partial"
        if included
        else "unavailable",
        "planned_pairs": len(pairs),
        "compared_pairs": len(included),
        "excluded_pairs": excluded,
        **summaries,
        "savings_usd": savings,
        "savings_percent": 100 * savings / b if b is not None and b > 0 else None,
    }
    if included and all(
        isinstance(case.get("latency_seconds"), (int, float)) for pair in included for case in pair
    ):
        comparison["mean_latency_delta_seconds"] = math.fsum(
            routed["latency_seconds"] - baseline["latency_seconds"] for baseline, routed in included
        ) / len(included)
    return progress, comparison


def priced(case):
    value = case["accounting"].get("cost_usd")
    return (
        case["accounting"].get("complete") is True
        and type(value) in (int, float)
        and math.isfinite(value)
        and value >= 0
    )
