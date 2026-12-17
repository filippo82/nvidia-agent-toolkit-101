"""NemoClaw Agent Configs. Only the bundle owns the gateway and sandbox."""

import json
import os
import platform
import re
import subprocess
import sys
import uuid
from copy import deepcopy
from pathlib import Path

import yaml

from agent_stack.config import check_bundle_schema, digest, runtime_dir
from agent_stack.report_storage import atomic_text

BUNDLE = Path(__file__).with_name("nemoclaw.version").read_text().strip()
if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", BUNDLE):
    raise ValueError("Expected an exact release number in nemoclaw.version")
LOCAL_IMAGE = "local-agent@sha256:" + "0" * 64
FABRIC = "1b200fa125a43168538a234be079c8510d75ccfb"
HOME = "/sandbox/artifacts/.fabric/state/nvidia.fabric.hermes/main"
STOCK = (
    "ghcr.io/nvidia/nemoclaw/v1/hermes@"
    "sha256:afc4eef5866e2d717fd9a2e7d2d28368b8adde107770af030f9863140a1a2359"
)


def read(path):
    return json.loads(path.read_text())


def configure(cfg, root, out):
    uid = out / "uid"
    supplied = uuid.UUID(cfg.document["metadata"]["uid"])
    if not uid.exists():
        if (out / "state").exists() or (out / "applied.json").exists():
            raise ValueError(
                "Missing deployment UID. Recover the original state before continuing."
            )
        with uid.open("x") as f:
            f.write(str(supplied if supplied.int else uuid.uuid4()))
    if supplied.int and supplied != uuid.UUID(uid.read_text().strip()):
        raise ValueError("Deployment UID conflicts with retained state. Restore the original UID.")
    preview = document(
        cfg,
        out,
        cfg.deployment.socket
        or ("unix:///var/run/docker.sock" if cfg.deployment.engine == "docker" else endpoint(cfg)),
    )
    check_bundle_schema(preview)
    # Only files and build arguments consumed by a local image influence its tag.
    build_inputs = {
        "bundle": BUNDLE,
        "base": STOCK,
        "hermes": cfg.hermes.source.model_dump(),
        "relay": cfg.hermes.relay_version,
        "switchyard": cfg.hermes.switchyard_plugin_version,
        "gym": [cfg.evaluation.gym_repository, cfg.evaluation.gym_ref],
    }
    for directory, patterns in (
        (
            root,
            [
                "docker/*.Dockerfile",
                "docker/*.py",
                "docker/*/*.py",
                "docker/*/*.yaml",
                "docker/*/requirements.txt",
                "src/agent_stack/*.py",
                "pyproject.toml",
                "uv.lock",
            ],
        ),
        (out, ["settings/config.yaml", "settings/pricing.json", "settings/switchyard.toml"]),
    ):
        for pattern in patterns:
            for path in directory.glob(pattern):
                build_inputs[str(path.relative_to(directory))] = digest(path.read_text())
    fingerprint = digest(build_inputs)
    desired = digest(
        {"build": fingerprint, "native": preview, "toolkit": cfg.model_dump(mode="json")}
    )
    atomic_text(out / "build.sha256", fingerprint + "\n")
    atomic_text(out / "config.sha256", desired + "\n")
    atomic_text(out / "deployment.preview.yaml", yaml.safe_dump(preview, sort_keys=False))


def document(cfg, out, socket, image=None):
    # Resolve machine-local fields on a copy. Never merge, normalize or rewrite policy.
    doc = deepcopy(cfg.document)
    doc["metadata"]["uid"] = str(uuid.UUID((out / "uid").read_text().strip()))
    spec = doc["spec"]
    spec["gateway"]["target"][cfg.deployment.engine]["engine"] = socket
    target = spec["sandboxes"][cfg.hermes.sandbox_name]["image"]
    if image:
        if target["ref"] not in {LOCAL_IMAGE, image}:
            raise ValueError("Pinned sandbox image conflicts with the verified local agent digest")
        target["ref"] = image
    return doc


def endpoint(cfg):
    driver = cfg.deployment
    if driver.engine == "podman" and platform.system() != "Linux":
        raise ValueError("The native Podman target requires local rootless Linux")
    socket = driver.socket
    if not socket:
        if driver.engine == "docker":
            socket = (
                os.getenv("DOCKER_HOST")
                or subprocess.check_output(
                    ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
                    text=True,
                ).strip()
            )
        else:
            socket = f"unix:///run/user/{os.getuid()}/podman/podman.sock"
    if not socket.startswith("unix:///"):
        raise ValueError("Choose a local Unix engine socket")
    return socket


