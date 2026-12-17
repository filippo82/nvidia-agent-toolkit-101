"""Exercise the onboarding helpers with fake tools and isolated checkouts."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from agent_stack import nemoclaw
from agent_stack.config import load, runtime_dir

ROOT = Path(__file__).resolve().parents[1]


def stub(directory, name, body):
    path = directory / name
    path.write_text("#!/bin/sh\nset -eu\n" + body + "\n")
    path.chmod(0o755)


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    for pattern in (
        "*.example",
        "scripts/*.sh",
        "scripts/init_config.py",
        "src/agent_stack/nemoclaw.version",
    ):
        for source in ROOT.glob(pattern):
            dest = tmp_path / source.relative_to(ROOT)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(source, dest)
    tools = tmp_path / "bin"
    tools.mkdir()
    monkeypatch.setenv("PATH", f"{tools}:/usr/bin:/bin")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.setenv("NVIDIA_API_KEY", "private-marker")
    stub(tools, "uname", 'if [ "$1" = -s ]; then echo Linux; else echo x86_64; fi')
    stub(tools, "getconf", 'echo "glibc 2.39"')
    stub(tools, "gh", 'test "$*" = "attestation verify --help"; echo "  --bundle string"')
    for name in ("git", "uv", "sha256sum", "pasta", "curl"):
        stub(tools, name, "exit 0")
    stub(tools, "ss", 'echo "LISTEN 0 10 127.0.0.1:8090 0.0.0.0:*"')
    stub(
        tools,
        "ip",
        """
case "$1" in
    -j)
        if [ "$3" = route ]; then echo '[{"dev":"eth0"}]'
        else printf '[{"addr_info":[{"local":"%s"}]}]' "${ADDR:-10.0.0.2}"; fi ;;
    -4) echo 'default via 10.0.0.1 dev eth0' ;;
    -o) echo "2: eth0 inet ${ADDR:-10.0.0.2}/24" ;;
esac""",
    )
    stub(
        tools,
        "docker",
        """
case "$*" in
    'buildx version') exit "${NO_BUILDX:-0}" ;;
    'context inspect colima-toolkit --format {{.Endpoints.docker.Host}}')
        echo unix:///engine.sock ;;
    '--host unix:///engine.sock info --format {{json .}}')
  echo '{"ServerVersion":"29.0","Architecture":"amd64","DriverStatus":"containerd.snapshotter"}' ;;
    '--host unix:///engine.sock info --format '*)
        echo "${DOCKER_VERSION:-29}.0|4|8308289536|io.containerd.snapshotter.v1" ;;
    *) echo "$NVIDIA_API_KEY" >&2; exit 1 ;;
esac""",
    )
    stub(
        tools,
        "podman",
        """
case "$*" in
    '--url unix:///run/user/'*'/podman/podman.sock info --format '*)
        echo "${PODMAN_VERSION:-5}.7|4|8308289536|${ROOTLESS:-true}|${NETWORK_CMD:-pasta}" ;;
    *) exit 1 ;;
