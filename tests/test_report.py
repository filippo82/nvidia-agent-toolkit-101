import json
from pathlib import Path

import pytest

from agent_stack.report import accounting, build_report, price_usage, write_report


def events(model="capable", route="showcase/baseline", usage=None):
    usage = usage if usage is not None else {"prompt_tokens": 100, "completion_tokens": 50}
    return [
        {
            "atof_version": "0.1",
            "kind": "scope",
            "uuid": "call",
            "category": "llm",
            "scope_category": "start",
            "data": {"request": {"model": route}},
        },
        {
            "atof_version": "0.1",
            "kind": "mark",
            "uuid": "decision",
            "name": "switchyard.routing.decision",
            "data": {"served_model": model, "algorithm": "passthrough"},
        },
        {
            "atof_version": "0.1",
            "kind": "scope",
            "uuid": "call",
            "category": "llm",
            "scope_category": "end",
            "data": {"annotated_response": {"model": model, "usage": usage}},
        },
    ]


def save(path, records):
    path.write_text("".join(json.dumps(record) + "\n" for record in records))


PRICES = {
    "capable": {"input_per_million": 10, "output_per_million": 20},
    "efficient": {"input_per_million": 1, "output_per_million": 2},
}


def test_actual_relay_011_exporter_fixture():
    result = accounting(
        Path(__file__).parent / "fixtures/relay-0.11.0.jsonl",
        {"actual-model": {"input_per_million": 2, "output_per_million": 4}},
        "showcase/baseline",
    )
    assert result["complete"]
    assert result["route_confirmed"]
    assert result["cost_usd"] == pytest.approx(0.00004)


def test_cache_and_reasoning_not_double_counted():
    rates = {"m": {"input_per_million": 10, "output_per_million": 20, "cache_read_per_million": 1}}
    cost, source = price_usage(
        {
            "prompt_tokens": 100,
            "completion_tokens": 50,
            "cache_read_tokens": 40,
            "reasoning_tokens": 20,
        },
        "m",
        rates,
    )
    assert cost == pytest.approx((60 * 10 + 40 + 50 * 20) / 1e6)
    assert source == "model_pricing"


def test_reported_zero_preserved_and_foreign_currency_rejected():
    assert price_usage({"cost": {"total": 0}}, "unknown", {})[0] == 0
    assert price_usage({"cost": {"total": 1, "currency": "CHF"}}, "unknown", {})[0] is None
    assert price_usage({"prompt_tokens": 2}, "capable", PRICES)[0] is None


def test_duplicate_end_not_billed_twice(tmp_path):
    path = tmp_path / "events.jsonl"
    records = events()
    save(path, records + [records[-1]])
    result = accounting(path, PRICES, "showcase/baseline")
    assert result["complete"]
    assert result["cost_usd"] == pytest.approx(0.002)
    assert len(result["calls"]) == 1


def test_routing_overhead_without_tokens_is_incomplete(tmp_path):
    path = tmp_path / "events.jsonl"
    save(
        path,
        events()
        + [
            {
                "atof_version": "0.1",
                "kind": "mark",
                "uuid": "judge",
                "name": "switchyard.routing.llm_call",
                "data": {"call_role": "routing", "outcome": "success"},
            }
        ],
    )
    result = accounting(path, PRICES, "showcase/baseline")
    assert not result["complete"]
    assert "routing_call_usage_missing" in result["gaps"]


def test_internal_answer_metrics_are_not_added(tmp_path):
    path = tmp_path / "events.jsonl"
    save(
        path,
        events()
        + [
            {
                "atof_version": "0.1",
                "kind": "mark",
                "uuid": "tokens",
                "data": {
                    "measurements": [
                        {
                            "name": "switchyard.routing.llm_tokens",
                            "value": 100,
                            "attributes": {
                                "call_role": "answer",
                                "token_type": "input",
                                "target_model": "capable",
                            },
                        }
                    ]
                },
            }
        ],
    )
    assert accounting(path, PRICES, "showcase/baseline")["cost_usd"] == pytest.approx(0.002)


