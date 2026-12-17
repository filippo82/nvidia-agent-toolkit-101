import importlib.util
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from agent_stack.auxiliary import reconcile
from agent_stack.report import accounting

SPEC = importlib.util.spec_from_file_location(
    "stack_accounting", Path(__file__).parents[1] / "docker/stack_accounting/__init__.py"
)
PLUGIN = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PLUGIN)

IDENT = {"session_id": "s1", "turn_id": "t1", "task_id": "task1"}
PRICES = {"model": {"input_per_million": 1, "output_per_million": 2, "cache_read_per_million": 0.1}}


def trace():
    return {"calls": [], "gaps": [], "known_cost_usd": 0, "failed_call_ids": []}


def attempt(rec, request="request", retry=0, usage=None, **extra):
    fields = {
        "api_request_id": request,
        "retry_count": retry,
        "aux_task": "approval",
        "model": "model",
        **extra,
    }
    rec.observe("start", **fields)
    rec.observe("end", **fields, usage=usage or {"prompt_tokens": 100, "output_tokens": 10})


def result(rec, *, data=None, sessions=None, ready=True):
    data = data if data is not None else trace()
    reconcile(
        data,
        rec.path,
        PRICES,
        sessions or {"s1"},
        {"ready": ready, "settled": True, "boot_id": rec.boot_id},
        required=True,
    )
    return data


@pytest.fixture
def recorder(tmp_path):
    return PLUGIN.Recorder(tmp_path / "ledger.jsonl", identity=lambda: dict(IDENT))


def test_approval_usage_includes_cache_without_double_billing(recorder):
    recorder.observe("approval", surface="smart", command="private-command")
    attempt(
        recorder,
        usage={
            "prompt_tokens": 100,
            "input_tokens": 60,
            "cache_read_tokens": 40,
            "output_tokens": 10,
        },
        request_messages=["private-key"],
        error="private-body",
    )
    recorder.observe("session_end")
    data = result(recorder)
    assert data["complete"]
    assert data["cost_usd"] == pytest.approx((60 + 4 + 20) / 1e6)
    assert data["calls"][0]["role"] == "auxiliary:approval"
    assert "private" not in recorder.path.read_text()


def test_retries_are_distinct_and_overlap_is_counted_once(recorder):
    recorder.observe("approval", surface="smart")
    attempt(recorder, retry=0, error_type="ValidationError")
    attempt(recorder, retry=1)
    recorder.observe("session_end")
    data = trace()
    data["calls"] = [
        {
            "id": "native",
            "request_id": "request",
            "retry_count": 0,
            "model": "model",
            "role": "auxiliary:approval",
            "usage": {"prompt_tokens": 100, "completion_tokens": 10},
            "cost_usd": 0.00012,
            "cost_source": "model_pricing",
        }
    ]
    data = result(recorder, data=data)
    assert data["complete"]
    assert len(data["calls"]) == 2
    assert data["cost_usd"] == pytest.approx(0.00024)


@pytest.mark.parametrize(
    "damage,expected",
    [
        ("missing_end", "unfinished_auxiliary_call"),
        ("missing_completion", "auxiliary_completion_missing"),
        ("invalid", "invalid_auxiliary_event"),
        ("conflict", "conflicting_auxiliary_event"),
        ("wrong_boot", "auxiliary_capture_identity_mismatch"),
        ("missing_usage", "missing_usage:model"),
    ],
)
def test_incomplete_capture_never_becomes_free(recorder, damage, expected):
    recorder.observe("approval", surface="smart")
    attempt(recorder)
    recorder.observe("session_end")
    rows = [json.loads(line) for line in recorder.path.read_text().splitlines()]
    if damage == "missing_end":
        rows = [r for r in rows if r["event"] != "end"]
    elif damage == "missing_completion":
        rows = [r for r in rows if r["event"] != "session_end"]
    elif damage == "conflict":
        rows.append({**next(r for r in rows if r["event"] == "end"), "model": "other"})
    elif damage == "wrong_boot":
        rows = [{**r, "boot_id": "other"} for r in rows]
    elif damage == "missing_usage":
        for row in rows:
            if row["event"] == "end":
                row["usage"] = None
                row["outcome"] = "error"
    recorder.path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    if damage == "invalid":
        with recorder.path.open("a") as stream:
            stream.write("truncated{")
    data = result(recorder)
    assert expected in data["gaps"]
    assert data["cost_usd"] is None