def engine(cfg, socket=None):
    return [
        cfg.deployment.engine,
        "--host" if cfg.deployment.engine == "docker" else "--url",
        socket or endpoint(cfg),
    ]


def osh(out):
    return ["nemoclaw", "osh", "--state-dir", str(out / "state"), "--"]


def validate_bundle():
    version = subprocess.check_output(["nemoclaw", "--version"], text=True).strip()
    if version != f"nemoclaw {BUNDLE}":
        raise ValueError(f"Install the verified NemoClaw {BUNDLE} bundle. Found {version}")


def inspect_images(command, refs):
    return json.loads(subprocess.check_output([*command, "image", "inspect", *refs], text=True))


def build(cfg, root, out):
    socket = endpoint(cfg)
    command = engine(cfg, socket)
    fingerprint = (out / "build.sha256").read_text().strip()
    tags = {
        name: f"{cfg.project}-nc-{name}:{fingerprint[:12]}" for name in ("agent", "gym", "verifier")
    }
    for name, args in {
        "agent": [
            "--build-context",
            f"settings={out / 'settings'}",
            "--build-arg",
            f"HERMES_REF={cfg.hermes.source.ref}",
            "--build-arg",
            f"RELAY_VERSION={cfg.hermes.relay_version}",
            "--build-arg",
            f"SWITCHYARD_PLUGIN_VERSION={cfg.hermes.switchyard_plugin_version}",
        ],
        "gym": [
            "--build-arg",
            f"GYM_REPOSITORY={cfg.evaluation.gym_repository}",
            "--build-arg",
            f"GYM_REF={cfg.evaluation.gym_ref}",
        ],
        "verifier": [],
    }.items():
        recipe = "fabric" if name == "agent" else name
        subprocess.run(
            [*command, "build", "-t", tags[name], "-f", f"docker/{recipe}.Dockerfile", *args, "."],
            cwd=root,
            check=True,
        )
    images = inspect_images(command, list(tags.values()))
    digest_ref = next(
        (
            d
            for d in images[0].get("RepoDigests") or []
            if re.fullmatch(r"[^@]+@sha256:[0-9a-f]{64}", d)
            and d.split("@")[0].split("/")[-1] == tags["agent"].split(":")[0]
        ),
        None,
    )
    if not digest_ref:
        raise RuntimeError("No local agent repository digest. Use a containerd image store.")
    info = {
        "engine": cfg.deployment.engine,
        "socket": socket,
        "fingerprint": fingerprint,
        "agent": digest_ref,
        "images": {name: img["Id"] for name, img in zip(tags, images, strict=True)},
    }
    document(cfg, out, socket, digest_ref)
    atomic_text(out / "build.json", json.dumps(info))
    deployment(cfg, out)


def deployment(cfg, out):
    if not (out / "build.json").exists():
        raise ValueError("Run agent-stack build first")
    info = read(out / "build.json")
    if (
        info["fingerprint"] != (out / "build.sha256").read_text().strip()
        or info["engine"] != cfg.deployment.engine
        or info["socket"] != endpoint(cfg)
    ):
        raise ValueError("Deployment inputs or engine changed. Rebuild and review the plan.")
    doc = document(cfg, out, info["socket"], info["agent"])
    atomic_text(out / "deployment.yaml", yaml.safe_dump(doc, sort_keys=False))
    return {
        **info,
        "configuration": (out / "config.sha256").read_text().strip(),
        "sandbox": cfg.hermes.sandbox_name,
    }


def provider_environment(cfg, root):
    env = os.environ.copy()
    name = next(iter(cfg.switchyard["llm_clients"].values())).get("api_key_env")
    if name and not env.get(name):
        env_file = root / ".env"
        if env_file.is_file():
            for line in env_file.read_text().splitlines():
                key, _, value = line.partition("=")
                if key.strip() == name:
                    env[name] = value.strip().strip("'\"")
        if not env.get(name):
            raise ValueError(f"Set {name} in .env or the environment")
    return env


