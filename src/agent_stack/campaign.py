"""Serial Gym campaigns; the host owns fixtures, snapshots and artifact grading."""

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import threading
import time
import uuid
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

from agent_stack.config import runtime_dir
from agent_stack.evaluation import bridge_handler, gym_config
from agent_stack.grading import grade, unpack
from agent_stack.nemoclaw import engine, run_access
from agent_stack.suite import VERSION, generate, schedule
from agent_stack.transport import gym_command, record_runtime


def write(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
    temp.replace(path)


def access_control(root, action, *args, out):
    """Keep the helper's diagnostic visible when a captured control command fails."""

    try:
        if action in {"snapshot", "fixtures", "export-workspace"}:
            args = (str(root / Path(args[0]).relative_to("/stack")), *args[1:])
        return run_access(out, action, *args, capture_output=True, text=True)
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or "").strip().splitlines()
        message = detail[-1][:1000] if detail else "inspect the OpenShell logs"
        raise RuntimeError(f"Access {action} failed: {message}") from None


def create_run(root, config, split, repeats=None, case_delay=30):
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:8]
    run = root / "artifacts" / run_id
    run.mkdir(parents=True)
    tasks = generate(split)
    repeats = repeats or (3 if split == "main" else 1)
    write(run / "tasks.json", tasks)
    cases = schedule(tasks, repeats)
    for case in cases:
        case["status"] = "planned"
    manifest = {
        "schema_version": 1,
        "auxiliary_capture_schema": 1,
        "run_id": run_id,
        "started_at": datetime.now(UTC).isoformat(),
        "suite": VERSION,
        "split": split,
        "seed": 42,
        "repeats": repeats,
        "case_delay_seconds": case_delay,
        "task_ids": [t["id"] for t in tasks],
        "config": config.model_dump(mode="json"),
        "config_sha256": (runtime_dir(root, config) / "config.sha256").read_text().strip(),
        "pricing": config.pricing.model_dump(mode="json"),
        "cases": cases,
        "dataset_sha256": hashlib.sha256((run / "tasks.json").read_bytes()).hexdigest(),
        "generator_sha256": hashlib.sha256(
            Path(__file__).with_name("suite.py").read_bytes()
        ).hexdigest(),
        "grader_sha256": hashlib.sha256(
            Path(__file__).with_name("grading.py").read_bytes()
        ).hexdigest(),
    }
    record_runtime(manifest, config, runtime_dir(root, config))
    write(run / "manifest.json", manifest)
    return run, manifest


def safe_replay(case):
    try:
        requests = [json.loads(x) for x in (case / "requests.jsonl").read_text().splitlines()]
        raw = json.loads((case / "hermes-response.json").read_text())
        capture = json.loads((case / "capture.json").read_text())
        return (
            len(requests) == 1
            and requests[0]["status"] == 200
            and capture.get("settled")
            and raw.get("status") in {"completed", "incomplete"}
        )
    except (OSError, ValueError, KeyError):
        return False


def wait_file(path, process, seconds):
    deadline = time.monotonic() + seconds
    while not path.exists():
        if process.poll() is not None or time.monotonic() > deadline:
            raise RuntimeError(
                f"Gym stopped or deadline expired waiting for {path.name}; inspect log"
            )
        time.sleep(0.1)


def classify_turn(folder, requests):
    if any(r["status"] != 200 for r in requests):
        raise RuntimeError("Infrastructure failure; remote execution may still be running")
    sessions = {r.get("session_id") for r in requests}
    ends = [
        e
        for line in (folder / "auxiliary-usage.jsonl").read_text().splitlines()
        if (e := json.loads(line)).get("event") == "session_end" and e.get("session_id") in sessions
    ]
    if any(e.get("exit_kind") in {"failed", "interrupted"} for e in ends):
        raise RuntimeError("Native runtime failure or interruption; inspect Hermes")
    raw = json.loads((folder / "hermes-response.json").read_text())
    if raw.get("status") == "incomplete":
        if ends and all(e.get("exit_kind") == "budget_exhausted" for e in ends):
            return "agent_budget_exhausted"
        raise RuntimeError("Incomplete reply without a confirmed native task-budget exit")
    return "agent_budget_exhausted" if any(r.get("task_failure") for r in requests) else None


