"""All writes stay in temporary checkouts. Engines and the provider are simulated."""

import fcntl
import hashlib
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest
import yaml

from agent_stack import cli, nemoclaw
from agent_stack.config import render

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("cleanup", ROOT / "scripts/cleanup.py")
cleanup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cleanup)
UID = "b10d52da-c339-41f7-8252-0bd4cdccfff2"
CID = "b" * 64
FISH = shutil.which("fish")
UNINSTALL = ["--uninstall-nemoclaw", "--apply", "--confirm", cleanup.TAG, "--confirm-unshared"]


def executable(path, code):
    path.write_text("#!/bin/sh\nset -eu\n" + code + "\n")
    path.chmod(0o755)


@pytest.fixture
def invoke(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ".config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / ".local/share"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / ".cache"))
    monkeypatch.delenv("fish_user_paths", raising=False)
    monkeypatch.setattr(cleanup, "ROOT", tmp_path)
    monkeypatch.setattr(os, "geteuid", lambda: 1001)

    def run(*args, code=0):
        monkeypatch.setattr(sys, "argv", ["cleanup", "--json", *args])
        assert cleanup.main() == code
        result = capsys.readouterr()
        assert "private-marker" not in result.out + result.err
        data = json.loads(result.out)
        assert data["exit_code"] == code
        return data

    return run


@pytest.fixture
def installer(tmp_path, monkeypatch, invoke):
    # Build a tiny local archive. Exercise the real installer and checksum tools.
    assert cleanup.TAG == "v" + nemoclaw.BUNDLE
    name = (
        "darwin_arm64"
        if platform.system() == "Darwin"
        else ("linux_amd64" if platform.machine() == "x86_64" else "linux_arm64")
    )
    folder = tmp_path / "dist" / name / "bin"
    folder.mkdir(parents=True)
    executable(folder / "nemoclaw", f"echo 'nemoclaw {nemoclaw.BUNDLE}'")
    (folder / "another").symlink_to("nemoclaw")
    archive = tmp_path / f"nemoclaw-{cleanup.TAG}-{name}.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(tmp_path / "dist", arcname="dist")
    checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
    (tmp_path / "SHA256SUMS").write_text(f"{checksum}  {archive.name}\n")
    executable(
        tmp_path / "curl",
        """
test "$1" = -q && test "$4" = '=https' || exit 1
test "$5" = "https://github.com/NVIDIA/NemoClaw/releases/download/$TAG/$7"
cp "$HOME/$7" .
""",
    )
    executable(
        tmp_path / "uv",
        """
test "$1 $2 $3 $4" = "run --no-project --no-build --script"
test -f "$5" && test -f "$6" || exit 1
test -z "${GH_TOKEN-}${GITHUB_TOKEN-}"
echo "$6"
""",
    )
    executable(
        tmp_path / "gh",
        """
test -z "${GH_TOKEN-}${GITHUB_TOKEN-}"
test "$GH_CONFIG_DIR" = "$PWD/gh"
test "$1 $2" = "attestation verify"
test "$4 $5 $6" = "--repo NVIDIA/NemoClaw --bundle"
test "$(cat "$7")" = "$3"
echo "$3" >> "$HOME/verified"
test "$3" != "${REJECT-}"
""",
    )
    monkeypatch.setenv("TAG", cleanup.TAG)
    monkeypatch.setenv("GH_TOKEN", "private-marker")
    monkeypatch.setenv("GITHUB_TOKEN", "private-marker")
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    return ["bash", ROOT / "scripts/install_nemoclaw.sh"], archive


@pytest.fixture
def installed(tmp_path, installer):
    cmd, archive = installer
    subprocess.run(cmd, check=True)
    assert (tmp_path / "verified").read_text().splitlines() == ["SHA256SUMS", archive.name]
    return tmp_path / ".local/opt/nemoclaw" / cleanup.TAG


@pytest.mark.parametrize("failure", ["checksum", "list", "archive"])
def test_installer_fails_closed(tmp_path, installer, monkeypatch, failure):
    cmd, archive = installer
    if failure == "checksum":
        archive.write_bytes(b"invalid")
    else:
        monkeypatch.setenv("REJECT", "SHA256SUMS" if failure == "list" else archive.name)
    result = subprocess.run(cmd, capture_output=True, text=True)
    assert result.returncode != 0
    assert "private-marker" not in result.stdout + result.stderr
    assert not (tmp_path / ".local/opt/nemoclaw" / cleanup.TAG).exists()
    checked = (tmp_path / "verified").read_text().splitlines()
    assert checked == (["SHA256SUMS", archive.name] if failure == "archive" else ["SHA256SUMS"])


def test_uninstall_only_marked_bundle(installed, invoke):
    other = installed.parent / "v0.0.0"
    other.mkdir()
    (installed.parent / "v1.2.3").symlink_to(other)
    (installed.parent / "personal").mkdir()
    versions = invoke("--list-nemoclaw")
    assert versions["bundle_versions"] == {cleanup.TAG: str(installed), other.name: str(other)}
    assert versions["pinned_version"] == cleanup.TAG
    invoke("--list-nemoclaw", "--apply", code=1)
    plan = invoke("--uninstall-nemoclaw")
    assert not plan["changed"] and plan["verified_files"] == 2
    invoke(*UNINSTALL[:-1], code=1)
    invoke("--uninstall-nemoclaw", "--apply", "--confirm-unshared", "--confirm", "bad", code=1)
    assert installed.is_dir()
    result = invoke(*UNINSTALL)
    assert result["changed"] and result["bundle_versions"] == {other.name: str(other)}
    assert not installed.exists() and other.is_dir()
    assert not invoke(*UNINSTALL)["changed"]


@pytest.mark.skipif(not FISH, reason="requires fish for isolated universal variable checks")
def test_fish_uninstall(installed, invoke, tmp_path):
    (tmp_path / "fish").symlink_to(FISH)
    target = next(installed.glob("dist/*/bin"))
    other = installed.parent / "v9.8.7" / "dist" / target.parent.name / "bin"
    other.mkdir(parents=True)
    extra = tmp_path / "other path"
    extra.mkdir()

    def fish(script, *args):
        return subprocess.check_output([FISH, "-c", script, *args], text=True).splitlines()

    paths = [str(other), str(target), str(extra)]
    fish("fish_add_path $argv", *paths)
    read = 'printf "%s\\n" $fish_user_paths'
    assert fish(read) == paths
    assert invoke("--uninstall-nemoclaw")["fish_path"] == str(target)
    invoke(*UNINSTALL[:-1], code=1)
    assert fish(read) == paths
    result = invoke(*UNINSTALL)
    assert result["fish_user_paths"] == "removed"
    assert fish(read) == [str(other), str(extra)]
    assert other.is_dir()


def test_fish_failure_reports_manual_cleanup(installed, invoke, tmp_path):
    fish_config = tmp_path / ".config/fish"
    fish_config.mkdir(parents=True)
    (fish_config / "fish_variables").touch()
    executable(tmp_path / "fish", "echo private-marker >&2; exit 1")
    result = invoke(*UNINSTALL)
    assert result["changed"] and result["fish_user_paths"] == "manual"
    assert not installed.exists()


def test_uninstall_checks_retained_state(installed, project, invoke, monkeypatch):
    state = project / "state"
    state.mkdir()
    binary = next(installed.glob("dist/*/bin/nemoclaw"))
    calls = []
    plan = {"outcome": "planned", "changes": [{"actions": ["delete"]}]}

    def fake(cmd, failure):
        calls.append(cmd)
        assert cmd[0] == binary
        if cmd[1:] == ["--version"]:
            return f"nemoclaw {nemoclaw.BUNDLE}"
        assert cmd[1:5] == ["plan", "--destroy", "--state-dir", state]
        return json.dumps(plan)

    monkeypatch.setattr(cleanup, "command", fake)
    invoke("--uninstall-nemoclaw")
    assert calls == []
    invoke(*UNINSTALL, code=1)
    assert binary.exists()
    plan["changes"] = []
    assert invoke(*UNINSTALL)["changed"]
    assert state.is_dir() and not installed.exists()


@pytest.mark.parametrize(
    "issue", ["unmarked", "modified", "extra", "linked", "active", "busy", "partial"]
)
def test_uninstall_refuses_unsafe_removal(installed, invoke, tmp_path, issue):
    marker = installed / cleanup.MANIFEST
    saved = tmp_path / "personal"
    saved.write_text("private-marker")
    other = tmp_path / ".runtime/nemoclaw/elsewhere"
    other.mkdir(parents=True)
    with (other / "operation.lock").open("w") as lock:
        if issue == "unmarked":
            marker.unlink()
        elif issue == "modified":
            next(installed.glob("dist/*/bin/nemoclaw")).write_text("changed")
        elif issue == "extra":
            (installed / "dist/other").mkdir()
        elif issue == "linked":
            (installed / "dist/link").symlink_to(saved)
        elif issue == "active":
            (other / "applied.json").write_text("{}")
        elif issue == "busy":
            fcntl.flock(lock, fcntl.LOCK_EX)
        else:
            (other / "state").mkdir()
            (other / "uid").write_text(UID)
        assert not invoke(*UNINSTALL, code=1)["changed"]
    assert next(installed.glob("dist/*/bin/nemoclaw")).exists()
    assert saved.read_text() == "private-marker"


def test_shell_inventory_without_setup(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    pin = tmp_path / "src/agent_stack/nemoclaw.version"
    pin.parent.mkdir(parents=True)
    pin.write_text("5.6.7\n")
    for suffix in (".sh", ".py"):
        shutil.copy(ROOT / "scripts" / ("cleanup" + suffix), scripts)
    result = subprocess.run(
        ["bash", scripts / "cleanup.sh", "--json"], capture_output=True, text=True, check=True
    )
    assert json.loads(result.stdout)["action"] == "inventory"
    assert json.loads(result.stdout)["pinned_version"] == "v5.6.7"
    assert {p.name for p in tmp_path.iterdir()} == {"scripts", "src"}


@pytest.fixture
def project(tmp_path, config, invoke):
    native = config.document
    native["spec"]["gateway"]["target"]["docker"]["engine"] = "unix:///test.sock"
    (tmp_path / "nemoclaw.yaml").write_text(yaml.safe_dump(native))
    shutil.copy(ROOT / "toolkit.yaml.example", tmp_path / "toolkit.yaml")
    (tmp_path / ".env").write_text("private-marker")
    out = tmp_path / ".runtime/nemoclaw" / config.project
    out.mkdir(parents=True)
    (out / "operation.lock").touch()
    (out / "uid").write_text(UID)
    info = dict(
        engine="docker",
        socket="unix:///test.sock",
        fingerprint="f" * 64,
        images={role: "sha256:" + "a" * 64 for role in ("agent", "gym", "verifier")},
    )
    (out / "build.json").write_text(json.dumps(info))
    return out


def test_inventory_lists_only_labeled_resources(project, invoke, monkeypatch):
    def fake(cmd, failure):
        if cmd[3] == "ps":
            return ""
        assert cmd[4] == "ls"
        assert cmd[cmd.index("--filter") + 1] == f"label=nemoclaw.nvidia.com/uid={UID}"
        return "gateway-data\ngateway-keys" if cmd[3] == "volume" else ""

    monkeypatch.setattr(cleanup, "command", fake)
    result = invoke()
    assert not result["changed"]
    assert result["labeled_resources"] == {
        "container": [],
        "network": [],
        "volume": ["gateway-data", "gateway-keys"],
    }
    invoke("--apply", code=1)


@pytest.mark.parametrize("engine", ["docker", "podman"])
def test_images(project, invoke, monkeypatch, tmp_path, engine):
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    build = json.loads((project / "build.json").read_text())
    build["engine"] = engine
    (project / "build.json").write_text(json.dumps(build))
    native = (tmp_path / "nemoclaw.yaml").read_text()
    (tmp_path / "custom.yaml").write_text(native.replace("docker:", engine + ":"))
    (tmp_path / "toolkit.yaml").rename(tmp_path / "settings.yaml")
    prefix = "localhost/" if engine == "podman" else ""
    tag = prefix + project.name + "-nc-agent:" + "f" * 12
    other = "nginx:1.28.0-alpine"
    images = {tag: "wrong", other: "independent"}
    in_use = True

    def fake(cmd, failure):
        assert cmd[:3] == [engine, "--host" if engine == "docker" else "--url", "unix:///test.sock"]
        if cmd[3:5] == ["image", "ls"]:
            return "\n".join(images)
        if cmd[3:5] == ["image", "inspect"]:
            return json.dumps([{"Id": images[cmd[-1]]}])
        if cmd[3] == "ps":
            return CID if in_use else ""
        assert cmd[3:] == ["image", "rm", "--no-prune", tag]
        del images[tag]

    monkeypatch.setattr(cleanup, "command", fake)
    opts = ["--remove-images", "--config", "custom.yaml", "--toolkit", "settings.yaml"]
    apply = [*opts, "--apply", "--confirm", UID]
    invoke(*apply, code=1)
    images[tag] = build["images"]["agent"]
    invoke(*apply, code=1)
    in_use = False
    invoke(*opts, "--apply", "--confirm", "bad", code=1)
    (project / "applied.json").write_text("{}")
    invoke(*apply, code=1)
    (project / "applied.json").unlink()
    assert invoke(*opts)["images"] == {tag: images[tag]}
    assert invoke(*apply)["changed"]
    assert not invoke(*apply)["changed"]
    assert images == {other: "independent"}
    assert (tmp_path / ".env").read_text() == "private-marker"


@pytest.mark.parametrize("skip", [False, True])
def test_lifecycle(project, tmp_path, invoke, monkeypatch, skip):
    flags = ["--skip-backup"] if skip else []
    doc = yaml.safe_load((tmp_path / "nemoclaw.yaml").read_text())
    doc["metadata"]["uid"] = UID
    (project / "deployment.yaml").write_text(yaml.safe_dump(doc))
    (project / "state").mkdir()
    applied = json.loads((project / "build.json").read_text())
    applied["sandbox"] = "toolkit-hermes"
    (project / "applied.json").write_text(json.dumps(applied))
    viewer = {
        "Name": "/" + project.name + "-viewer",
        "Config": {"Labels": {"toolkit.viewer": project.name}},
        "Mounts": [
            {"Source": str(tmp_path / "web"), "Destination": "/usr/share/nginx/html"},
            {"Source": str(tmp_path / "artifacts"), "Destination": "/usr/share/nginx/html/reports"},
        ],
    }
    actions = []

    def fake(cmd, failure):
        if cmd[3] == "ps":
            return CID
        if cmd[3:5] == ["container", "inspect"]:
            return json.dumps([viewer])
        if cmd[-1] == "down":
            actions.append("down")
        elif "destroy" in cmd:
            assert cmd[cmd.index("destroy") :] == ["destroy", "--confirm", UID, *flags]
            actions.append("destroy")
            return "" if skip else "Verified private sandbox export: backup"
        else:
            assert cmd[-2:] == ["stop", CID]
            actions.append("stop")

    monkeypatch.setattr(cleanup, "command", fake)
    invoke("--stop")
    preview = invoke("--destroy", *flags)
    assert preview["skip_backup"] is skip
    assert any("without a new backup" in note for note in preview["notes"]) is skip
    invoke("--destroy", "--apply", "--confirm", "wrong", *flags, code=1)
    destroy = ["--destroy", "--apply", "--confirm", UID, *flags]
    (project / "stopped").touch()
    invoke(*destroy, code=1)
    (project / "stopped").unlink()
    viewer["Mounts"][0]["Source"] = "/different"
    invoke(*destroy, code=1)
    viewer["Mounts"][0]["Source"] = str(tmp_path / "web")
    assert actions == []
    invoke("--stop", "--apply")
    assert actions == ["down"]
    result = invoke(*destroy)
    assert result["skip_backup"] is skip
    assert result.get("backup") == (None if skip else "backup")
    assert actions == ["down", "destroy", "stop"]


@pytest.mark.parametrize("action", [[], ["--stop"], ["--remove-images"], ["--uninstall-nemoclaw"]])
def test_skip_backup_requires_destroy(monkeypatch, action):
    monkeypatch.setattr(sys, "argv", ["cleanup", *action, "--skip-backup"])
    with pytest.raises(SystemExit) as error:
        cleanup.main()
    assert error.value.code == 2


@pytest.mark.parametrize(
    "skip, failure",
    [
        (False, "ready"),
        (False, "backup"),
        (False, None),
        (True, "ready"),
        (True, "applied"),
        (True, "plan"),
        (True, None),
    ],
)
def test_destroy_backup_and_guards(config, tmp_path, monkeypatch, capsys, skip, failure):
    out = render(config, tmp_path)
    applied = out / "applied.json"
    applied.write_text("{}")
    calls = []

    def guard(step):
        calls.append(step)
        if step == failure:
            raise RuntimeError(step)
        return {"outcome": "succeeded"}

    monkeypatch.setattr(cli, "load", lambda *a: config)
    argv = [
        "agent-stack",
        "--config",
        str(tmp_path / "nemoclaw.yaml"),
        "destroy",
        "--confirm",
        (out / "uid").read_text(),
    ]
    monkeypatch.setattr(sys, "argv", argv + (["--skip-backup"] if skip else []))
    monkeypatch.setattr(nemoclaw, "validate_bundle", lambda: None)
    monkeypatch.setattr(nemoclaw, "check_bundle_schema", lambda *a, **kw: None)
    monkeypatch.setattr(nemoclaw, "verify_applied", lambda *a: guard("applied"))
    monkeypatch.setattr(nemoclaw, "lifecycle", lambda action, *a, **kw: guard(action))
    monkeypatch.setattr(nemoclaw, "run_access", lambda out, action: guard(action))
    monkeypatch.setattr(nemoclaw.subprocess, "run", lambda *a, **kw: guard("download"))
    monkeypatch.setattr(nemoclaw, "verify_backup", lambda *a: guard("backup"))
    if failure:
        with pytest.raises(SystemExit) as error:
            cli.main()
        assert error.value.code == 1
        assert failure in capsys.readouterr().err
        assert applied.exists() and "destroy" not in calls
    else:
        cli.main()
        steps = [] if skip else ["download", "backup"]
        assert calls == ["applied", "plan", "ready", *steps, "destroy"]
        assert not applied.exists()
        output = capsys.readouterr()
        assert ("Verified private sandbox export" in output.out) is not skip
        assert ("without a new /sandbox backup" in output.err) is skip
    if skip:
        assert not (tmp_path / "artifacts/backups").exists()
