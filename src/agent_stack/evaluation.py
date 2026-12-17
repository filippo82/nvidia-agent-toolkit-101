"""Small Gym job and host orchestration; Hermes remains running between cases."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

from agent_stack.config import StackConfig, runtime_dir
from agent_stack.transport import exchange, gym_command, record_runtime


def orchestrate(root: Path, config: StackConfig, *, channel=None) -> None:
    from agent_stack.campaign import access_control
    from agent_stack.report import write_report
    from agent_stack.report_storage import atomic_text

    out = runtime_dir(root, config)
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:8]
    run = root / "artifacts" / run_id
    run.mkdir(parents=True)
    manifest = {
        "schema_version": 1,
        "auxiliary_capture_schema": 1,
        "run_id": run_id,
        "started_at": datetime.now(UTC).isoformat(),
        "status": "running",
        "config": config.model_dump(mode="json"),
        "config_sha256": (out / "config.sha256").read_text().strip(),
        "pricing": config.pricing.model_dump(mode="json"),
        "cases": [],
    }
    tasks = [
        json.loads(line)
        for line in (root / "evals/tasks.jsonl").read_text().splitlines()
        if line.strip()
    ]
    tasks = tasks[: config.evaluation.limit]
    manifest["task_ids"] = [task["id"] for task in tasks]
    # Capture real image identities, not just mutable tag names.
    record_runtime(manifest, config, out)

    def publish():
        atomic_text(run / "manifest.json", json.dumps(manifest, indent=2) + "\n")
        write_report(run)

    identity = None
    failed = False
    try:
        publish()
        for condition in config.evaluation.conditions:
            for task in tasks:
                relative = f"{run_id}/{condition}/{task['id']}"
                case = run / condition / task["id"]
                case.mkdir(parents=True)
                boundary = access_control(root, "prepare", out=out)
                state = json.loads(boundary.stdout.strip())
                if identity is not None and identity != state["identity"]:
                    raise ValueError("Hermes process changed during evaluation")
                identity = state["identity"]
                entry = {
                    "condition": condition,
                    "task_id": task["id"],
                    "directory": f"{condition}/{task['id']}",
                    "identity": identity,
                    "capture": state.get("capture", {}),
                    "expected_answer": task["expected_answer"],
                    "status": "prepared",
                }
                manifest["cases"].append(entry)
                atomic_text(run / "manifest.json", json.dumps(manifest, indent=2) + "\n")
                try:
                    subprocess.run(
                        gym_command(
                            root,
                            config,
                            channel,
                            [
                                "python",
                                "-m",
                                "agent_stack.evaluation",
                                "--condition",
                                condition,
                                "--task",
                                task["id"],
                                "--output",
                                f"/stack/artifacts/{relative}",
                            ],
                        ),
                        cwd=root,
                        check=True,
                    )
                except subprocess.CalledProcessError:
                    entry["infrastructure_error"] = "Gym job failed; see gym.log"
                    failed = True
                finally:
                    access_control(
                        root,
                        "snapshot",
                        f"/stack/artifacts/{relative}",
                        str(state["offset"]),
                        json.dumps(state),
                        out=out,
                    )
                    entry["status"] = "error" if failed else "completed"
                    publish()
                if failed:
                    raise ValueError(
                        "Evaluation stopped after infrastructure failure; inspect Hermes "
                        "before retrying so unfinished work cannot overlap another case"
                    )
        manifest["status"] = "completed"
    except BaseException:
        manifest["status"] = "interrupted"
        raise
    finally:
        manifest["finished_at"] = datetime.now(UTC).isoformat()
        publish()
        print(f"Artifacts: {run}")
        print(f"Create report: uv run agent-stack report artifacts/{run_id}")
    if failed:
        raise ValueError("One or more Gym jobs failed; costs and failures remain in the artifacts")


def bridge_handler(
    upstream: str,
    key: str,
    condition: str,
    session: str,
    output: Path,
    timeout: int,
    *,
    campaign: bool = False,
):
    """Supply auth and envelope compatibility; preserve Hermes's tool transcript."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass  # Do not print bodies, headers or provider failures with credentials.

        def do_POST(self):
            if self.path != "/v1/responses":
                self.send_error(404)
                return
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
            if body.get("model") != condition or body.get("stream"):
                self.send_error(400, "Expected the configured condition and a buffered response")
                return
            started = time.monotonic()
            request = urllib.request.Request(
                upstream + self.path,
                data=json.dumps(body).encode(),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {key}",
                    "X-Hermes-Session-Key": session,
                },
            )
            status = 502
            error_kind = None
            native_session = None
            api_status = None
            task_failure = None
            try:
                with exchange(request, timeout=timeout) as response:
                    native_session = response.headers.get("X-Hermes-Session-Id")
                    payload = response.read()
                    status = response.status
                # Surface terminal failure states instead of scoring a wrap-up as success.
                (output / "hermes-response.json").write_bytes(payload)
                result = json.loads(payload)
                if not isinstance(result, dict):
                    raise ValueError("Expected a Hermes response object")
                api_status = result.get("status")
                reason = (result.get("incomplete_details") or {}).get("reason")
                if (
                    campaign
                    and result.get("status") == "incomplete"
                    and reason
                    in {
                        "max_output_tokens",
                        "max_turns",
                        "max_iterations",
                    }
                ):
                    task_failure = "agent_budget_exhausted"
                classify_incomplete = campaign and result.get("status") == "incomplete"
                if (
                    result.get("status") != "completed"
                    and not task_failure
                    and not classify_incomplete
                ):
                    error_kind = "execution"
                    status, payload = 502, b'{"error":"Hermes did not complete the task"}'
                else:
                    # Hermes omits these client-tool declarations; its tools run internally.
                    result.setdefault("parallel_tool_calls", False)
                    result.setdefault("tool_choice", "auto")
                    result.setdefault("tools", [])
                    for index, item in enumerate(result.get("output", [])):
                        if item.get("type") == "message":
                            item.setdefault("id", f"msg_{result.get('id') or session}_{index}")
                    usage = result.get("usage")
                    if usage and not all(
                        name in usage for name in ("input_tokens_details", "output_tokens_details")
                    ):
                        # Gym requires detailed usage when usage is non-null. Preserve the
                        # original above rather than invent cache/reasoning token counts.
                        result["usage"] = None
                    payload = json.dumps(result).encode()
            except urllib.error.HTTPError as exc:
                native_session = exc.headers.get("X-Hermes-Session-Id") if exc.headers else None
                error_kind = "http"
                status, payload = exc.code, b'{"error":"Hermes API request failed"}'
            except (TimeoutError, urllib.error.URLError, OSError) as exc:
                reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
                if isinstance(reason, TimeoutError):
                    error_kind, status = "timeout", 504
                    message = (
                        f"Hermes exceeded the {timeout}s response timeout; remote work may still "
                        "be running. Inspect Hermes before retrying."
                    )
                else:
                    error_kind, status = "transport", 502
                    message = "Hermes API connection failed; inspect the access service logs"
                payload = json.dumps({"error": message}).encode()
            except ValueError:
                error_kind = "invalid_response"
                status, payload = 502, b'{"error":"Hermes API returned invalid JSON"}'
            record = {
                "status": status,
                "latency_seconds": time.monotonic() - started,
                "session_key": session,
                "session_id": native_session,
            }
            if error_kind:
                record["error_kind"] = error_kind
                if error_kind == "timeout":
                    record["remote_may_be_running"] = True
            if task_failure:
                record["task_failure"] = task_failure
            if campaign:
                record["api_status"] = api_status
            if campaign:
                marker = output / "requests.tmp"
                marker.write_text(json.dumps(record) + "\n")
                marker.replace(output / "requests.jsonl")
            else:
                with (output / "requests.jsonl").open("a") as log:
                    log.write(json.dumps(record) + "\n")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    return Handler