def lifecycle(action, out, env, *, removing=False):
    command = [
        "nemoclaw",
        action,
        "--state-dir",
        str(out / "state"),
        "-o",
        "json",
        "--progress",
        "off",
    ]
    if action != "destroy":
        command += ["--non-interactive"]
        command += ["--destroy"] if removing else [str(out / "deployment.yaml")]
    result = subprocess.run(command, env=env, stdout=subprocess.PIPE, text=True)
    try:
        data = json.loads(result.stdout)
    except ValueError as exc:
        raise RuntimeError(f"Missing or incomplete NemoClaw {action} output") from exc
    if result.returncode:
        error = data.get("error", {})
        code = error.get("code") if isinstance(error, dict) else None
        raise RuntimeError(
            f"NemoClaw {action} failed ({code or result.returncode}). "
            f"Inspect the deployment in {out / 'state'} before retrying."
        )
    if action == "plan":
        check_plan(data, removing=removing)
        if not data["changes"]:
            print("No deployment changes")
    return data


def check_plan(data, *, removing=False):
    if data.get("outcome") != "planned" or not isinstance(data.get("changes"), list):
        raise ValueError("Incomplete NemoClaw plan")
    blocked = []
    for change in data["changes"]:
        actions = change.get("actions")
        if not actions or not isinstance(actions, list):
            raise ValueError("Missing resource action in plan")
        print(f"{', '.join(actions)}  {change['resource']}")
        if not set(actions) <= {"create", "update", "read", "no-op"}:
            blocked.append(change["resource"])
    for item in data.get("deferred", []):
        print(f"Deferred: {item}")
    if blocked and not removing:
        raise ValueError(
            "Replacement or deletion blocked. Verify your backup and use a separate project. "
            "See docs/operations.md."
        )


def check_podman_network():
    import ipaddress
    import shutil

    if not shutil.which("pasta"):
        raise ValueError("Install the passt package. See docs/podman.md.")
    if not shutil.which("ip"):
        raise ValueError("Install iproute2 to inspect the Podman host network. See docs/podman.md.")
    routes = json.loads(subprocess.check_output(["ip", "-j", "-4", "route", "show", "default"]))
    if routes and routes[0].get("dev"):
        addresses = json.loads(
            subprocess.check_output(["ip", "-j", "-4", "addr", "show", "dev", routes[0]["dev"]])
        )
        private = [
            ipaddress.ip_network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
        ]
        for interface in addresses:
            for addr in interface.get("addr_info", []):
                if any(ipaddress.ip_address(addr["local"]) in network for network in private):
                    return
    raise ValueError("Podman requires private IPv4 on the default route. See docs/podman.md.")


def doctor(cfg, root):
    validate_bundle()
    check_bundle_schema(cfg.document, required=True)
    socket = endpoint(cfg)
    cmd = engine(cfg, socket)
    if cfg.deployment.engine == "docker":
        try:
            subprocess.run(["docker", "buildx", "version"], check=True, capture_output=True)
        except (OSError, subprocess.CalledProcessError) as exc:
            raise ValueError(
                "Docker Buildx is required. Check docker buildx version. "
                "On Ubuntu install docker-buildx-plugin. On Mac see "
                "docs/mac.md#fix-buildx-discovery or repair Docker Desktop."
            ) from exc
        raw = subprocess.check_output([*cmd, "info", "--format", "{{json .}}"], text=True)
        data = json.loads(raw)
        if int(data["ServerVersion"].split(".")[0]) < 28:
            raise ValueError("Docker Engine 28+ required")
        print(f"Docker {data['ServerVersion']} {data['Architecture']} {data['DriverStatus']}")
        if "containerd.snapshotter" not in str(data["DriverStatus"]):
            print("Check repository digest retention with agent-stack build")
    else:
        data = json.loads(subprocess.check_output([*cmd, "info", "--format", "json"], text=True))
        host = data["host"]
        if (
            not host["security"]["rootless"]
            or host.get("rootlessNetworkCmd") != "pasta"
            or int(data["version"]["Version"].split(".")[0]) < 5
        ):
            raise ValueError("Podman requires rootless Linux, Podman 5+ and pasta networking")
        check_podman_network()
        print("Experimental Linux Podman with pasta and private IPv4 on the default route.")
    provider_environment(cfg, root)
    print(f"NemoClaw {BUNDLE}, {socket}, credential references available")


def verify_applied(cfg, out):
    info = deployment(cfg, out)
    if not (out / "applied.json").exists() or read(out / "applied.json") != info:
        raise ValueError("Run agent-stack plan and up for this build before evaluation")
    return info


