"""Batch accounting for Relay ATOF 0.1. ATIF is a download, not another bill."""

from __future__ import annotations

import json
import math
import tarfile
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from agent_stack.report_progress import comparison_progress, evaluation_state
from agent_stack.report_storage import atomic_text, locked


def number(value):
    if (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value >= 0
    ):
        return value
    return None


def price_usage(usage: dict, model: str, prices: dict) -> tuple[float | None, str]:
    cost = usage.get("cost")
    if isinstance(cost, dict):
        if cost.get("currency", "USD") != "USD":
            return None, "unsupported_currency"
        amount = number(cost.get("total"))
        if amount is not None:
            return amount, cost.get("source", "recorded")
    if number(usage.get("cost_usd")) is not None:
        return usage["cost_usd"], "provider_reported"
    rates = prices.get(model)
    if rates is None:
        return None, "missing_price"
    prompt = number(usage.get("prompt_tokens", usage.get("input_tokens")))
    completion = number(usage.get("completion_tokens", usage.get("output_tokens")))
    if prompt is None or completion is None:
        return None, "missing_usage"
    # OpenAI-compatible prompt counts include cache-read tokens. Never bill them twice.
    cached = number(usage.get("cache_read_tokens", usage.get("cached_input_tokens", 0)))
    write = number(usage.get("cache_write_tokens", usage.get("cache_creation_input_tokens", 0)))
    if cached is None or write is None or cached + write > prompt:
        return None, "invalid_cache_usage"
    if cached and rates.get("cache_read_per_million") is None:
        return None, "missing_cache_price"
    if write and rates.get("cache_write_per_million") is None:
        return None, "missing_cache_price"
    uncached = number(usage.get("uncached_input_tokens", prompt - cached - write))
    if uncached is None:
        return None, "invalid_usage"
    total = (
        uncached * rates["input_per_million"]
        + completion * rates["output_per_million"]
        + cached * (rates.get("cache_read_per_million") or 0)
        + write * (rates.get("cache_write_per_million") or 0)
    ) / 1_000_000
    # Reasoning is already part of output for the supported OpenAI-compatible accounting.
    return total, "model_pricing"


def response_payload(data: dict) -> dict:
    if not isinstance(data, dict):
        return {}
    for key in ("annotated_response", "response", "output", "llm_response", "result"):
        value = data.get(key)
        if isinstance(value, dict):
            found = response_payload(value)
            if found.get("usage"):
                return found
    return data if isinstance(data.get("usage"), dict) else {}


def usage_known(usage: dict) -> bool:
    """Validate returned usage independently of whether configured prices exist."""
    rates = {
        "input_per_million": 1,
        "output_per_million": 1,
        "cache_read_per_million": 1,
        "cache_write_per_million": 1,
    }
    return price_usage(usage, "validation", {"validation": rates})[0] is not None


