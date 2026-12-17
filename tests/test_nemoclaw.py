"""Offline contract checks for the pinned NemoClaw bundle and local Gym transport."""

import json
import sys
import threading
import time
import tomllib
import urllib.request
from pathlib import Path

import pytest
import yaml

from agent_stack import cli, nemoclaw, transport
from agent_stack.config import render


@pytest.fixture
def managed(config):
    cfg = config
    cfg.deployment.socket = "unix:///tmp/toolkit.sock"
    return cfg


def test_nemoclaw_config_and_identity(tmp_path, managed, monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "do-not-render")
    old = tmp_path / ".runtime/config.json"
    old.parent.mkdir()
    old.write_text("retained")
    out = render(managed, tmp_path)
    preview = (out / "deployment.preview.yaml").read_text()
    assert "do-not-render" not in preview
    data = yaml.safe_load(preview)
    assert data["apiVersion"] == "nemoclaw.nvidia.com/v1alpha1"
    uid = data["metadata"]["uid"]
    spec = data["spec"]
    assert spec["gateway"]["management"] == "managed"
    assert spec["inferenceProviders"]["hosted"]["credential"] == {"env": "NVIDIA_API_KEY"}
    sandbox = spec["sandboxes"][managed.hermes.sandbox_name]
    assert (
        spec["policies"][sandbox["network"]["policyRef"]]["landlock"]["compatibility"]
        == "hard_requirement"
    )
    harness = sandbox["harness"]
    assert harness["kind"] == "nvidia.fabric.hermes"
    assert harness["settings"]["interfaces"] == {"api": {"port": 8642}}
    plugin = harness["relay"]["plugins"]["dynamic"][0]
    assert plugin["config"]["switchyard_config_path"] == "/etc/hermes/switchyard.toml"
    router = tomllib.loads((out / "settings/switchyard.toml").read_text())
    assert router["llm_clients"]["nvidia"]["api_key_env"] == "OPENAI_API_KEY"
    assert router["routes"]["routed"]["type"] == "stage_router"
    config = yaml.safe_load((out / "settings/config.yaml").read_text())
    assert config["auxiliary"]["approval"]["model"] == router["targets"]["capable"]["id"]
    assert "approvals" not in config
    assert "plugins" not in config
    before = (out / "config.sha256").read_text()
    render(managed, tmp_path)
    assert (out / "config.sha256").read_text() == before
    assert old.read_text() == "retained"
    managed.hermes.max_turns += 1
    render(managed, tmp_path)
    assert (out / "config.sha256").read_text() != before
    assert (out / "uid").read_text() == uid


@pytest.mark.parametrize(
    "actions", [["delete"], ["create", "delete"], ["delete", "create"], [], ["unknown"]]
)
def test_changes_fail_closed(actions):
    with pytest.raises(ValueError):
        nemoclaw.check_plan(
            {"outcome": "planned", "changes": [{"resource": "sandbox", "actions": actions}]}
        )


def test_build_records_local_immutable_images(tmp_path, managed, monkeypatch):
    out = render(managed, tmp_path)
    commands = []
    monkeypatch.setattr(nemoclaw.subprocess, "run", lambda command, **kw: commands.append(command))
    ref = managed.project + "-nc-agent@sha256:" + "b" * 64
    images = [{"Id": name, "RepoDigests": [ref]} for name in ("agent", "gym", "verifier")]
    monkeypatch.setattr(nemoclaw, "inspect_images", lambda *_: images)
    nemoclaw.build(managed, tmp_path, out)
    assert len(commands) == 3
    assert all("build" in c and "--push" not in c for c in commands)
    assert ref in (out / "deployment.yaml").read_text()
    with pytest.raises(ValueError, match="plan and up"):
        nemoclaw.verify_applied(managed, out)
    (out / "applied.json").write_text(json.dumps(nemoclaw.deployment(managed, out)))
    work = transport.gym_command(tmp_path, managed, out / "pipe", ["python"])
    assert "none" in work and "gym" in work
    assert not any(".env" in a or "api.token" in a or "docker.sock" in a for a in work)
    managed.deployment.socket = "unix:///tmp/different.sock"
    with pytest.raises(ValueError, match="engine"):
        nemoclaw.deployment(managed, out)
    images[0]["RepoDigests"] = []
    with pytest.raises(RuntimeError, match="repository digest"):
        nemoclaw.build(managed, tmp_path, out)


