import io
import json
import subprocess
import tarfile

import pytest

from agent_stack.campaign import access_control, campaign_config, classify_turn, safe_replay
from agent_stack.grading import unpack
from agent_stack.statistics import campaign_statistics


def mock_readiness(monkeypatch, health_change=None, live_change=None):
    from agent_stack import access

    health = {
        "status": "ok",
        "gateway_busy": False,
        "active_agents": 0,
        "pid": 73,
        "api_server": {"active_runs": 0},
        **(health_change or {}),
    }
    live = {"pid": 73, "expected_pid": 73, "active_agents": 0, "work_count": 0}
    live.update(live_change or {})
    monkeypatch.setenv("HERMES_API_KEY", "test-only")
    monkeypatch.setattr(access, "config", lambda: {"hermes": {"api_port": 8642}})
    monkeypatch.setattr(
        access.urllib.request, "urlopen", lambda *a, **k: io.StringIO(json.dumps(health))
    )
    resets = []

    def remote(code, *args, **kwargs):
        if "query_gateway_control" in code:
            return json.dumps(live)
        resets.append(code)
        return '{"offset":0}'

    monkeypatch.setattr(access, "sandbox_exec", remote)
    return resets


@pytest.mark.parametrize(
    "health,live",
    [
        ({}, {"active_agents": 1, "work_count": 1}),
        ({}, {"active_agents": 1}),
        ({}, {"work_count": 1}),  # Native work list includes async delegations.
        ({"api_server": {"active_runs": 1}}, {}),
        ({"status": "degraded"}, {}),
        ({"pid": 74}, {}),
        ({}, {"expected_pid": 74}),
        ({}, {"pid": None}),
        ({}, {"active_agents": None}),
        ({}, {"active_agents": False}),
        ({}, {"work_count": None}),
    ],
)
def test_campaign_does_not_reset_workspace_without_confirmed_live_idle(monkeypatch, health, live):
    from agent_stack import access

    resets = mock_readiness(monkeypatch, health, live)
    with pytest.raises(RuntimeError, match="busy or not ready") as error:
        access.prepare(campaign=True)
    assert resets == []
    assert "finish interactive work" in str(error.value)


def test_stale_busy_health_snapshot_does_not_block_confirmed_live_idle(monkeypatch):
    from agent_stack import access

    resets = mock_readiness(monkeypatch, {"gateway_busy": True, "active_agents": 1})
    access.prepare(campaign=True)
    assert len(resets) == 1


@pytest.mark.parametrize("payload", ["null", "[]", "{}", "not JSON"])
def test_missing_or_malformed_live_query_never_resets_workspace(monkeypatch, payload):
    from agent_stack import access

    mock_readiness(monkeypatch)
    calls = []

    def remote(code, **kwargs):
        calls.append(code)
        return payload

    monkeypatch.setattr(access, "sandbox_exec", remote)
    with pytest.raises(RuntimeError):
        access.prepare(campaign=True)
    assert len(calls) == 1
    assert "shutil.rmtree" not in calls[0]


@pytest.mark.parametrize("stderr", [None, "Traceback details\nRuntimeError: Hermes is busy\n"])
def test_control_failure_exposes_helper_error_without_retry(tmp_path, monkeypatch, stderr):
    from agent_stack import campaign

    calls = []

    def fail(*args, **kwargs):
        calls.append(args)
        raise subprocess.CalledProcessError(1, ["access"], stderr=stderr)

    monkeypatch.setattr(campaign, "run_access", fail)
    with pytest.raises(RuntimeError) as error:
        access_control(tmp_path, "prepare-campaign", out=tmp_path)
    assert "Access prepare-campaign failed:" in str(error.value)
    assert ("Hermes is busy" if stderr else "inspect the OpenShell logs") in str(error.value)
    assert len(calls) == 1


def test_successful_control_preserves_json_output(tmp_path, monkeypatch):
    from agent_stack import campaign

    result = subprocess.CompletedProcess([], 0, stdout='{"capture":{"ready":true}}\n')
    monkeypatch.setattr(campaign, "run_access", lambda *a, **k: result)
    assert json.loads(access_control(tmp_path, "prepare-campaign", out=tmp_path).stdout)["capture"][
        "ready"
    ]