def make_run(tmp_path, config, routed_model="efficient", healthy=True):
    run = tmp_path / "run"
    run.mkdir()
    config.evaluation.limit = 1
    manifest = {
        "run_id": "run",
        "task_ids": ["task"],
        "config": config.model_dump(),
        "pricing": {"as_of": "2026-11-02", "source": "test", "models": PRICES},
        "config_sha256": "test",
        "cases": [],
    }
    for condition, model in [("baseline", "capable"), ("routed", routed_model)]:
        folder = run / condition / "task"
        folder.mkdir(parents=True)
        manifest["cases"].append(
            {"condition": condition, "task_id": "task", "directory": f"{condition}/task"}
        )
        save(folder / "events.jsonl", events(model, f"showcase/{condition}"))
        save(folder / "requests.jsonl", [{"status": 200, "latency_seconds": 1}])
        save(
            folder / "rollouts.jsonl", [{"reward": 1 if healthy else 0, "mask_sample": not healthy}]
        )
    (run / "manifest.json").write_text(json.dumps(manifest))
    return run


def campaign_run(tmp_path, config):
    run = make_run(tmp_path, config)
    manifest = json.loads((run / "manifest.json").read_text())
    manifest.update(
        suite="coding-data-1.0.2", split="pilot", repeats=1, seed=42, dataset_sha256="x"
    )
    for case in manifest["cases"]:
        case.update(repeat=0, category="python", family="brackets", difficulty="medium")
    (run / "manifest.json").write_text(json.dumps(manifest))
    (run / "tasks.json").write_text(
        json.dumps(
            [
                {
                    "id": "task",
                    "family": "brackets",
                    "question": "Implement balanced brackets in solution.py.",
                    "outputs": ["solution.py"],
                    "tests": ["PRIVATE_TEST_INPUT"],
                    "expected": ["PRIVATE_EXPECTED_ANSWER"],
                    "reference": "PRIVATE_REFERENCE_SOLUTION",
                }
            ]
        )
    )
    return run


def test_task_context_and_checks_export_only_public_fields(tmp_path, config):
    run = campaign_run(tmp_path, config)
    for condition in ("baseline", "routed"):
        (run / condition / "task" / "verification.json").write_text(
            json.dumps(
                {
                    "passed": True,
                    "checks": [
                        {"name": "tool_use", "passed": True, "raw_error": "PRIVATE_ERROR"},
                        {"name": "hidden_test_0", "passed": False, "expected": "PRIVATE_ANSWER"},
                        {"name": "solution.py", "passed": True},
                        {"name": "PRIVATE_ERROR_NAME", "passed": False},
                        {"name": "required_files", "passed": "true"},
                    ],
                    "grading_seconds": 0.5,
                }
            )
        )
    report = build_report(run)
    assert report["task_details"]["task"] == {
        "title": "Check balanced brackets",
        "instructions": "Implement balanced brackets in solution.py.",
        "outputs": ["solution.py"],
        "category": "python",
        "family": "brackets",
        "difficulty": "medium",
    }
    assert report["task_repeats"] == 1
    assert report["cases"][0]["checks"] == [
        {"name": "tool_use", "passed": True},
        {"name": "hidden_test_0", "passed": False},
        {"name": "solution.py", "passed": True},
    ]
    assert "PRIVATE_" not in json.dumps(report)


def test_integration_instructions_come_from_saved_input(tmp_path, config):
    run = make_run(tmp_path, config)
    save(
        run / "baseline/task/input.jsonl",
        [{"question": "The saved assignment.", "answer": "PRIVATE_ANSWER", "key": "PRIVATE_KEY"}],
    )
    report = build_report(run)
    assert report["task_details"]["task"]["instructions"] == "The saved assignment."
    assert report["task_details"]["task"]["outputs"] is None
    assert "PRIVATE_" not in json.dumps(report)


@pytest.mark.parametrize("content", [None, "invalid JSON", "null", "[]"])
def test_optional_task_artifacts_do_not_break_historical_reports(tmp_path, config, content):
    run = campaign_run(tmp_path, config)
    (run / "tasks.json").unlink()
    if content is not None:
        (run / "tasks.json").write_text(content)
        (run / "baseline/task/verification.json").write_text(content)
        (run / "baseline/task/input.jsonl").write_text(content)
    report = build_report(run)
    assert report["task_details"]["task"]["instructions"] is None
    assert report["task_details"]["task"]["outputs"] is None
    assert report["cases"][0]["checks"] is None
    assert report["summary"]["baseline"]["successes"] == 1


