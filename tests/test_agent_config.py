"""The native YAML remains authoritative across configuration, build and lifecycle commands."""

import json
import sys
import tomllib
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from agent_stack import cli, nemoclaw
from agent_stack.config import load, read_yaml, render, resolve

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def sources():
    return read_yaml(ROOT / "nemoclaw.yaml.example"), read_yaml(ROOT / "toolkit.yaml.example")


def test_cli_defaults_and_read_only_sources(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    inputs = {}
    for name in ("nemoclaw.yaml", "toolkit.yaml"):
        inputs[name] = (ROOT / (name + ".example")).read_bytes()
        Path(name).write_bytes(inputs[name])
    monkeypatch.setattr(sys, "argv", ["agent-stack", "configure"])
    cli.main()
    assert all(Path(name).read_bytes() == source for name, source in inputs.items())
    assert (tmp_path / ".runtime/nemoclaw/agent-toolkit-101/deployment.preview.yaml").exists()


def test_resolve_changes_only_machine_fields(sources, tmp_path):
    native, tools = sources
    spec = native["spec"]
    spec["gateway"]["target"]["docker"]["imagePullPolicy"] = "Never"
    sandbox = spec["sandboxes"]["toolkit-hermes"]
    policy = spec["policies"]["restricted"]
    policy["filesystem_policy"]["read_write"].append("/var/cache/toolkit")
    policy["process"]["run_as_user"] = "10002"
    policy["network_policies"] = example_grant()
    sandbox["network"] = {"policy": {"explicit": spec.pop("policies")["restricted"]}}
    saved = deepcopy(native)
    cfg = resolve(native, tools)
    out = render(cfg, tmp_path)
    image = "custom@sha256:" + "b" * 64
    actual = nemoclaw.document(cfg, out, "unix:///tmp/socket", image)
    assert native == saved
    saved["metadata"]["uid"] = (out / "uid").read_text()
    saved["spec"]["gateway"]["target"]["docker"]["engine"] = "unix:///tmp/socket"
    saved["spec"]["sandboxes"]["toolkit-hermes"]["image"]["ref"] = image
    assert actual == saved


def example_grant():
    snippet = (ROOT / "docs/policies.md").read_text().split("```yaml")[1].split("```")[0]
    return yaml.safe_load(snippet)["network_policies"]


def test_single_source_for_provider(sources, tmp_path, monkeypatch):
    native, tools = sources
    provider = native["spec"]["inferenceProviders"]["hosted"]
    provider.update(
        endpoint="https://fixture.invalid/v1",
        api="openai-responses",
        credential={"env": "TEST_KEY"},
    )
    monkeypatch.setenv("TEST_KEY", "do-not-write")
    out = render(resolve(native, tools), tmp_path)
    client = tomllib.loads((out / "settings/switchyard.toml").read_text())["llm_clients"]["nvidia"]
    assert client == {
        "base_url": provider["endpoint"],
        "format": "openai_responses",
        "api_key_env": "OPENAI_API_KEY",
    }
    assert not any("do-not-write" in path.read_text() for path in out.rglob("*") if path.is_file())
    assert "llm_clients" not in tools["switchyard"]


@pytest.mark.parametrize(
    "bad",
    [
        "reference",
        "conflict",
        "path",
        "route",
        "client",
        "auth",
        "sandbox",
        "plugin",
        "uid",
        "alias",
    ],
)
def test_malformed_inputs(sources, bad):
    native, tools = sources
    spec = native["spec"]
    sandbox = spec["sandboxes"]["toolkit-hermes"]
    if bad == "reference":
        sandbox["network"]["policyRef"] = "unknown"
    elif bad == "conflict":
        sandbox["network"]["tier"] = "isolated"
    elif bad == "path":
        spec["policies"]["restricted"]["filesystem_policy"]["read_only"] = ["relative"]
    elif bad == "route":
        tools["evaluation"]["conditions"]["routed"] = "typo"
    elif bad == "client":
        tools["switchyard"]["llm_clients"] = {}
    elif bad == "auth":
        spec["inferenceProviders"]["hosted"]["credential"] = {"value": "plaintext"}
    elif bad == "sandbox":
        spec["sandboxes"]["x" * 20] = spec["sandboxes"].pop("toolkit-hermes")
    elif bad == "plugin":
        sandbox["harness"]["relay"]["plugins"]["dynamic"][0]["config"]["switchyard_config"] = {}
    elif bad == "uid":
        native["metadata"]["uid"] = "invalid"
    elif bad == "alias":
        tools["switchyard"]["client"] = "other"
    with pytest.raises(ValueError):
        resolve(native, tools)


def test_identity_and_digest_conflicts(sources, tmp_path):
    native, tools = sources
    out = render(resolve(native, tools), tmp_path)
    native["metadata"]["uid"] = "16b18f30-c2f2-43ae-959e-5bdf29d70eca"
    with pytest.raises(ValueError, match="UID conflicts"):
        render(resolve(native, tools), tmp_path)
    native["metadata"]["uid"] = (out / "uid").read_text()
    native["spec"]["sandboxes"]["toolkit-hermes"]["image"]["ref"] = "agent@sha256:" + "1" * 64
    with pytest.raises(ValueError, match="digest"):
        nemoclaw.document(
            resolve(native, tools), out, "unix:///tmp/socket", "agent@sha256:" + "2" * 64
        )


def test_policy_edit_reuses_images_and_requires_apply(sources, tmp_path, monkeypatch):
    native, tools = sources
    spec = native["spec"]
    spec["gateway"]["target"]["docker"]["engine"] = "unix:///tmp/test.sock"
    cfg = resolve(native, tools)
    out = render(cfg, tmp_path)
    prior = {
        "agent": "agent@sha256:" + "1" * 64,
        "fingerprint": (out / "build.sha256").read_text().strip(),
        "socket": cfg.deployment.socket,
        "engine": "docker",
        "images": {},
    }
    (out / "build.json").write_text(json.dumps(prior))
    applied = nemoclaw.deployment(cfg, out)
    (out / "applied.json").write_text(json.dumps(applied))
    spec["policies"]["restricted"]["network_policies"] = example_grant()
    cfg = resolve(native, tools)
    calls = []

    def lifecycle(action, *args):
        calls.append(action)
        return {"outcome": "succeeded", "agents": {"toolkit-hermes": {"runtimeId": "new"}}}

    monkeypatch.setenv("NVIDIA_API_KEY", "dummy")
    monkeypatch.setattr(nemoclaw, "lifecycle", lifecycle)
    monkeypatch.setattr(nemoclaw, "run_access", lambda out, action: calls.append(action))
    monkeypatch.setattr(nemoclaw, "validate_bundle", lambda: None)
    monkeypatch.setattr(nemoclaw, "check_bundle_schema", lambda *a, **kw: None)
    nemoclaw.dispatch(SimpleNamespace(command="plan"), cfg, tmp_path)
    assert calls == ["plan"]
    with pytest.raises(ValueError, match="plan and up"):
        nemoclaw.verify_applied(cfg, out)
    assert json.loads((out / "applied.json").read_text()) == applied
    nemoclaw.dispatch(SimpleNamespace(command="up", web=False), cfg, tmp_path)
    assert calls == ["plan", "plan", "ready", "apply", "ready"]
    assert nemoclaw.verify_applied(cfg, out)["fingerprint"] == prior["fingerprint"]
    assert read_yaml(out / "deployment.yaml")["spec"]["policies"] == spec["policies"]
    tools["switchyard"]["routes"]["routed"]["confidence_threshold"] = 0.7
    cfg = resolve(native, tools)
    render(cfg, tmp_path)
    with pytest.raises(ValueError, match="Rebuild"):
        nemoclaw.deployment(cfg, out)


def test_configure_separate_project(sources, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    native, toolkit = sources
    native["metadata"]["name"] = "toolkit-next"
    native["spec"]["gateway"]["target"]["docker"]["port"] = 17672
    sandbox = native["spec"]["sandboxes"]["toolkit-hermes"]
    sandbox["harness"]["settings"]["interfaces"]["api"]["port"] = 8643
    toolkit["switchyard"]["routes"]["routed"]["confidence_threshold"] = 0.7
    Path("nemoclaw.local.yaml").write_text(yaml.safe_dump(native))
    Path("toolkit.local.yaml").write_text(yaml.safe_dump(toolkit))
    argv = [
        "agent-stack",
        "--config",
        "nemoclaw.local.yaml",
        "--toolkit",
        "toolkit.local.yaml",
        "configure",
    ]
    monkeypatch.setattr(sys, "argv", argv)
    cli.main()
    out = tmp_path / ".runtime/nemoclaw/toolkit-next"
    preview = read_yaml(out / "deployment.preview.yaml")
    assert preview["metadata"]["name"] == "toolkit-next"
    assert preview["spec"]["gateway"]["target"]["docker"]["port"] == 17672
    settings = preview["spec"]["sandboxes"]["toolkit-hermes"]["harness"]["settings"]
    assert settings["interfaces"]["api"]["port"] == 8643
    router = tomllib.loads((out / "settings/switchyard.toml").read_text())
    assert router["routes"]["routed"]["confidence_threshold"] == 0.7
    assert not (out.parent / "agent-toolkit-101").exists()


def test_missing_or_invalid_agent_config(tmp_path):
    path = tmp_path / "nemoclaw.yaml"
    with pytest.raises(ValueError, match="docs/first-run.md"):
        load(path)
    path.write_text("kind: InvalidConfig\n")
    with pytest.raises(ValueError, match="nemoclaw.yaml.example"):
        load(path, ROOT / "toolkit.yaml.example")
    assert not (tmp_path / ".runtime").exists()


def test_stopped_workload_resumes_before_plan_only_for_applied_inputs(
    config, tmp_path, monkeypatch
):
    cfg = config
    cfg.deployment.socket = "unix:///tmp/test.sock"
    out = render(cfg, tmp_path)
    build = {
        "agent": "agent@sha256:" + "1" * 64,
        "fingerprint": (out / "build.sha256").read_text().strip(),
        "socket": cfg.deployment.socket,
        "engine": "docker",
        "images": {},
    }
    (out / "build.json").write_text(json.dumps(build))
    applied = nemoclaw.deployment(cfg, out)
    (out / "applied.json").write_text(json.dumps(applied))
    (out / "stopped").write_text(cfg.hermes.sandbox_name)
    monkeypatch.setenv("NVIDIA_API_KEY", "test-only")
    monkeypatch.setattr(nemoclaw, "validate_bundle", lambda: None)
    monkeypatch.setattr(nemoclaw, "check_bundle_schema", lambda *a, **kw: None)
    calls = []
    monkeypatch.setattr(nemoclaw.subprocess, "run", lambda cmd, **kw: calls.append(cmd[-2]))
    monkeypatch.setattr(nemoclaw, "run_access", lambda out, action: calls.append(action))

    def lifecycle(action, *args):
        calls.append(action)
        return {"outcome": "succeeded", "agents": {"toolkit-hermes": {"runtimeId": "resumed"}}}

    monkeypatch.setattr(nemoclaw, "lifecycle", lifecycle)
    args = SimpleNamespace(command="up", web=False)
    policy = cfg.document["spec"]["policies"]["restricted"]
    policy["network_policies"] = example_grant()
    with pytest.raises(ValueError, match="original applied settings"):
        nemoclaw.dispatch(args, cfg, tmp_path)
    assert calls == [] and (out / "stopped").exists()
    policy["network_policies"] = {}
    nemoclaw.dispatch(args, cfg, tmp_path)
    assert calls == ["start", "plan", "apply", "ready"]
    assert not (out / "stopped").exists()
