"""Trusted artifact checks; candidate Python executes only in the verifier container."""

import csv
import io
import json
import subprocess
import tarfile
import time
import uuid
from pathlib import Path


def unpack(bundle: Path, destination: Path):
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(bundle) as archive:
        members = archive.getmembers()
        if len(members) > 256 or sum(m.size for m in members) > 16 * 1024 * 1024:
            raise ValueError("Workspace export exceeds grading limits")
        for member in members:
            target = (destination / member.name).resolve()
            if not target.is_relative_to(destination.resolve()) or not member.isfile():
                raise ValueError("Unsafe workspace export")
        archive.extractall(destination, members=members, filter="data")
    destination.chmod(0o755)
    for path in destination.rglob("*"):
        path.chmod(0o755 if path.is_dir() else 0o644)


def execute_python(workspace: Path, inputs, image: str, *, command_prefix=("docker",)):
    name = "toolkit-verifier-" + uuid.uuid4().hex[:12]
    command = [
        *command_prefix,
        "run",
        "--rm",
        "--name",
        name,
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--pids-limit",
        "64",
        "--memory",
        "512m",
        "--cpus",
        "1",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=64m",
        "-i",
        "-v",
        f"{workspace.resolve()}:/candidate:ro",
        image,
    ]
    try:
        result = subprocess.run(
            command, input=json.dumps(inputs), capture_output=True, text=True, timeout=30
        )
    except subprocess.TimeoutExpired:
        subprocess.run([*command_prefix, "rm", "-f", name], capture_output=True, check=False)
        return {"candidate_error": True, "candidate_timeout": True}
    if result.returncode == 125:
        raise RuntimeError("Verifier container could not start")
    if result.returncode != 0 or len(result.stdout) > 16 * 1024 * 1024:
        return {"candidate_error": True}
    try:
        data = json.loads(result.stdout)
        return data if isinstance(data, dict) else {"candidate_error": True}
    except ValueError:
        return {"candidate_error": True}


def same_json(actual, expected):
    return json.dumps(actual, sort_keys=True, allow_nan=False) == json.dumps(
        expected, sort_keys=True, allow_nan=False
    )


def grade(task, workspace: Path, events: Path, image: str, *, execute=execute_python):
    started = time.monotonic()
    checks = []
    used_tools = any(
        e.get("category") == "tool" and e.get("scope_category") == "end"
        for line in events.read_text().splitlines()
        if line.strip()
        for e in [json.loads(line)]
    )
    checks.append({"name": "tool_use", "passed": used_tools or not task["tool_required"]})
    missing = [name for name in task["outputs"] if not (workspace / name).is_file()]
    checks.append({"name": "required_files", "passed": not missing})
    if not missing:
        if task["category"] in {"python", "repair"}:
            result = execute(workspace, task["tests"], image)
            actual = result.get("results")
            if task["family"] == "intervals":
                checks.append(
                    {"name": "input_unchanged", "passed": not any(result.get("mutated", [True]))}
                )
            checks.extend(
                {
                    "name": f"hidden_test_{i}",
                    "passed": isinstance(actual, list)
                    and len(actual) == len(task["expected"])
                    and same_json(actual[i], expected),
                }
                for i, expected in enumerate(task["expected"])
            )
        else:
            for name, expected in task["expected"].items():
                try:
                    actual = (workspace / name).read_text(encoding="utf-8")
                    if name.endswith(".json"):
                        passed = same_json(json.loads(actual), json.loads(expected))
                    elif name.endswith(".csv"):
                        passed = list(csv.reader(io.StringIO(actual))) == list(
                            csv.reader(io.StringIO(expected))
                        )
                    else:
                        passed = actual == expected
                except (ValueError, OSError, csv.Error):
                    passed = False
                checks.append({"name": name, "passed": passed})
    return {
        "passed": all(c["passed"] for c in checks),
        "checks": checks,
        "grading_seconds": time.monotonic() - started,
        "verifier": "artifact-v1",
    }