esac""",
    )
    return tmp_path


def run(root, name, *args):
    exe = sys.executable if name.endswith(".py") else "bash"
    result = subprocess.run(
        [exe, root / "scripts" / name, *args], cwd=root.parent, text=True, capture_output=True
    )
    assert "private-marker" not in result.stdout + result.stderr
    return result


def preflight(root, *args, expected=0):
    result = run(root, "preflight_checks.sh", "--json", *args)
    data = json.loads(result.stdout)
    assert data["exit_code"] == result.returncode == expected, data
    return {row["check"]: row["status"] for row in data["checks"]}


def test_preflight_runs_before_setup(checkout):
    checks = preflight(checkout, "--context", "colima-toolkit", expected=int(os.getuid() == 0))
    assert checks["port-8090"] == "WARN"
    assert checks["docker"] == checks["storage"] == checks["resources"] == "PASS"
    assert checks["gh"] == "PASS" and "github" not in checks
    stub(checkout / "bin", "gh", 'echo "attestation verify --bundle-from-oci"')
    assert preflight(checkout, "--context", "colima-toolkit", expected=1)["gh"] == "FAIL"
    assert not (checkout / ".env").exists()
    assert not (checkout / ".runtime").exists()
    assert run(checkout, "preflight_checks.sh", "--engine", "bad").returncode == 2
    assert run(checkout, "preflight_checks.sh", "--context").returncode == 2


def test_preflight_fresh_host_and_podman_only(checkout, monkeypatch):
    # Hide real developer tools and engines, even on a machine with both installed.
    tools = checkout / "bin"
    for command in ("bash", "dirname", "awk", "grep", "tar", "df"):
        (tools / command).symlink_to(shutil.which(command))
    for command in ("docker", "podman", "uv"):
        (tools / command).rename(checkout / command)
    monkeypatch.setenv("PATH", str(tools))
    checks = preflight(checkout, expected=1)
    assert checks["uv"] == checks["engines"] == "FAIL"
    assert checks["git"] == checks["bash"] == "PASS"
    result = run(checkout, "preflight_checks.sh")
    assert "Fix the failures" in result.stdout
    assert "Preflight passed" not in result.stdout

    for command in ("uv", "podman"):
        (checkout / command).rename(tools / command)
    checks = preflight(checkout, expected=int(os.getuid() == 0))
    assert checks["uv"] == checks["podman"] == "PASS"
    assert "buildx" not in checks
    assert preflight(checkout, "--engine", "docker", expected=1)["docker"] == "FAIL"


def test_preflight_reports_broken_tools_and_missing_context(checkout):
    stub(checkout / "bin", "uv", "exit 1")
    stub(checkout / "bin", "git", "exit 1")
    checks = preflight(checkout, "--context", "unknown", expected=1)
    assert checks["uv"] == checks["git"] == checks["context"] == "FAIL"


def test_docker_blockers(checkout, monkeypatch):
    for socket in ("ssh://remote", "unix:///missing.sock"):
        assert (
            preflight(checkout, "--engine-only", "--socket", socket, expected=1)["socket"] == "FAIL"
        )
    monkeypatch.setenv("NO_BUILDX", "1")
    monkeypatch.setenv("DOCKER_VERSION", "27")
    checks = preflight(checkout, "--engine-only", "--context", "colima-toolkit", expected=1)
    assert checks["docker"] == checks["buildx"] == "FAIL"


@pytest.mark.parametrize(
    ("key", "value", "failure"),
    [
        ("PODMAN_VERSION", "4", "podman"),
        ("NETWORK_CMD", "slirp4netns", "podman"),
        ("ROOTLESS", "false", "podman"),
        ("ADDR", "203.0.113.9", "ipv4"),
    ],
)
def test_podman_requirements(checkout, monkeypatch, key, value, failure):
    args = ("--engine-only", "--engine", "podman")
    checks = preflight(checkout, *args)
    assert checks["podman"] == checks["ipv4"] == "PASS"
    assert "buildx" not in checks
    monkeypatch.setenv(key, value)
    assert preflight(checkout, *args, expected=1)[failure] == "FAIL"
    stub(checkout / "bin", "uname", "echo Darwin")
    assert preflight(checkout, *args, expected=1)["podman"] == "FAIL"


def test_init_preserves_sources_and_policy(checkout):
    args = ("init_config.py", "--context", "colima-toolkit")
    result = run(checkout, *args)
    assert result.returncode == 0, result.stderr
    native = checkout / "nemoclaw.yaml"
    doc = yaml.safe_load((checkout / "nemoclaw.yaml.example").read_text())
    doc["spec"]["gateway"]["target"]["docker"]["engine"] = "unix:///engine.sock"
    assert yaml.safe_load(native.read_text()) == doc
    env = checkout / ".env"
    assert env.stat().st_mode & 0o777 == 0o600
    env.write_text("NVIDIA_API_KEY=private-marker\n")
    for file in (native, checkout / "toolkit.yaml"):
        with file.open("a") as stream:
            stream.write("# local edits\n")
    saved = {p: p.read_bytes() for p in (env, native, checkout / "toolkit.yaml")}
    assert run(checkout, *args).returncode == 0
    assert run(checkout, "init_config.py", "--socket", "unix:///other.sock").returncode == 1
    conflict = run(checkout, "init_config.py", "--engine", "podman")
    assert conflict.returncode == 1
    assert "Use the engine in nemoclaw.yaml" in conflict.stderr
    assert all(p.read_bytes() == data for p, data in saved.items())


def test_init_podman(checkout, monkeypatch):
    import runpy

    initialize = runpy.run_path(str(checkout / "scripts/init_config.py"))["initialize"]
    monkeypatch.setattr(nemoclaw.platform, "system", lambda: "Linux")
    initialize(checkout, "podman", None, None)
    config = load(checkout / "nemoclaw.yaml")
    assert config.deployment.engine == "podman"
    assert config.deployment.socket == f"unix:///run/user/{os.getuid()}/podman/podman.sock"


def test_init_rejects_unsafe_destinations(checkout):
    assert run(checkout, "init_config.py", "--socket", "tcp://remote").returncode == 1
    (checkout / ".env").symlink_to(checkout / "missing")
    assert run(checkout, "init_config.py", "--context", "colima-toolkit").returncode == 1
    assert not (checkout / "nemoclaw.yaml").exists()


def test_doctor_rechecks_buildx(checkout, monkeypatch, config):
    config.deployment.socket = "unix:///engine.sock"
    monkeypatch.setattr(nemoclaw, "validate_bundle", lambda: None)
    monkeypatch.setattr(nemoclaw, "check_bundle_schema", lambda *a, **kw: None)
    nemoclaw.doctor(config, checkout)
    monkeypatch.setenv("NO_BUILDX", "1")
    with pytest.raises(ValueError, match="docker-buildx-plugin"):
        nemoclaw.doctor(config, checkout)


def test_doctor_checks_private_ipv4(checkout, monkeypatch):
    nemoclaw.check_podman_network()
    monkeypatch.setenv("ADDR", "203.0.113.9")
    with pytest.raises(ValueError, match="private IPv4"):
        nemoclaw.check_podman_network()


def test_setup_and_policy_queries(checkout, monkeypatch):
    monkeypatch.setenv("TEST_PYTHON", sys.executable)
    stub(
        checkout / "bin",
        "uv",
        """