def test_metadata_includes_tasks_without_recorded_attempts(tmp_path, config):
    run = campaign_run(tmp_path, config)
    manifest = json.loads((run / "manifest.json").read_text())
    manifest["task_ids"].append("unstarted")
    manifest["cases"].append(
        {
            "task_id": "unstarted",
            "condition": "baseline",
            "directory": "baseline/unstarted",
            "category": "data",
            "family": "csv_totals",
            "difficulty": "hard",
            "repeat": 0,
        }
    )
    (run / "manifest.json").write_text(json.dumps(manifest))
    report = build_report(run)
    assert list(report["task_details"]) == ["task", "unstarted"]
    assert report["task_details"]["unstarted"]["title"] == "Sum CSV amounts by group"
    assert len(report["cases"]) == 2
    assert report["campaign"]["expected_agent_runs"] == 4
    assert report["campaign"]["accuracy_difference_pp"] is None


@pytest.mark.parametrize("kind", ["timeout", "http", "transport", "invalid_response", "execution"])
def test_execution_problem_exports_category_without_raw_errors(tmp_path, config, kind):
    run = make_run(tmp_path, config)
    save(
        run / "baseline/task/requests.jsonl",
        [{"status": 504, "latency_seconds": 5, "error_kind": kind, "error": "PRIVATE_ERROR"}],
    )
    report = build_report(run)
    assert report["cases"][0]["execution_problem"] == kind
    assert not report["cases"][0]["healthy"]
    assert "PRIVATE_ERROR" not in json.dumps(report)


def test_step_limit_keeps_failed_outcome_even_with_passing_checks(tmp_path, config):
    run = campaign_run(tmp_path, config)
    folder = run / "baseline/task"
    save(folder / "rollouts.jsonl", [{"reward": 0}])
    (folder / "verification.json").write_text(
        json.dumps(
            {
                "task_failure": "agent_budget_exhausted",
                "passed": False,
                "checks": [{"name": "tool_use", "passed": True}],
            }
        )
    )
    case = build_report(run)["cases"][0]
    assert case["healthy"]
    assert not case["success"]
    assert case["task_failure"] == "agent_budget_exhausted"
    assert case["checks"] == [{"name": "tool_use", "passed": True}]


def test_matched_comparison_and_failed_task_spend(tmp_path, config):
    run = make_run(tmp_path, config, healthy=False)
    report = build_report(run)
    assert report["savings_percent"] == pytest.approx(90)
    assert report["summary"]["baseline"]["cost_usd"] == pytest.approx(0.002)
    assert report["summary"]["baseline"]["successes"] == 0
    assert report["summary"]["baseline"]["cost_per_success_usd"] is None
    write_report(run)
    assert json.loads((tmp_path / "index.json").read_text())[0]["path"] == "run/report.json"


def test_missing_prices_suppress_savings(tmp_path, config):
    run = make_run(tmp_path, config, routed_model="unpriced")
    assert build_report(run)["savings_percent"] is None


def test_new_run_requires_capture_even_without_visible_approvals(tmp_path, config):
    run = make_run(tmp_path, config)
    manifest = json.loads((run / "manifest.json").read_text())
    manifest["auxiliary_capture_schema"] = 1
    (run / "manifest.json").write_text(json.dumps(manifest))
    report = build_report(run)
    assert report["savings_usd"] is None
    assert "missing_auxiliary_ledger" in report["cases"][0]["accounting"]["gaps"]


def test_reconciled_approval_in_report_enables_real_comparison(tmp_path, config):
    run = make_run(tmp_path, config)
    manifest = json.loads((run / "manifest.json").read_text())
    manifest["auxiliary_capture_schema"] = 1
    (run / "manifest.json").write_text(json.dumps(manifest))
    for condition in ("baseline", "routed"):
        folder = run / condition / "task"
        save(
            folder / "requests.jsonl",
            [{"status": 200, "latency_seconds": 1, "session_id": condition}],
        )
        (folder / "capture.json").write_text(
            json.dumps({"ready": True, "settled": True, "boot_id": "boot"})
        )
        base = {"schema_version": 1, "boot_id": "boot", "session_id": condition, "turn_id": "turn"}
        fields = {
            "api_request_id": "approval-" + condition,
            "retry_count": 0,
            "aux_task": "approval",
            "model": "capable",
        }
        save(
            folder / "auxiliary-usage.jsonl",
            [
                {**base, "event": "approval"},
                {**base, "event": "start", **fields},
                {
                    **base,
                    "event": "end",
                    **fields,
                    "usage": {"prompt_tokens": 100, "completion_tokens": 50},
                },
                {
                    **base,
                    "event": "session_end",
                    "writer_errors": 0,
                    "started": 1,
                    "finished": 1,
                    "approvals": 1,
                },
            ],
        )
        (folder / "hermes-response.json").write_text(
            json.dumps(
                {
                    "output": [
                        {
                            "type": "function_call_output",
                            "output": json.dumps({"approval": "auto-approved by smart approval"}),
                        }
                    ]
                }
            )
        )
    report = build_report(run)
    assert report["summary"]["baseline"]["cost_usd"] == pytest.approx(0.004)
    assert report["summary"]["routed"]["cost_usd"] == pytest.approx(0.0022)
    assert report["savings_percent"] == pytest.approx(45)
    assert {row["role"] for row in report["cost_by_model"]} == {"answer", "auxiliary:approval"}


