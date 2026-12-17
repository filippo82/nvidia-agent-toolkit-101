import json
from collections import Counter

import pytest

from agent_stack.grading import grade
from agent_stack.suite import (
    FUNCTIONS,
    buggy_reference,
    expected_files,
    generate,
    reference,
    schedule,
)


def test_frozen_suite_size_splits_and_balanced_pairs():
    tasks = generate()
    assert len(tasks) == 100
    assert Counter(t["category"] for t in tasks) == dict.fromkeys(
        ["python", "data", "repair", "workflow"], 25
    )
    assert len({t["family"] for t in tasks}) == 20
    assert generate() == tasks
    pilot = generate("pilot")
    assert len(pilot) == 20
    assert not {t["id"] for t in pilot} & {t["id"] for t in tasks}
    plan = schedule(tasks, 3)
    assert len(plan) == len({c["case_id"] for c in plan}) == 600
    assert Counter(c["condition"] for c in plan[::2]) == {"baseline": 150, "routed": 150}
    for a, b in zip(plan[::2], plan[1::2], strict=True):
        assert (a["task_id"], a["repeat"]) == (b["task_id"], b["repeat"])
        assert a["condition"] != b["condition"]


@pytest.mark.parametrize("task", generate(), ids=lambda t: t["id"])
def test_reference_passes_and_missing_or_wrong_outputs_fail(task, tmp_path):
    events = tmp_path / "events.jsonl"
    events.write_text(json.dumps({"category": "tool", "scope_category": "end"}))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    if task["category"] in {"python", "repair"}:
        (workspace / "solution.py").write_text(FUNCTIONS[task["family"]][1])

        def execute(_, inputs, image):
            return {
                "results": [reference(task["family"], value) for value in inputs],
                "mutated": [False] * len(inputs),
            }
    else:
        for name, content in task["expected"].items():
            (workspace / name).write_text(content)
        execute = None
    kwargs = {"execute": execute} if execute else {}
    assert grade(task, workspace, events, "unused", **kwargs)["passed"]
    (workspace / task["outputs"][0]).unlink()
    assert not grade(task, workspace, events, "unused", **kwargs)["passed"]


@pytest.mark.parametrize("family", list(FUNCTIONS)[5:])
def test_seeded_repair_bug_fails_hidden_tests(family):
    namespace = {}
    exec(buggy_reference(family), namespace)
    task = next(t for t in generate("pilot") if t["family"] == family)
    assert [namespace["solve"](x) for x in task["tests"]] != task["expected"]


def test_produced_files_and_tool_evidence_are_both_required(tmp_path):
    task = next(t for t in generate("pilot") if t["category"] == "data")
    for name, value in task["expected"].items():
        (tmp_path / name).write_text(value)
    events = tmp_path / "events.jsonl"
    events.write_text("")
    assert not grade(task, tmp_path, events, "unused")["passed"]
    events.write_text('{"category":"tool","scope_category":"end"}\n')
    assert grade(task, tmp_path, events, "unused")["passed"]
    (tmp_path / "result.json").write_text('{"looks_plausible":true}')
    assert not grade(task, tmp_path, events, "unused")["passed"]


def test_reference_oracles_against_hand_calculated_examples():
    assert reference("roman", 1994) == "MCMXCIV"
    assert reference("paths", "a/../../escape") is None
    assert reference("brackets", "{[()]}") is True
    assert reference("brackets", "{[(])}") is False
    assert reference("clamp", [[-9, 0, 9], 5, -5]) == [-5, 0, 5]
    assert reference("intervals", [[4, 1], [4, 5]]) == [[1, 5]]
    assert reference("windows", [[1, 2, 3], 2]) == [3, 5]
    files = {"input.csv": "group,amount\ncafé,0.10\ncafé,0.20\npear,-0.05\n"}
    assert json.loads(expected_files("csv_totals", files)["result.json"]) == {
        "café": "0.30",
        "pear": "-0.05",
    }
    files = {"input.csv": "id,revision,value\na,1,old\na,2,first\na,2,last\n"}
    assert json.loads(expected_files("csv_latest", files)["result.json"]) == [
        {"id": "a", "revision": 2, "value": "last"}
    ]
