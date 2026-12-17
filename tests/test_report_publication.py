"""Exercise real report publication with fake workers; no Docker or inference."""

import json
import subprocess
from types import SimpleNamespace

import pytest

from agent_stack import campaign, evaluation, report


def test_small_evaluation_publishes_start_each_attempt_and_stop(tmp_path, config, monkeypatch):
    out = evaluation.runtime_dir(tmp_path, config)
    out.mkdir(parents=True)
    (out / "config.sha256").write_text("test")
    (tmp_path / "evals").mkdir()
    (tmp_path / "evals/tasks.jsonl").write_text(
        json.dumps({"id": "one", "question": "Compute one", "expected_answer": "1"}) + "\n"
    )
    config.evaluation.limit = 1
    snapshots = []
    original = report.write_report

    def publish(run):
        result = original(run)
        snapshots.append(json.loads(result.read_text())["progress"])
        return result

    def worker(root, *args, **kwargs):
        if "prepare" in args:
            return SimpleNamespace(stdout=json.dumps({"identity": "pid", "offset": 0}))
        if "--condition" in args:
            condition = args[args.index("--condition") + 1]
            run = next(p for p in (root / "artifacts").iterdir() if p.is_dir())
            folder = run / condition / "one"
            (folder / "requests.jsonl").write_text('{"status":200,"latency_seconds":1}\n')
            (folder / "rollouts.jsonl").write_text('{"reward":1}\n')
        return SimpleNamespace(stdout="{}")

    monkeypatch.setattr(campaign, "run_access", worker)
    monkeypatch.setattr(evaluation, "gym_command", lambda root, cfg, channel, args: args)
    monkeypatch.setattr(evaluation, "record_runtime", lambda *args: None)
    monkeypatch.setattr(
        evaluation.subprocess, "run", lambda command, **kw: worker(kw["cwd"], *command)
    )
    monkeypatch.setattr(report, "write_report", publish)
    monkeypatch.setattr(evaluation.subprocess, "check_output", lambda *a, **k: "[]")
    evaluation.orchestrate(tmp_path, config)
    assert [p["evaluated_attempts"] for p in snapshots] == [0, 1, 2, 2]
    assert [p["status"] for p in snapshots] == ["running"] * 3 + ["completed"]


@pytest.mark.parametrize("fail_start", [False, True])
def test_campaign_publishes_every_attempt_and_worker_start_failure(
    tmp_path, config, monkeypatch, fail_start
):
    run = tmp_path / "artifacts" / "test"
    run.mkdir(parents=True)
    manifest = {
        "run_id": "test",
        "task_ids": ["one"],
        "repeats": 1,
        "config": config.model_dump(mode="json"),
        "pricing": config.pricing.model_dump(),
        "config_sha256": "test",
        "cases": [],
    }
    (run / "tasks.json").write_text('[{"id":"one"}]')
    for condition in ("baseline", "routed"):
        folder = run / condition
        folder.mkdir()
        manifest["cases"].append(
            {
                "case_id": condition,
                "task_id": "one",
                "condition": condition,
                "directory": condition,
                "status": "pending",
            }
        )
        (folder / "requests.jsonl").write_text('{"status":200,"latency_seconds":1}\n')
        (folder / "verification.json").write_text("{}")
        (folder / "gym-result.json").write_text('{"reward":1}')
    monkeypatch.setattr(campaign, "create_run", lambda *a: (run, manifest))
    monkeypatch.setattr(campaign, "safe_replay", lambda *a: True)
    monkeypatch.setattr(campaign, "wait_file", lambda *a: None)
    monkeypatch.setattr(campaign, "gym_command", lambda *a, **kw: ["fake-gym"])

    def worker(*args, **kwargs):
        if fail_start:
            raise OSError("worker failed to start")
        return SimpleNamespace(wait=lambda **kw: 0)

    monkeypatch.setattr(subprocess, "Popen", worker)
    snapshots = []
    original = report.write_report

    def publish(path):
        result = original(path)
        snapshots.append(json.loads(result.read_text())["progress"])
        return result

    monkeypatch.setattr(report, "write_report", publish)
    if fail_start:
        with pytest.raises(OSError, match="worker failed"):
            campaign.orchestrate_campaign(tmp_path, config)
        assert [p["status"] for p in snapshots] == ["running", "interrupted"]
    else:
        campaign.orchestrate_campaign(tmp_path, config)
        assert [p["evaluated_attempts"] for p in snapshots] == [0, 1, 2, 2]
        assert [p["status"] for p in snapshots] == ["running"] * 3 + ["completed"]