def orchestrate_campaign(
    root, config, split="main", resume=None, *, repeats=None, case_delay=30, channel=None
):
    from functools import partial

    from agent_stack.grading import execute_python
    from agent_stack.report import write_report

    if resume:
        run = resume.resolve()
        if not run.is_relative_to((root / "artifacts").resolve()):
            raise ValueError("Resume path must be under artifacts")
        manifest = json.loads((run / "manifest.json").read_text())
        current = {}
        record_runtime(current, config, runtime_dir(root, config))
        if current["runtime"] != manifest.get("runtime"):
            raise ValueError("Resume requires the original deployment images")
        if manifest.get("suite") != VERSION:
            raise ValueError("Unsupported campaign version")
        if (
            manifest["config_sha256"]
            != (runtime_dir(root, config) / "config.sha256").read_text().strip()
        ):
            raise ValueError("Resume requires the saved configuration and prices")
        if (
            hashlib.sha256((run / "tasks.json").read_bytes()).hexdigest()
            != manifest["dataset_sha256"]
        ):
            raise ValueError("Frozen campaign dataset changed")
        if hashlib.sha256(
            Path(__file__).with_name("grading.py").read_bytes()
        ).hexdigest() != manifest.get("grader_sha256"):
            raise ValueError("Grader changed; use a new suite version and campaign")
        for c in manifest["cases"]:
            folder = run / c["directory"]
            if c["status"] != "completed" and (folder / "dispatched.json").exists():
                if not safe_replay(folder):
                    raise ValueError(
                        "Unfinished remote work cannot be retried automatically; inspect Hermes"
                    )
    else:
        run, manifest = create_run(root, config, split, repeats, case_delay)
    tasks = {t["id"]: t for t in json.loads((run / "tasks.json").read_text())}
    pending = [c["case_id"] for c in manifest["cases"] if c["status"] != "completed"]
    for case in manifest["cases"]:
        folder = (run / case["directory"]).resolve()
        if not folder.is_relative_to(run.resolve()):
            raise ValueError("Case directory escapes campaign")
        if case["case_id"] in pending and not safe_replay(folder):
            (folder / "ready.json").unlink(missing_ok=True)
    if not pending:
        print(f"Campaign already complete. Report: {write_report(run)}", flush=True)
        return
    segment = uuid.uuid4().hex[:8]
    write(run / f"dispatch-{segment}.json", pending)
    container = config.project + "-campaign-" + segment
    manifest.setdefault("segments", []).append({"id": segment, "container": container})
    manifest.pop("finished_at", None)
    manifest["status"] = "running"
    write(run / "manifest.json", manifest)
    remote_run = "/stack/artifacts/" + run.name
    print(f"Campaign: {run} ({len(pending)} remaining agent runs)", flush=True)
    identity = None

    def control(action, *args):
        return access_control(root, action, *args, out=runtime_dir(root, config))

    with (run / f"campaign-{segment}.log").open("w") as log:
        write_report(run)
        process = None
        try:
            process = subprocess.Popen(
                gym_command(
                    root,
                    config,
                    channel,
                    [
                        "python",
                        "-m",
                        "agent_stack.campaign",
                        "--worker",
                        "--run",
                        remote_run,
                        "--dispatch",
                        segment,
                    ],
                    name=container,
                ),
                cwd=root,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            for case in manifest["cases"]:
                if case["case_id"] not in pending:
                    continue
                folder = run / case["directory"]
                folder.mkdir(parents=True, exist_ok=True)
                remote_case = remote_run + "/" + case["directory"]
                task = tasks[case["task_id"]]
                replay = safe_replay(folder)
                if not replay:
                    # Outside the measured agent request. Pace public-API campaigns
                    # without changing model budgets or silently retrying failed turns.
                    time.sleep(manifest.get("case_delay_seconds", 30))
                    state = json.loads(control("prepare-campaign").stdout)
                    if not state.get("capture", {}).get("turn_status"):
                        raise RuntimeError(
                            "Campaign requires the native turn-status capture plugin"
                        )
                    if identity is not None and state["identity"] != identity:
                        raise RuntimeError("Hermes process changed within this campaign segment")
                    identity = state["identity"]
                    state["campaign"] = True
                    write(folder / "boundary.json", state)
                    write(
                        folder / "workspace.json",
                        {"files": task["files"], "outputs": task["outputs"]},
                    )
                    control("fixtures", remote_case)
                    case.update(
                        status="prepared", identity=identity, capture=state.get("capture", {})
                    )
                    write(run / "manifest.json", manifest)
                write(folder / "ready.json", {"case_id": case["case_id"]})
                wait_file(
                    folder / "requests.jsonl", process, config.evaluation.timeout_seconds + 180
                )
                requests = [
                    json.loads(x) for x in (folder / "requests.jsonl").read_text().splitlines()
                ]
                if not replay:
                    try:
                        control("snapshot", remote_case, str(state["offset"]), json.dumps(state))
                        control("export-workspace", remote_case)
                    finally:
                        case["status"] = "responded"
                        write(run / "manifest.json", manifest)
                    failure = classify_turn(folder, requests)
                    if not json.loads((folder / "capture.json").read_text()).get("settled"):
                        raise RuntimeError(
                            "Missing turn completion; stop before preparing another case"
                        )
                    unpack(folder / "workspace.tar.gz", folder / "workspace")
                    result = grade(
                        task,
                        folder / "workspace",
                        folder / "events.jsonl",
                        manifest["verifier_image_id"],
                        execute=partial(execute_python, command_prefix=engine(config)),
                    )
                    if failure:
                        result["passed"] = False
                        result["task_failure"] = "agent_budget_exhausted"
                    write(folder / "verification.json", {"case_id": case["case_id"], **result})
                elif not (folder / "verification.json").exists():
                    unpack(folder / "workspace.tar.gz", folder / "workspace")
                    result = grade(
                        task,
                        folder / "workspace",
                        folder / "events.jsonl",
                        manifest["verifier_image_id"],
                        execute=partial(execute_python, command_prefix=engine(config)),
                    )
                    if classify_turn(folder, requests):
                        result["passed"] = False
                        result["task_failure"] = "agent_budget_exhausted"
                    write(folder / "verification.json", {"case_id": case["case_id"], **result})
                wait_file(folder / "gym-result.json", process, 120)
                result = json.loads((folder / "gym-result.json").read_text())
                (folder / "rollouts.jsonl").write_text(json.dumps(result) + "\n")
                case["status"] = "completed"
                write(run / "manifest.json", manifest)
                completed = sum(c["status"] == "completed" for c in manifest["cases"])
                print(
                    f"{completed}/{len(manifest['cases'])} {case['case_id']}: "
                    f"{'PASS' if result['reward'] == 1 else 'FAIL'}",
                    flush=True,
                )
                write_report(run)
            if process.wait(timeout=120):
                raise RuntimeError("Gym campaign exited unsuccessfully; inspect log")
            manifest["status"] = "completed"
            manifest["finished_at"] = datetime.now(UTC).isoformat()
        except BaseException:
            manifest["status"] = "interrupted"
            if process is not None:
                subprocess.run(
                    [*engine(config), "stop", "--time", "5", container],
                    capture_output=True,
                    check=False,
                    timeout=30,
                )
                process.wait(timeout=30)
            raise
        finally:
            write(run / "manifest.json", manifest)
            print(f"Report: {write_report(run)}", flush=True)


def campaign_config(base, timeout, run, case_delay=30):
    native = gym_config(base, timeout)
    native["reasoning"] = {
        "resources_servers": {
            "toolkit_eval": {
                "entrypoint": "app.py",
                "domain": "coding",
                "verified": False,
                "description": "Independent artifact checks",
                "value": "Coding/data evaluation",
                "campaign_root": str(run),
                "grading_timeout": 120,
            }
        }
    }
    native["remote_agent"]["responses_api_agents"]["remote_agent"]["run_timeout_secs"] = (
        timeout + case_delay + 180
    )
    native["remote_agent"]["responses_api_agents"]["remote_agent"][
        "remote_responses_timeout_secs"
    ] = timeout + case_delay + 30
    return native


def router(run, selected, cases, timeout, upstream, key):
    class Router(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            case_id = (body.get("metadata") or {}).get("stack_case_id", "")
            if self.path != "/v1/responses" or case_id not in selected:
                self.send_error(400, "Invalid campaign case")
                return
            case = cases[case_id]
            folder = run / case["directory"]
            deadline = time.monotonic() + 120
            while not (folder / "ready.json").exists() and time.monotonic() < deadline:
                time.sleep(0.1)
            if not (folder / "ready.json").exists() or body.get("model") != case["condition"]:
                self.send_error(409, "Case is not ready")
                return
            if (folder / "requests.jsonl").exists():
                if not safe_replay(folder):
                    self.send_error(409, "Remote execution cannot be retried")
                    return
                result = json.loads((folder / "hermes-response.json").read_text())
                result.setdefault("tools", [])
                result.setdefault("parallel_tool_calls", False)
                result.setdefault("tool_choice", "auto")
                for i, item in enumerate(result.get("output", [])):
                    if item.get("type") == "message":
                        item.setdefault("id", f"msg_{case_id}_{i}")
                if result.get("usage") and not all(
                    k in result["usage"] for k in ("input_tokens_details", "output_tokens_details")
                ):
                    result["usage"] = None
                payload = json.dumps(result).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            try:
                with (folder / "dispatched.json").open("x") as marker:
                    json.dump({"case_id": case_id}, marker)
            except FileExistsError:
                self.send_error(409, "Remote attempt already dispatched; automatic retry refused")
                return
            self.rfile = io.BytesIO(json.dumps(body).encode())
            self.headers.replace_header("Content-Length", str(len(self.rfile.getvalue())))
            handler = bridge_handler(
                upstream, key, case["condition"], case_id, folder, timeout, campaign=True
            )
            handler.do_POST(self)

    return Router


def worker(run, dispatch):
    from nemo_gym.cli.env import RunHelper
    from nemo_gym.config import GlobalConfigDictParserConfig
    from omegaconf import OmegaConf

    manifest = json.loads((run / "manifest.json").read_text())
    tasks = {t["id"]: t for t in json.loads((run / "tasks.json").read_text())}
    selected = json.loads((run / f"dispatch-{dispatch}.json").read_text())
    cases = {c["case_id"]: c for c in manifest["cases"]}
    timeout = manifest["config"]["evaluation"]["timeout_seconds"]
    if not os.environ.get("STACK_GYM_CHANNEL"):
        raise RuntimeError("Gym requires a private host channel")
    upstream = "http://hermes.invalid"
    bridge = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        router(run, selected, cases, timeout, upstream, ""),
    )
    threading.Thread(target=bridge.serve_forever, daemon=True).start()
    native = campaign_config(
        f"http://127.0.0.1:{bridge.server_port}",
        timeout,
        run,
        manifest.get("case_delay_seconds", 30),
    )
    path = run / f"gym-{dispatch}.yaml"
    path.write_text(yaml.safe_dump(native))
    input_path = run / f"input-{dispatch}.jsonl"
    rows = [
        {
            "question": tasks[cases[k]["task_id"]]["question"],
            "metadata": {"case_id": k},
            "responses_create_params": {
                "model": cases[k]["condition"],
                "stream": False,
                "metadata": {"stack_case_id": k},
                "input": [{"role": "user", "content": tasks[cases[k]["task_id"]]["question"]}],
            },
        }
        for k in selected
    ]
    input_path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    runner = RunHelper()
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
                str(path),
                "--agent",
                "remote_agent",
                "-i",
                str(input_path),
                "-o",
                str(run / f"rollouts-{dispatch}.jsonl"),
                "--limit",
                str(len(rows)),
                "--concurrency",
                "1",
            ],
            check=True,
        )
    finally:
        runner.shutdown()
        bridge.shutdown()
        bridge.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", action="store_true", required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--dispatch", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-f0-9]{8}", args.dispatch):
        raise ValueError("Invalid dispatch identity")
    worker(args.run, args.dispatch)