def gym_config(agent_base_url: str, timeout: int) -> dict:
    resources = {
        "entrypoint": "app.py",
        "domain": "math",
        "verified": False,
        "description": "Toolkit smoke tasks",
        "value": "Integration check",
    }
    native = {
        "reasoning": {"resources_servers": {"reasoning_gym": resources}},
        "remote_agent": {
            "responses_api_agents": {
                "remote_agent": {
                    "entrypoint": "app.py",
                    "agent_base_url": agent_base_url,
                    "resources_server": {"type": "resources_servers", "name": "reasoning"},
                    "concurrency": 1,
                    "remote_responses_timeout_secs": timeout + 10,
                    "run_timeout_secs": timeout + 30,
                    "max_steps": 1,
                }
            }
        },
        "showcase": {
            "environment_servers": {
                "legacy_agent": {
                    "entrypoint": "app.py",
                    "agent_server": {"type": "responses_api_agents", "name": "remote_agent"},
                }
            }
        },
    }
    return native


def run_job(condition: str, task_id: str, output: Path) -> None:
    from contextlib import redirect_stderr, redirect_stdout

    from nemo_gym.cli.env import RunHelper
    from nemo_gym.config import GlobalConfigDictParserConfig
    from omegaconf import OmegaConf

    config = json.loads(Path("/stack/.runtime/config.json").read_text())
    output.mkdir(parents=True, exist_ok=True)
    task = next(
        json.loads(line)
        for line in Path("/stack/evals/tasks.jsonl").read_text().splitlines()
        if json.loads(line)["id"] == task_id
    )
    timeout = config["evaluation"]["timeout_seconds"]
    if not os.environ.get("STACK_GYM_CHANNEL"):
        raise RuntimeError("Gym requires a private host channel")
    upstream = "http://hermes.invalid"
    handler = bridge_handler(upstream, "", condition, uuid.uuid4().hex, output, timeout)
    bridge = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    bridge.daemon_threads = True
    threading.Thread(target=bridge.serve_forever, daemon=True).start()
    native = gym_config(f"http://127.0.0.1:{bridge.server_port}", timeout)
    native_path = output / "gym.yaml"
    native_path.write_text(yaml.safe_dump(native))
    row = {
        "question": task["question"],
        "answer": task["expected_answer"],
        "metadata": {"source_dataset": "basic_arithmetic"},
        "responses_create_params": {
            "model": condition,
            "stream": False,
            "input": [{"role": "user", "content": task["question"]}],
        },
    }
    (output / "input.jsonl").write_text(json.dumps(row) + "\n")
    runner = RunHelper()
    with (output / "gym.log").open("w") as log, redirect_stdout(log), redirect_stderr(log):
        try:
            runner.start(
                GlobalConfigDictParserConfig(
                    initial_global_config_dict=OmegaConf.create(native),
                    skip_load_from_cli=True,
                    skip_load_from_dotenv=True,
                )
            )
            subprocess.run(
                [
                    "gym",
                    "eval",
                    "run",
                    "--no-serve",
                    "--config",
                    str(native_path),
                    "--agent",
                    "remote_agent",
                    "-i",
                    str(output / "input.jsonl"),
                    "-o",
                    str(output / "rollouts.jsonl"),
                    "--limit",
                    "1",
                    "--concurrency",
                    "1",
                ],
                cwd="/opt/gym",
                check=True,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=timeout + 240,
            )
            requests = [
                json.loads(line) for line in (output / "requests.jsonl").read_text().splitlines()
            ]
            if not requests or any(request["status"] != 200 for request in requests):
                raise ValueError("Hermes transport or execution failed; stop the comparison")
        finally:
            # Also cleans up partially started fleets when start() raises.
            runner.shutdown()
            bridge.shutdown()
            bridge.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--condition", choices=["baseline", "routed"], required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run_job(args.condition, args.task, args.output)