def test_cross_session_records_do_not_change_case(recorder):
    attempt(recorder)
    recorder.observe("session_end")
    attempt(recorder, request="foreign", session_id="s2", turn_id="t2")
    recorder.observe("session_end", session_id="s2", turn_id="t2")
    data = result(recorder)
    assert data["complete"]
    assert len(data["calls"]) == 1


def test_writer_failure_does_not_escape_but_blocks_complete_accounting(recorder, tmp_path):
    good_path = recorder.path
    recorder.path = tmp_path / "blocked"
    recorder.path.mkdir()
    attempt(recorder)
    recorder.path = good_path
    recorder.observe("session_end")
    assert recorder.errors == 2
    assert "auxiliary_capture_write_error" in result(recorder)["gaps"]


def test_concurrent_hooks_write_whole_lines(recorder):
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda i: attempt(recorder, request=f"request-{i}"), range(60)))
    recorder.observe("session_end")
    data = result(recorder)
    assert data["complete"]
    assert len(data["calls"]) == 60


def test_duplicate_attempt_events_are_deduplicated(recorder):
    attempt(recorder)
    recorder.observe("session_end")
    rows = [json.loads(line) for line in recorder.path.read_text().splitlines()]
    with recorder.path.open("a") as stream:
        stream.write("".join(json.dumps(r) + "\n" for r in rows if r["event"] in {"start", "end"}))
    assert result(recorder)["complete"]
    assert len(result(recorder)["calls"]) == 1


def test_missing_approval_attempt_is_unreconciled(recorder):
    recorder.observe("approval", surface="smart")
    recorder.observe("session_end")
    assert "unreconciled_approval_usage" in result(recorder)["gaps"]


def test_capture_readiness_required(recorder):
    recorder.observe("session_end")
    assert "auxiliary_capture_not_ready" in result(recorder, ready=False)["gaps"]


def test_native_budget_exit_is_recorded_without_raw_error_text(recorder):
    recorder.observe(
        "session_end",
        completed=False,
        failed=False,
        interrupted=False,
        turn_exit_reason="max_iterations_reached(12)",
    )
    row = json.loads(recorder.path.read_text().splitlines()[-1])
    assert row["exit_kind"] == "budget_exhausted"
    assert "turn_exit_reason" not in row


def test_failed_native_attempt_with_usage_keeps_spend(tmp_path):
    path = tmp_path / "events.jsonl"
    rows = [
        {
            "atof_version": "0.1",
            "uuid": "call",
            "category": "llm",
            "kind": "scope",
            "scope_category": "start",
            "data": {"model": "route"},
        },
        {
            "atof_version": "0.1",
            "uuid": "failed",
            "kind": "mark",
            "parent_uuid": "call",
            "name": "switchyard.routing.llm_call",
            "data": {"outcome": "error"},
        },
        {
            "atof_version": "0.1",
            "uuid": "call",
            "kind": "scope",
            "category": "llm",
            "scope_category": "end",
            "data": {"model": "model", "usage": {"prompt_tokens": 100, "completion_tokens": 10}},
        },
    ]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    data = accounting(path, PRICES, "route")
    assert data["complete"]
    assert data["cost_usd"] == pytest.approx(0.00012)
    # One outer response cannot establish spend for multiple internal attempts.
    retry = {**rows[1], "uuid": "retry", "data": {"outcome": "ok"}}
    path.write_text("".join(json.dumps(r) + "\n" for r in [*rows, retry]))
    assert (
        "failed_upstream_calls_may_have_unreported_usage"
        in accounting(path, PRICES, "route")["gaps"]
    )
    rows[-1]["data"]["usage"] = {}
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert (
        "failed_upstream_calls_may_have_unreported_usage"
        in accounting(path, PRICES, "route")["gaps"]
    )