def test_campaign_config_uses_artifact_resource_and_preserves_serial_agent():
    native = campaign_config("http://localhost:1234", 180, "/stack/artifacts/run")
    assert "toolkit_eval" in native["reasoning"]["resources_servers"]
    agent = native["remote_agent"]["responses_api_agents"]["remote_agent"]
    assert agent["concurrency"] == 1
    assert agent["max_steps"] == 1
    assert agent["run_timeout_secs"] >= 300


def test_resume_requires_confirmed_native_completion(tmp_path):
    (tmp_path / "requests.jsonl").write_text('{"status":200}\n')
    (tmp_path / "hermes-response.json").write_text('{"status":"completed"}')
    assert not safe_replay(tmp_path)
    (tmp_path / "capture.json").write_text('{"settled":true}')
    assert safe_replay(tmp_path)
    (tmp_path / "requests.jsonl").write_text('{"status":504}\n')
    assert not safe_replay(tmp_path)


@pytest.mark.parametrize(
    "kind,expected",
    [
        ("budget_exhausted", "agent_budget_exhausted"),
        ("incomplete", None),
        ("failed", None),
        ("interrupted", None),
    ],
)
def test_incomplete_api_reply_requires_native_exit_evidence(tmp_path, kind, expected):
    (tmp_path / "hermes-response.json").write_text('{"status":"incomplete"}')
    (tmp_path / "auxiliary-usage.jsonl").write_text(
        json.dumps({"event": "session_end", "session_id": "native", "exit_kind": kind}) + "\n"
    )
    requests = [{"status": 200, "session_id": "native"}]
    if expected:
        assert classify_turn(tmp_path, requests) == expected
    else:
        with pytest.raises(RuntimeError):
            classify_turn(tmp_path, requests)


@pytest.mark.parametrize("name,link", [("../escape", False), ("link", True)])
def test_unsafe_artifacts_rejected(tmp_path, name, link):
    bundle = tmp_path / "workspace.tar.gz"
    with tarfile.open(bundle, "w:gz") as archive:
        member = tarfile.TarInfo(name)
        if link:
            member.type = tarfile.SYMTYPE
            member.linkname = "/etc/passwd"
        archive.addfile(member, io.BytesIO())
    with pytest.raises(ValueError, match="Unsafe"):
        unpack(bundle, tmp_path / "out")
    assert not (tmp_path / "escape").exists()


def test_paired_intervals_group_repeats_and_preserve_failures():
    cases = []
    for repeat in range(3):
        for condition in ("baseline", "routed"):
            cases.append(
                {
                    "task_id": "task",
                    "repeat": repeat,
                    "family": "family",
                    "category": "python",
                    "difficulty": "medium",
                    "condition": condition,
                    "healthy": True,
                    "success": condition == "baseline",
                    "latency_seconds": 2,
                    "accounting": {
                        "complete": True,
                        "known_cost_usd": 1 if condition == "baseline" else 0.5,
                        "calls": [],
                    },
                }
            )
    manifest = {"task_ids": ["task"], "repeats": 3, "seed": 42, "suite": "v1", "split": "main"}
    result = campaign_statistics(cases, manifest, True, samples=100)
    assert result["accuracy_difference_pp"] == -100
    assert result["intervals"]["accuracy_difference_pp"] == {"low": -100, "high": -100}
    assert result["intervals"]["savings_percent"] == {"low": 50, "high": 50}
    assert result["summary"]["routed"]["pass_rate"] == 0
    assert result["summary"]["routed"]["cost_per_success_usd"] is None
    assert campaign_statistics(cases[:-1], manifest, False)["intervals"] is None
    assert campaign_statistics(cases + [cases[0]], manifest, True)["intervals"] is None
    wrong_tasks = [{**case, "task_id": "unexpected"} for case in cases]
    assert campaign_statistics(wrong_tasks, manifest, True)["intervals"] is None
