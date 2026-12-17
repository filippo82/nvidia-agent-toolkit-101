"""Keep the Fabric bearer credential on the host and Gym on container loopback."""

import base64
import io
import json
import os
import socket
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager
from pathlib import Path

from agent_stack.nemoclaw import HOME, engine, osh, read, run_access, verify_applied
from agent_stack.report_storage import atomic_text


@contextmanager
def forward(out, cfg):
    name = cfg["hermes"]["sandbox_name"]
    port = cfg["hermes"]["api_port"]
    with socket.socket() as check:
        check.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        check.bind(("127.0.0.1", port))
    proc = subprocess.Popen(
        [
            *osh(out),
            "forward",
            "service",
            name,
            "--target-port",
            str(port),
            "--local",
            f"127.0.0.1:{port}",
        ],
        stdout=subprocess.DEVNULL,
    )
    try:
        for _ in range(100):
            if proc.poll() is not None:
                raise RuntimeError("OpenShell forward exited")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=1):
                    break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("OpenShell forward did not become ready")
        token = subprocess.check_output(
            [*osh(out), "sandbox", "exec", "-n", name, "--", "cat", f"{HOME}/interfaces/api.token"],
            text=True,
        ).strip()
        if not token or proc.poll() is not None:
            raise RuntimeError("Missing live Fabric API credential or forward")
        yield token
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def exchange(request, timeout):
    """One request at a time, on a private per-evaluation directory shared with Gym."""
    if not os.getenv("STACK_GYM_CHANNEL"):
        return urllib.request.urlopen(request, timeout=timeout)
    channel = Path(os.environ["STACK_GYM_CHANNEL"])
    ident = uuid.uuid4().hex
    atomic_text(
        channel / "request.json",
        json.dumps(
            {
                "id": ident,
                "body": json.loads(request.data),
                "session": request.get_header("X-hermes-session-key"),
            }
        ),
    )
    deadline = time.monotonic() + timeout + 3
    reply = channel / ident
    while not reply.exists():
        if time.monotonic() >= deadline:
            raise TimeoutError("Gym transport timed out")
        time.sleep(0.025)
    data = read(reply)
    reply.unlink()
    if data.get("error") == "timeout":
        raise TimeoutError()
    if data.get("error"):
        raise OSError("Hermes transport failed")
    headers = {"X-Hermes-Session-Id": data.get("session")}
    if data["status"] != 200:
        raise urllib.error.HTTPError(
            request.full_url, data["status"], "Hermes failure", headers, None
        )
    result = io.BytesIO(base64.b64decode(data["payload"]))
    result.status = data["status"]
    result.headers = headers
    return result


def respond(item, port, key, timeout):
    if (
        item["body"].get("model") not in {"baseline", "routed"}
        or item["body"].get("stream")
        or not isinstance(item["session"], str)
    ):
        raise ValueError("Invalid Gym request")
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/responses",
        data=json.dumps(item["body"]).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
            "X-Hermes-Session-Key": item["session"],
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as reply:
            return {
                "session": reply.headers.get("X-Hermes-Session-Id"),
                "status": reply.status,
                "payload": base64.b64encode(reply.read()).decode(),
            }
    except urllib.error.HTTPError as exc:
        return {"status": exc.code, "session": exc.headers.get("X-Hermes-Session-Id")}
    except OSError as exc:
        return {
            "error": "timeout"
            if isinstance(getattr(exc, "reason", exc), TimeoutError)
            else "transport"
        }


@contextmanager
def serve_gym(cfg, out):
    run_access(out, "ready")
    with forward(out, cfg.model_dump()) as token, tempfile.TemporaryDirectory(dir=out) as directory:
        channel = Path(directory)
        request = channel / "request.json"
        stop = threading.Event()

        def serve():
            while not stop.wait(0.025):
                if not request.exists():
                    continue
                item = read(request)
                request.unlink()
                ident = uuid.UUID(hex=item["id"]).hex
                result = respond(item, cfg.hermes.api_port, token, cfg.evaluation.timeout_seconds)
                atomic_text(channel / ident, json.dumps(result))
                if result.get("status") != 200:
                    return

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        try:
            yield channel
        finally:
            stop.set()
            thread.join()


def gym_command(root, cfg, channel, args, *, name=None):
    from agent_stack.config import runtime_dir

    out = runtime_dir(root, cfg)
    info = verify_applied(cfg, out)
    return [
        *engine(cfg),
        "run",
        "--rm",
        *(["--name", name] if name else []),
        "--network",
        "none",
        "-e",
        "STACK_GYM_CHANNEL=/channel",
        "-v",
        f"{channel}:/channel",
        "-v",
        f"{out}/config.json:/stack/.runtime/config.json:ro",
        "-v",
        f"{root}/evals:/stack/evals:ro",
        "-v",
        f"{root}/artifacts:/stack/artifacts",
        info["images"]["gym"],
        *args,
    ]


def record_runtime(manifest, cfg, out):
    from agent_stack.nemoclaw import BUNDLE, FABRIC

    info = verify_applied(cfg, out)
    manifest["runtime"] = {
        "engine": info["engine"],
        "nemoclaw": BUNDLE,
        "fabric": FABRIC,
        "hermes": cfg.hermes.source.ref,
        "openshell": "0.1.10",
        "relay": cfg.hermes.relay_version,
        "switchyard": cfg.hermes.switchyard_plugin_version,
        "gym": cfg.evaluation.gym_ref,
        "agent_digest": info["agent"],
        "images": info["images"],
    }
    manifest["verifier_image_id"] = info["images"]["verifier"]