def accounting(path: Path, pricing: dict, expected_route: str) -> dict:
    gaps, calls, decisions = [], [], []
    requested = set()
    events, seen = [], {}
    if not path.is_file():
        return {
            "complete": False,
            "cost_usd": None,
            "known_cost_usd": 0,
            "calls": [],
            "decisions": [],
            "route_confirmed": False,
            "gaps": ["missing_trace"],
        }
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except ValueError:
            gaps.append("truncated_or_invalid_event")
            continue
        if event.get("atof_version") != "0.1":
            gaps.append("unsupported_atof_version")
            continue
        key = (event.get("uuid"), event.get("scope_category"), event.get("kind"))
        if key[0]:
            serialized = json.dumps(event, sort_keys=True)
            if key in seen:
                if seen[key] != serialized:
                    gaps.append("conflicting_event_identity")
                continue
            seen[key] = serialized
        events.append(event)
    if not events:
        gaps.append("empty_trace")
    routing_groups = defaultdict(dict)
    routing_marks = 0
    failed_calls = []
    provider_attempts = defaultdict(int)
    for event in events:
        data = event.get("data") or {}
        if not isinstance(data, dict):
            continue
        if event.get("name") == "switchyard.routing.decision":
            decisions.append(data)
        if event.get("name") == "switchyard.routing.llm_call":
            provider_attempts[event.get("parent_uuid")] += 1
            routing_marks += data.get("call_role") == "routing"
            if data.get("outcome") not in (None, "ok", "success", "completed"):
                failed_calls.append(event.get("parent_uuid"))
        if event.get("category") == "llm":
            profile = event.get("category_profile") or {}
            model = profile.get("model_name")
            request_model = (profile.get("annotated_request") or {}).get("model")
            if request_model:
                requested.add(request_model)
            if model:
                requested.add(model)
            for obj in (
                data,
                data.get("request", {}),
                data.get("input", {}),
                data.get("content", {}),
            ):
                if isinstance(obj, dict) and isinstance(obj.get("model"), str):
                    requested.add(obj["model"])
            if event.get("scope_category") == "end":
                response = profile.get("annotated_response") or response_payload(data)
                actual_model = response.get("model") or model
                if actual_model is None or actual_model == expected_route:
                    matching = [d for d in decisions if d.get("served_model")]
                    actual_model = matching[-1]["served_model"] if matching else actual_model
                usage = response.get("usage", {})
                amount, source = price_usage(usage, actual_model, pricing)
                calls.append(
                    {
                        "id": event.get("uuid"),
                        "model": actual_model,
                        "role": (event.get("metadata") or {}).get("call_role", "answer"),
                        "request_id": (event.get("metadata") or {}).get("api_request_id"),
                        "retry_count": (event.get("metadata") or {}).get("retry_count", 0),
                        "usage": usage,
                        "cost_usd": amount,
                        "cost_source": source,
                    }
                )
        # The pinned plugin uses metric-measurement marks for internal routing calls.
        # Answer measurements overlap outer LLM scopes and are deliberately not added.
        measurements = data.get("measurements", [])
        for measurement in measurements if isinstance(measurements, list) else []:
            attrs = measurement.get("attributes") or {}
            metric_name = measurement.get("name", data.get("name", event.get("name")))
            if (
                metric_name != "switchyard.routing.llm_tokens"
                or attrs.get("call_role") != "routing"
            ):
                continue
            token = attrs.get("token_type")
            value = number(measurement.get("value"))
            if value is None:
                gaps.append("unrecognized_routing_token_measurement")
                continue
            group = routing_groups[attrs.get("target_model")]
            group[token] = group.get(token, 0) + value
    for model, tokens in routing_groups.items():
        usage = {
            "prompt_tokens": tokens.get("input"),
            "completion_tokens": tokens.get("output"),
            "cache_read_tokens": tokens.get("cached_input", 0),
            "cache_write_tokens": tokens.get("cache_creation_input", 0),
        }
        amount, source = price_usage(usage, model, pricing)
        calls.append(
            {
                "id": f"routing:{model}",
                "model": model,
                "role": "routing",
                "usage": usage,
                "cost_usd": amount,
                "cost_source": source,
            }
        )
    if routing_marks and not routing_groups:
        gaps.append("routing_call_usage_missing")
    ambiguous_failed = [parent for parent in failed_calls if provider_attempts[parent] > 1]
    if ambiguous_failed or any(
        not any(c["id"] == parent and usage_known(c["usage"]) for c in calls)
        for parent in failed_calls
    ):
        gaps.append("failed_upstream_calls_may_have_unreported_usage")
    if not calls:
        gaps.append("no_llm_accounting")
    starts = {
        e.get("uuid")
        for e in events
        if e.get("category") == "llm" and e.get("scope_category") == "start"
    }
    ends = {
        e.get("uuid")
        for e in events
        if e.get("category") == "llm" and e.get("scope_category") == "end"
    }
    if starts - ends:
        gaps.append("unfinished_llm_calls")
    for call in calls:
        if call["cost_usd"] is None:
            gaps.append(f"{call['cost_source']}:{call['model']}")
    route_confirmed = expected_route in requested
    if not route_confirmed:
        gaps.append("requested_route_not_observed")
    known = sum(c["cost_usd"] for c in calls if c["cost_usd"] is not None)
    return {
        "complete": not gaps,
        "cost_usd": known if not gaps else None,
        "known_cost_usd": known,
        "calls": calls,
        "decisions": decisions,
        "route_confirmed": route_confirmed,
        "failed_call_ids": failed_calls,
        "ambiguous_failed_call_ids": ambiguous_failed,
        "gaps": sorted(set(gaps)),
    }