def run_access(out, action, *args, **kwargs):
    env = os.environ.copy()
    env.pop("HERMES_API_KEY", None)
    env["AGENT_STACK_NC_DIR"] = str(out)
    return subprocess.run(
        [sys.executable, "-m", "agent_stack.access", action, *args], check=True, env=env, **kwargs
    )


# OpenShell exec receives provider placeholders under generated names. Restore
# the same mapping as the Fabric API child, entirely within the sandbox.
TERMINAL = """
import json,os,sys
from pathlib import Path
home=Path(sys.argv[1])
os.environ.update(HERMES_HOME=str(home),HOME=str(home),HERMES_YOLO_MODE="0",
                  TERMINAL_ENV="local",PATH="/opt/fabric/bin:"+os.environ["PATH"])
from hermes_cli.config import load_config
key_name=load_config()["providers"]["custom"]["key_env"]
os.environ["OPENAI_API_KEY"]=os.environ[key_name]
runtime=json.loads(Path('/sandbox/traces/api-runtime.json').read_text())
os.environ["HERMES_NEMO_RELAY_PLUGINS_TOML"]=runtime["relay_config"]
os.execv("/opt/fabric/bin/hermes",["hermes","--cli"])
"""


def dispatch(args, cfg, root):
    from agent_stack.config import render
    from agent_stack.report_storage import locked

    out = runtime_dir(root, cfg)
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    with locked(out / "operation.lock"):
        if args.command == "doctor":
            return doctor(cfg, root)
        stopped = out / "stopped"
        name = cfg.hermes.sandbox_name
        if args.command == "down":
            stop_web(cfg)
            if (out / "applied.json").is_file() and not stopped.exists():
                validate_bundle()
                if read(out / "applied.json")["socket"] != endpoint(cfg):
                    raise ValueError("Choose the original engine before stopping the deployment")
                if name != read(out / "applied.json").get(
                    "sandbox", read(out / "config.json")["hermes"]["sandbox_name"]
                ):
                    raise ValueError("Choose the original sandbox name before stopping")
                run_access(out, "ready")
                subprocess.run([*osh(out), "sandbox", "stop", name], check=True)
                atomic_text(stopped, name)
            print("Stopped. Managed gateway, sandbox storage and reports retained.")
            return
        render(cfg, root)
        if args.command == "configure":
            print(f"Preview (build resolves image and socket): {out / 'deployment.preview.yaml'}")
            return
        if args.command == "build":
            build(cfg, root, out)
            print(f"Deployment: {out / 'deployment.yaml'}")
            return
        validate_bundle()
        check_bundle_schema(
            yaml.safe_load((out / "deployment.preview.yaml").read_text()), required=True
        )
        if args.command in {"plan", "up"}:
            info = deployment(cfg, out)
            env = provider_environment(cfg, root)
            prior = read(out / "applied.json") if (out / "applied.json").exists() else None
            if prior and (prior["socket"] != info["socket"] or prior.get("sandbox", name) != name):
                raise ValueError("Restore the original engine and sandbox or use a new project")
            if args.command == "up" and stopped.exists():
                # A plan against a stopped workload proposes replacement. Resume
                # only the exact applied deployment, then inspect the live plan.
                if stopped.read_text() != name or prior != info:
                    raise ValueError("Resume with the original applied settings before editing")
                subprocess.run([*osh(out), "sandbox", "start", name], check=True)
                stopped.unlink()
            lifecycle("plan", out, env)
            if args.command == "up":
                if prior and prior != info:
                    run_access(out, "ready")
                applied = lifecycle("apply", out, env)
                if applied.get("outcome") != "succeeded":
                    raise RuntimeError("NemoClaw did not confirm deployment")
                runtime = applied["agents"][cfg.hermes.sandbox_name]["runtimeId"]
                if not re.fullmatch(r"[a-zA-Z0-9_-]+", runtime):
                    raise RuntimeError("Missing Fabric runtime ID")
                atomic_text(out / "runtime-id", runtime)
                run_access(out, "ready")
                atomic_text(out / "applied.json", json.dumps(info))
                print("Hermes ready")
                if args.web:
                    start_web(cfg, root)
            return
        if args.command == "status":
            subprocess.run([*osh(out), "sandbox", "list"], check=True)
            verify_applied(cfg, out)
            if stopped.exists():
                print("Stopped. Use up to resume.")
                return
            return run_access(out, "ready")
        verify_applied(cfg, out)
        if args.command == "destroy":
            if args.confirm != (out / "uid").read_text().strip():
                raise ValueError(
                    f"Confirm the deployment with --confirm {(out / 'uid').read_text()}"
                )
            if stopped.exists():
                raise ValueError("Resume the matching deployment before destroying it.")
            lifecycle("plan", out, os.environ, removing=True)
            run_access(out, "ready")
            if args.skip_backup:
                print(
                    "WARNING: Destroying the workload without a new /sandbox backup.",
                    file=sys.stderr,
                )
            else:
                backup = root / "artifacts/backups" / f"{cfg.project}-{uuid.uuid4().hex}"
                backup.mkdir(parents=True, mode=0o700)
                subprocess.run(
                    [*osh(out), "sandbox", "download", name, "/sandbox", str(backup)], check=True
                )
                verify_backup(backup, out, name)
                print(f"Verified private sandbox export: {backup}")
            if lifecycle("destroy", out, os.environ).get("outcome") != "succeeded":
                raise RuntimeError("NemoClaw did not confirm destruction")
            (out / "applied.json").unlink()
            return
        if args.command == "connect":
            run_access(out, "ready")
            return subprocess.run(
                [
                    *osh(out),
                    "sandbox",
                    "exec",
                    "-n",
                    name,
                    "--tty",
                    "--",
                    "/opt/fabric/bin/python",
                    "-I",
                    "-c",
                    TERMINAL,
                    HOME,
                ],
                check=True,
            )
        if args.command == "eval":
            if args.smoke:
                return run_access(out, "smoke")
            from agent_stack.campaign import orchestrate_campaign
            from agent_stack.evaluation import orchestrate
            from agent_stack.transport import serve_gym

            with serve_gym(cfg, out) as channel:
                if args.suite or args.resume:
                    orchestrate_campaign(
                        root,
                        cfg,
                        args.split,
                        args.resume,
                        repeats=args.repeats,
                        case_delay=args.case_delay,
                        channel=channel,
                    )
                else:
                    orchestrate(root, cfg, channel=channel)
            return
        raise ValueError("Unexpected deployment command")


