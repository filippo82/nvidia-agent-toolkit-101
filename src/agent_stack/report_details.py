"""Optional, public task context for offline reports; never export reference answers."""

import json
import re

TITLES = {
    "sum": "Sum squares using Python",
    "csv": "Calculate a total from a CSV file",
    "repair": "Implement and check triangular numbers",
    "brackets": "Check balanced brackets",
    "ranges": "Parse integer ranges",
    "group_records": "Group and total records",
    "paths": "Normalize relative paths",
    "roman": "Convert numbers to Roman numerals",
    "clamp": "Repair number bounds",
    "unique": "Repair duplicate removal",
    "runs": "Repair run-length encoding",
    "windows": "Repair sliding-window sums",
    "intervals": "Repair interval merging",
    "csv_totals": "Sum CSV amounts by group",
    "json_counts": "Count JSON records by group",
    "csv_latest": "Select the latest CSV records",
    "json_flatten": "Flatten a JSON object",
    "csv_join": "Combine users and orders",
    "inventory": "Update inventory and report shortages",
    "logs": "Summarize logs and extract errors",
    "split_records": "Separate active records",
    "file_index": "Index text files",
    "reconcile": "Compare two sets of records",
}


def optional_json(path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def task_details(run, manifest):
    saved = optional_json(run / "tasks.json", []) if manifest.get("suite") else []
    saved = (
        {t["id"]: t for t in saved if isinstance(t, dict) and isinstance(t.get("id"), str)}
        if isinstance(saved, list)
        else {}
    )
    planned = {c["task_id"]: c for c in manifest["cases"]}
    details = {}
    for task_id in manifest["task_ids"]:
        task = saved.get(task_id, {})
        meta = {**planned.get(task_id, {}), **task}
        family = meta.get("family") if isinstance(meta.get("family"), str) else None
        question = task.get("question")
        outputs = task.get("outputs")
        details[task_id] = {
            "title": TITLES.get(family, task_id),
            "instructions": question if isinstance(question, str) else None,
            "outputs": [name for name in outputs if isinstance(name, str)]
            if isinstance(outputs, list)
            else None,
            **{
                k: meta[k]
                for k in ("category", "difficulty", "family")
                if isinstance(meta.get(k), str)
            },
        }
    return details


def add_saved_instructions(detail, folder, task_id):
    if detail["instructions"]:
        return
    try:
        lines = (folder / "input.jsonl").read_text().splitlines()
        row = json.loads(lines[0]) if len(lines) == 1 else {}
        question = row.get("question") if isinstance(row, dict) else None
        if isinstance(question, str):
            detail["instructions"] = question
            detail["title"] = TITLES.get(task_id, detail["title"])
    except (OSError, ValueError):
        pass


def check_results(verified, outputs):
    checks = verified.get("checks")
    if not isinstance(checks, list):
        return None
    return [
        {"name": c["name"], "passed": c["passed"]}
        for c in checks
        if isinstance(c, dict)
        and isinstance(c.get("name"), str)
        and type(c.get("passed")) is bool
        and (
            c["name"] in {"tool_use", "required_files", "input_unchanged"}
            or re.fullmatch(r"hidden_test_\d+", c["name"])
            or c["name"] in (outputs or [])
        )
    ]


def execution_problem(requests, item, result, healthy):
    if healthy:
        return None
    for request in requests:
        kind = request.get("error_kind")
        if kind in {"timeout", "http", "transport", "invalid_response", "execution"}:
            return kind
    if any(r.get("status") != 200 for r in requests):
        return "request_failed"
    if item.get("infrastructure_error") or result.get("failure_kind"):
        return "evaluation_failed"
    return "missing_result" if not result else "evaluation_incomplete"