@pytest.mark.parametrize("field", ["approval", "error"])
def test_guardian_usage_suppresses_complete_cost_claim(tmp_path, config, field):
    run = make_run(tmp_path, config)
    response = {
        "output": [
            {
                "type": "function_call_output",
                "output": json.dumps({field: "auto-approved by smart approval"}),
            }
        ]
    }
    (run / "baseline/task/hermes-response.json").write_text(json.dumps(response))
    report = build_report(run)
    assert report["summary"]["baseline"]["cost_usd"] is None
    assert report["summary"]["baseline"]["known_cost_usd"] > 0
    assert report["savings_percent"] is None
    assert "unreconciled_approval_usage" in report["cases"][0]["accounting"]["gaps"]


def test_missing_condition_suppresses_savings(tmp_path, config):
    run = make_run(tmp_path, config)
    manifest = json.loads((run / "manifest.json").read_text())
    manifest["cases"].pop()
    (run / "manifest.json").write_text(json.dumps(manifest))
    assert build_report(run)["savings_usd"] is None


def test_negative_savings_are_preserved(tmp_path, config):
    run = make_run(tmp_path, config, routed_model="capable")
    save(
        run / "routed/task/events.jsonl",
        events("capable", "showcase/routed", {"prompt_tokens": 200, "completion_tokens": 100}),
    )
    assert build_report(run)["savings_percent"] == pytest.approx(-100)


def test_open_model_scope_is_incomplete(tmp_path):
    path = tmp_path / "events.jsonl"
    save(path, events()[:-1])
    assert "unfinished_llm_calls" in accounting(path, PRICES, "showcase/baseline")["gaps"]


def test_partial_report_uses_reconciled_pairs_and_preserves_legacy_totals(tmp_path, config):
    run = make_run(tmp_path, config)
    manifest = json.loads((run / "manifest.json").read_text())
    manifest.update(task_ids=["task", "not-started"], status="running")
    (run / "manifest.json").write_text(json.dumps(manifest))
    # A genuine graded task failure must retain its full cost in the comparison.
    save(run / "routed/task/rollouts.jsonl", [{"reward": 0}])
    report = build_report(run)
    assert report["savings_usd"] is None
    assert report["summary"]["baseline"]["cost_usd"] is None
    assert report["summary"]["baseline"]["recorded_costs_complete"]
    assert report["cost_comparison"]["savings_percent"] == pytest.approx(90)
    assert report["cost_comparison"]["routed"]["successes"] == 0
    assert report["progress"]["evaluated_attempts"] == 2
    assert report["progress"]["awaiting_result_attempts"] == 2
    assert report["generated_at"].endswith("+00:00")


def test_parallel_report_publication_keeps_json_and_index_readable(tmp_path, config):
    import shutil
    import threading
    from concurrent.futures import ThreadPoolExecutor

    run = make_run(tmp_path, config)
    other = tmp_path / "another"
    shutil.copytree(run, other)
    write_report(run)
    errors = []
    stop = threading.Event()

    def reader():
        while not stop.is_set():
            for path in [run / "report.json", tmp_path / "index.json"]:
                try:
                    json.loads(path.read_text())
                except Exception as error:
                    errors.append(error)

    thread = threading.Thread(target=reader)
    thread.start()
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(write_report, [run, other] * 8))
    finally:
        stop.set()
        thread.join()
    assert not errors
    assert {entry["id"] for entry in json.loads((tmp_path / "index.json").read_text())} == {
        "run",
        "another",
    }
    assert not list(run.glob(".report.json-*"))
    assert (run / "report.json").stat().st_mode & 0o444 == 0o444