def json_lines(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def guardian_used(path: Path) -> bool:
    """The pinned Hermes guardian's usage is not reconciled with the ATOF call list."""
    if not path.is_file():
        return False
    try:
        response = json.loads(path.read_text())
    except (ValueError, UnicodeError):
        return False
    if not isinstance(response, dict):
        return False
    items = response.get("output", [])
    if not isinstance(items, list):
        return False
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("type") != "function_call_output":
            continue
        try:
            result = json.loads(item.get("output", ""))
        except (ValueError, TypeError):
            continue
        if isinstance(result, dict) and any(
            "smart approval" in str(result.get(key, "")).lower() for key in ("approval", "error")
        ):
            return True
    return False


def build_report(run: Path) -> dict:
    from agent_stack.auxiliary import reconcile
    from agent_stack.report_details import (
        add_saved_instructions,
        check_results,
        execution_problem,
        optional_json,
        task_details,
    )

    manifest = json.loads((run / "manifest.json").read_text())
    details = task_details(run, manifest)
    cases = []
    for item in manifest["cases"]:
        folder = (run / item["directory"]).resolve()
        if not folder.is_relative_to(run.resolve()):
            raise ValueError("Case directory escapes the run directory")
        add_saved_instructions(details[item["task_id"]], folder, item["task_id"])
        if manifest.get("suite") and not (folder / "requests.jsonl").exists():
            continue
        trace = accounting(
            folder / "events.jsonl",
            manifest["pricing"]["models"],
            manifest["config"]["evaluation"]["conditions"][item["condition"]],
        )
        requests = json_lines(folder / "requests.jsonl")
        capture_file = folder / "capture.json"
        try:
            capture = json.loads(capture_file.read_text()) if capture_file.exists() else {}
            if not isinstance(capture, dict):
                raise ValueError("Invalid capture metadata")
        except (ValueError, OSError):
            capture = {}
            trace["gaps"].append("invalid_auxiliary_capture")
        approvals_reconciled = reconcile(
            trace,
            folder / "auxiliary-usage.jsonl",
            manifest["pricing"]["models"],
            {r["session_id"] for r in requests if r.get("session_id")},
            capture,
            required=manifest.get("auxiliary_capture_schema") == 1,
        )
        if guardian_used(folder / "hermes-response.json") and not approvals_reconciled:
            trace["gaps"].append("unreconciled_approval_usage")
            trace["complete"] = False
            trace["cost_usd"] = None
        rows = json_lines(folder / "rollouts.jsonl")
        result = rows[0] if len(rows) == 1 else {}
        healthy = (
            len(rows) == 1
            and bool(requests)
            and all(r["status"] == 200 for r in requests)
            and not item.get("infrastructure_error")
            and not result.get("mask_sample", False)
            and result.get("evaluation_completed", True) is not False
            and not result.get("failure_kind")
            and number(result.get("reward")) is not None
        )
        reward = number(result.get("reward")) if healthy else None
        atif_available = False
        try:
            with tarfile.open(folder / "atif.tar.gz") as archive:
                atif_available = any(m.isfile() and m.name.endswith(".json") for m in archive)
        except (OSError, tarfile.TarError):
            pass
        cases.append(
            {
                "condition": item["condition"],
                "task_id": item["task_id"],
                "healthy": healthy,
                "evaluation_state": evaluation_state(item, requests, result, healthy, manifest),
                "success": healthy and reward is not None and reward >= 1,
                "reward": reward,
                "execution_problem": execution_problem(requests, item, result, healthy),
                "latency_seconds": sum(r["latency_seconds"] for r in requests),
                "accounting": trace,
                "atif": f"{item['directory']}/atif.tar.gz" if atif_available else None,
                "events": f"{item['directory']}/events.jsonl"
                if (folder / "events.jsonl").exists()
                else None,
                **{
                    k: item[k]
                    for k in ("case_id", "category", "family", "difficulty", "repeat")
                    if k in item
                },
            }
        )
        if manifest.get("suite"):
            verification = folder / "verification.json"
            verified = optional_json(verification, {})
            if not isinstance(verified, dict):
                verified = {}
            cases[-1]["grading_seconds"] = verified.get("grading_seconds", 0)
            cases[-1]["task_failure"] = verified.get("task_failure")
            cases[-1]["checks"] = check_results(verified, details[item["task_id"]]["outputs"])
    summaries = {}
    for condition in ("baseline", "routed"):
        selected = [c for c in cases if c["condition"] == condition]
        expected = {
            (task, repeat)
            for task in manifest["task_ids"]
            for repeat in range(manifest.get("repeats", 1))
        }
        complete = (
            len(selected) == len(expected)
            and {(c["task_id"], c.get("repeat", 0)) for c in selected} == expected
            and all(c["accounting"]["complete"] for c in selected)
        )
        known = sum(c["accounting"]["known_cost_usd"] for c in selected)
        successes = sum(c["success"] for c in selected)
        summaries[condition] = {
            "tasks": len(selected),
            "successes": successes,
            "infrastructure_failures": sum(not c["healthy"] for c in selected),
            "accounting_complete": complete,
            "recorded_costs_complete": bool(selected)
            and all(c["accounting"]["complete"] for c in selected),
            "cost_usd": known if complete else None,
            "known_cost_usd": known,
            "cost_per_success_usd": known / successes if complete and successes else None,
            "latency_seconds": sum(c["latency_seconds"] for c in selected),
        }
    baseline, routed = summaries["baseline"], summaries["routed"]
    ids = {k: {c["task_id"] for c in cases if c["condition"] == k} for k in summaries}
    comparable = (
        ids["baseline"] == ids["routed"]
        and bool(ids["baseline"])
        and all(s["accounting_complete"] for s in summaries.values())
    )
    difference = baseline["cost_usd"] - routed["cost_usd"] if comparable else None
    by_model = {}
    for case in cases:
        for call in case["accounting"]["calls"]:
            key = (case["condition"], call["model"], call["role"])
            entry = by_model.setdefault(
                key,
                {
                    "condition": key[0],
                    "model": key[1],
                    "role": key[2],
                    "known_cost_usd": 0,
                    "complete": True,
                },
            )
            if call["cost_usd"] is None:
                entry["complete"] = False
            else:
                entry["known_cost_usd"] += call["cost_usd"]
    report = {
        "schema_version": 1,
        "generated_at": datetime.now(UTC).isoformat(),
        "run_id": manifest["run_id"],
        "kind": "coding_data_campaign" if manifest.get("suite") else "integration_demo",
        "pricing": manifest["pricing"],
        "config_sha256": manifest["config_sha256"],
        "summary": summaries,
        "savings_usd": difference,
        "savings_percent": 100 * difference / baseline["cost_usd"]
        if comparable and baseline["cost_usd"] > 0
        else None,
        "cases": cases,
        "task_details": details,
        "task_repeats": manifest.get("repeats", 1),
        "cost_by_model": list(by_model.values()),
    }
    if "runtime" in manifest:
        report["runtime"] = manifest["runtime"]
    report["progress"], report["cost_comparison"] = comparison_progress(cases, manifest)
    if manifest.get("suite"):
        from agent_stack.statistics import campaign_statistics

        report["campaign"] = campaign_statistics(cases, manifest, comparable)
        report["campaign"]["status"] = manifest.get("status")
        report["campaign"]["dataset_sha256"] = manifest["dataset_sha256"]
    return report


def write_report(run: Path) -> Path:
    with locked(run / ".report.lock"):
        return _write_report(run)


def _write_report(run: Path) -> Path:
    report = build_report(run)
    path = run / "report.json"
    atomic_text(path, json.dumps(report, indent=2, allow_nan=False) + "\n")

    def money(value):
        return "unavailable" if value is None else f"${value:.6f}"

    lines = [
        f"# Cost comparison: {report['run_id']}",
        "",
        "Custom coding/data evaluation; not an external benchmark score."
        if report.get("campaign")
        else "Small integration demo; not a benchmark claim.",
        "",
        "## All recorded task attempts",
        "",
        "Spending includes attempts excluded from the matched comparison below. "
        "An incomplete cost estimate is a priced subtotal, not a full bill.",
        "",
        "| Method | Recorded cost estimate (USD) | Passed / recorded | Errors | Agent time (s) |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for condition, summary in report["summary"].items():
        selected = [case for case in report["cases"] if case["condition"] == condition]
        errors = sum(case["evaluation_state"] == "error" for case in selected)
        priced = any(
            call["cost_usd"] is not None
            for case in selected
            for call in case["accounting"]["calls"]
        )
        recorded = summary["known_cost_usd"] if priced else None
        lines.append(
            f"| {condition} | {money(recorded)}"
            f"{'' if summary['recorded_costs_complete'] else ' (incomplete)'} | "
            f"{summary['successes']}/{summary['tasks']} "
            f"| {errors} "
            f"| {summary['latency_seconds']:.2f} |"
        )
    lines.extend(
        [
            "",
            f"Savings for compared attempts: {money(report['cost_comparison']['savings_usd'])}",
            "",
            "Costs may be configured-price estimates. Missing evidence is not zero.",
            "",
        ]
    )
    comparison = report["cost_comparison"]
    progress = report["progress"]
    lines.extend(
        [
            "## Cost comparison so far",
            "",
            f"{progress['evaluated_attempts']} of {progress['expected_attempts']} "
            "task attempts evaluated. "
            f"{progress['error_attempts']} evaluation errors; "
            f"{progress['awaiting_result_attempts']} attempts awaiting results.",
            "",
            f"Comparison scope: {comparison['scope']}; "
            f"{comparison['compared_pairs']} of {comparison['planned_pairs']} "
            "task comparisons included.",
            "",
            "| Model selection method | Compared cost estimate (USD) | Passed / evaluated |",
            "| --- | ---: | ---: |",
            *[
                f"| {name} | {money(comparison[name]['cost_usd'])} | "
                f"{comparison[name]['successes']}/{comparison[name]['attempts']} |"
                for name in ("baseline", "routed")
            ],
            "",
            f"Estimated cost reduction (%): {comparison['savings_percent']}",
            "",
            "Failed evaluated attempts are included. "
            "This subset is not a forecast for unfinished work.",
            "Excluded comparisons: " + json.dumps(comparison["excluded_pairs"], sort_keys=True),
            "",
        ]
    )
    if campaign := report.get("campaign"):
        lines.extend(
            [
                "",
                "## Execution-graded quality",
                "",
                f"Suite: {campaign['suite']} ({campaign['split']}). "
                f"Coverage: {campaign['completed_agent_runs']}/{campaign['expected_agent_runs']}.",
                "",
                "| Condition | Passed / graded | Pass rate | Mean latency | p95 latency |",
                "| --- | ---: | ---: | ---: | ---: |",
            ]
        )
        for name, summary in campaign["summary"].items():
            rate = summary["pass_rate"]
            lines.append(
                f"| {name} | {summary['successes']}/{summary['graded']} | "
                f"{rate:.2%} | {summary['latency_mean_seconds']} | "
                f"{summary['latency_p95_seconds']} |"
                if rate is not None
                else f"| {name} | 0/0 | unavailable | unavailable | unavailable |"
            )
        lines.extend(
            [
                "",
                "Paired uncertainty (95%):",
                "",
                "```json",
                json.dumps(campaign["intervals"], indent=2),
                "```",
                "",
                "Exploratory results; repeated cases are clustered by task family.",
                "Infrastructure failures are separate from functional task failures.",
            ]
        )
    for case in report["cases"]:
        if case["accounting"]["gaps"]:
            lines.append(
                f"- {case['condition']}/{case['task_id']}: " + ", ".join(case["accounting"]["gaps"])
            )
    atomic_text(run / "report.md", "\n".join(lines) + "\n")
    with locked(run.parent / ".report-index.lock"):
        index_path = run.parent / "index.json"
        try:
            previous = {row["id"]: row for row in json.loads(index_path.read_text())}
        except (OSError, ValueError, TypeError, KeyError):
            previous = {}
        index = []
        for p in sorted(run.parent.glob("*/report.json"), reverse=True):
            if p.is_symlink() or p.parent.is_symlink() or p.parent.name == "backups":
                continue
            entry = {"id": p.parent.name, "path": f"{p.parent.name}/report.json"}
            if p == path:
                entry.update(
                    kind=report["kind"],
                    status=report["progress"]["status"],
                    split=report.get("campaign", {}).get("split"),
                )
            else:
                saved = previous.get(p.parent.name, {})
                entry.update({k: saved[k] for k in ("kind", "status", "split") if k in saved})
            index.append(entry)
        atomic_text(run.parent / "index.json", json.dumps(index, indent=2) + "\n")
    return path