echo "$*" >> calls
if [ "$*" = "run --locked python -" ]; then exec "$TEST_PYTHON" -; fi
""",
    )
    stub(checkout / "bin", "nemoclaw", 'echo "$*" >> calls')
    assert run(checkout, "setup_project.sh").returncode == 0
    assert run(checkout, "init_config.py", "--context", "colima-toolkit").returncode == 0
    cfg = load(checkout / "nemoclaw.yaml")
    result = run(checkout, "verify_deployment.sh")
    assert result.returncode == 0, result.stderr
    calls = (checkout / "calls").read_text().splitlines()
    assert calls[0] == "sync --locked"
    assert "run --locked agent-stack status" in calls
    for option in ("--base", "--full"):
        assert any(s.endswith(f"policy get {cfg.hermes.sandbox_name} {option}") for s in calls)
    out = runtime_dir(checkout, cfg)
    out.mkdir(parents=True)
    (out / "stopped").touch()
    assert run(checkout, "verify_deployment.sh").returncode == 1


def test_install_preserves_existing_bundle(checkout):
    dest = checkout / ".local/opt/nemoclaw" / f"v{nemoclaw.BUNDLE}"
    dest.mkdir(parents=True)
    assert run(checkout, "install_nemoclaw.sh").returncode == 1
    assert not list(dest.iterdir())
    result = run(checkout, "install_nemoclaw.sh", "--show-path")
    assert result.returncode == 0
    assert "dist/linux_amd64/bin" in result.stdout


def test_installer_uses_release_pin(checkout):
    pin = checkout / "src/agent_stack/nemoclaw.version"
    pin.write_text("5.6.7\n")
    result = run(checkout, "install_nemoclaw.sh", "--show-path")
    assert result.returncode == 0
    assert result.stdout.count("nemoclaw/v5.6.7/dist/linux_amd64/bin") == 2
    pin.write_text("../elsewhere\n")
    assert run(checkout, "install_nemoclaw.sh", "--show-path").returncode == 1