def verify_backup(backup, out, name):
    import hashlib

    code = """import hashlib,json,pathlib
root=pathlib.Path('/sandbox')
print(json.dumps({str(p.relative_to(root)):hashlib.file_digest(p.open('rb'),'sha256').hexdigest()
 for p in root.rglob('*') if p.is_file() and not p.is_symlink()}))"""
    files = json.loads(
        subprocess.check_output(
            [
                *osh(out),
                "sandbox",
                "exec",
                "-n",
                name,
                "--",
                "/opt/fabric/bin/python",
                "-I",
                "-c",
                code,
            ],
            text=True,
        )
    )
    if not files:
        raise ValueError("Cannot verify an empty backup")
    base = backup / "sandbox" if (backup / "sandbox").is_dir() else backup
    for path, checksum in files.items():
        local = (base / path).resolve()
        if not local.is_relative_to(backup.resolve()) or not local.is_file():
            raise ValueError("Backup is missing files")
        with local.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != checksum:
                raise ValueError("Backup differs from sandbox. State retained.")


def viewer_id(cfg):
    return subprocess.check_output(
        [*engine(cfg), "ps", "--quiet", "--filter", f"label=toolkit.viewer={cfg.project}"],
        text=True,
    ).strip()


def start_web(cfg, root):
    if viewer_id(cfg):
        print("Dashboard: http://localhost:8090")
        return
    (root / "artifacts").mkdir(exist_ok=True)
    subprocess.run(
        [
            *engine(cfg),
            "run",
            "-d",
            "--rm",
            "--name",
            cfg.project + "-viewer",
            "--label",
            f"toolkit.viewer={cfg.project}",
            "-p",
            "127.0.0.1:8090:80",
            "-v",
            f"{root}/web:/usr/share/nginx/html:ro",
            "-v",
            f"{root}/artifacts:/usr/share/nginx/html/reports:ro",
            "-v",
            f"{root}/docker/viewer.conf:/etc/nginx/conf.d/default.conf:ro",
            "nginx:1.28.0-alpine",
        ],
        check=True,
    )
    print("Dashboard: http://localhost:8090")


def stop_web(cfg):
    container = viewer_id(cfg)
    if container:
        subprocess.run([*engine(cfg), "stop", container], check=True)
