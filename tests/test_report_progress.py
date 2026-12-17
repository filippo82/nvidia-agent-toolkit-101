import copy
import math

import pytest

from agent_stack.report_progress import comparison_progress, evaluation_state


def attempt(task, condition, cost=1, *, repeat=0, state="evaluated", success=True):
    return {
        "task_id": task,
        "condition": condition,
        "repeat": repeat,
        "healthy": state == "evaluated",
        "evaluation_state": state,
        "success": success,
        "accounting": {"complete": cost is not None, "cost_usd": cost},
    }


def pair(task, b=10, r=3, **kwargs):
    return [attempt(task, "baseline", b, **kwargs), attempt(task, "routed", r, **kwargs)]


def test_partial_comparison_is_matched_and_keeps_failed_task_spend():
    cases = pair("done", success=False) + [attempt("unmatched", "baseline", 1000)]
    for case, latency in zip(cases, [3, 5, 1000], strict=True):
        case["latency_seconds"] = latency
    progress, cost = comparison_progress(
        cases, {"task_ids": ["done", "unmatched", "unstarted"], "status": "running"}
    )
    assert progress == {
        "status": "running",
        "expected_attempts": 6,
        "evaluated_attempts": 3,
        "error_attempts": 0,
        "awaiting_result_attempts": 3,
    }
    assert cost["scope"] == "partial"
    assert cost["compared_pairs"] == 1
    assert cost["baseline"] == {"cost_usd": 10, "successes": 0, "attempts": 1}
    assert cost["routed"] == {"cost_usd": 3, "successes": 0, "attempts": 1}
    assert cost["savings_usd"] == 7
    assert cost["savings_percent"] == 70
    assert cost["mean_latency_delta_seconds"] == 2
    assert cost["excluded_pairs"]["awaiting_result"] == 2


def test_exclusion_reasons_partition_pairs_without_hiding_other_spending():
    cases = pair("valid") + pair("error", state="error") + pair("unknown", r=None)
    cases += pair("duplicate") + [attempt("duplicate", "routed")]
    cases += [attempt("pending", "baseline", state="pending")]
    _, cost = comparison_progress(
        cases, {"task_ids": ["valid", "error", "unknown", "duplicate", "pending"]}
    )
    assert cost["compared_pairs"] == 1
    assert cost["excluded_pairs"] == {
        "evaluation_error": 1,
        "incomplete_cost": 1,
        "conflicting_records": 1,
        "awaiting_result": 1,
    }
    assert cost["baseline"]["cost_usd"] == 10


@pytest.mark.parametrize(
    "b,r,savings,percent", [(0, 0, 0, None), (0, 2, -2, None), (1, 2, -1, -100)]
)
def test_zero_and_negative_savings_are_preserved(b, r, savings, percent):
    _, cost = comparison_progress(pair("task", b, r), {"task_ids": ["task"]})
    assert cost["scope"] == "complete"
    assert cost["savings_usd"] == savings
    assert cost["savings_percent"] == percent


def test_repeated_attempts_must_match_task_and_repeat():
    cases = pair("task", repeat=0) + [attempt("task", "baseline", repeat=1)]
    progress, cost = comparison_progress(cases, {"task_ids": ["task"], "repeats": 2})
    assert progress["expected_attempts"] == 4
    assert cost["compared_pairs"] == 1
    assert cost["planned_pairs"] == 2


@pytest.mark.parametrize("bad", [None, -1, math.nan, math.inf, True])
def test_unknown_or_invalid_cost_never_becomes_zero(bad):
    cases = pair("task")
    cases[0]["accounting"].update(cost_usd=bad, complete=True)
    _, cost = comparison_progress(cases, {"task_ids": ["task"]})
    assert cost["scope"] == "unavailable"
    assert cost["savings_usd"] is None
    assert cost["baseline"]["cost_usd"] is None
    assert cost["excluded_pairs"]["incomplete_cost"] == 1


def test_pending_and_finished_invalid_results_have_distinct_states():
    assert evaluation_state({}, [], {}, False, {"status": "running"}) == "pending"
    assert evaluation_state({}, [], {}, False, {"status": "completed"}) == "error"
    assert evaluation_state({}, [{"status": 502}], {}, False, {}) == "error"
    assert evaluation_state({}, [], {"mask_sample": True}, False, {}) == "error"
    assert evaluation_state({}, [], {}, True, {}) == "evaluated"


def test_progress_does_not_mutate_saved_case_data():
    cases = pair("task")
    before = copy.deepcopy(cases)
    comparison_progress(cases, {"task_ids": ["task"]})
    assert cases == before