def test_podman_is_native_linux_only(managed, monkeypatch):
    managed.deployment.engine = "podman"
    monkeypatch.setattr(nemoclaw.platform, "system", lambda: "Darwin")
    with pytest.raises(ValueError, match="Linux"):
        nemoclaw.engine(managed)
    monkeypatch.setattr(nemoclaw.platform, "system", lambda: "Linux")
    assert nemoclaw.engine(managed) == ["podman", "--url", "unix:///tmp/toolkit.sock"]


def test_private_channel_preserves_original_envelope(tmp_path, monkeypatch):
    monkeypatch.setenv("STACK_GYM_CHANNEL", str(tmp_path))
    req = urllib.request.Request(
        "http://access/v1/responses",
        data=b'{"model":"routed"}',
        headers={"X-Hermes-Session-Key": "key", "Authorization": "Bearer never-copy"},
    )
    observed = []

    def host():
        pending = tmp_path / "request.json"
        until = time.monotonic() + 3
        while not pending.exists() and time.monotonic() < until:
            time.sleep(0.01)
        item = json.loads(pending.read_text())
        observed.append(item)
        transport.atomic_text(
            tmp_path / item["id"],
            json.dumps({"status": 200, "session": "session", "payload": "e30="}),
        )

    thread = threading.Thread(target=host)
    thread.start()
    with transport.exchange(req, 1) as result:
        assert result.read() == b"{}"
        assert result.headers["X-Hermes-Session-Id"] == "session"
    thread.join()
    assert observed[0]["session"] == "key"
    assert "never-copy" not in str(observed)


def test_down_never_calls_destroy(tmp_path, managed, monkeypatch):
    out = render(managed, tmp_path)
    (out / "applied.json").write_text(json.dumps({"socket": managed.deployment.socket}))
    monkeypatch.setattr(nemoclaw, "validate_bundle", lambda: None)
    config = tmp_path / "config.yaml"
    managed.document["spec"]["gateway"]["target"]["docker"]["engine"] = managed.deployment.socket
    config.write_text(yaml.safe_dump(managed.document))
    (tmp_path / "toolkit.yaml").write_bytes(
        (Path(__file__).resolve().parents[1] / "toolkit.yaml.example").read_bytes()
    )
    monkeypatch.setattr(sys, "argv", ["agent-stack", "--config", str(config), "down"])
    monkeypatch.setattr(nemoclaw, "viewer_id", lambda cfg: "")
    calls = []
    monkeypatch.setattr(nemoclaw.subprocess, "run", lambda cmd, **kw: calls.append(cmd))
    cli.main()
    cli.main()
    assert calls == [
        [sys.executable, "-m", "agent_stack.access", "ready"],
        [*nemoclaw.osh(out), "sandbox", "stop", managed.hermes.sandbox_name],
    ]
    assert (out / "applied.json").exists()
    assert not any("destroy" in cmd or "delete" in cmd for cmd in calls)


def test_backup_requires_matching_regular_files(tmp_path, monkeypatch):
    checksum = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    monkeypatch.setattr(
        nemoclaw.subprocess, "check_output", lambda *a, **kw: json.dumps({"task": checksum})
    )
    with pytest.raises(ValueError, match="missing"):
        nemoclaw.verify_backup(tmp_path, tmp_path, "agent")
    (tmp_path / "task").touch()
    nemoclaw.verify_backup(tmp_path, tmp_path, "agent")
    (tmp_path / "task").write_text("changed")
    with pytest.raises(ValueError, match="differs"):
        nemoclaw.verify_backup(tmp_path, tmp_path, "agent")
