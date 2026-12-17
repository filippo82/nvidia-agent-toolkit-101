import contextlib
import io
import json
import pathlib
import sys
import time

import pytest

from agent_stack import access


@pytest.mark.parametrize("terminal", [True, False])
def test_snapshot_waits_for_matching_session_and_exports_both_traces(
    tmp_path, monkeypatch, terminal
):
    sandbox = tmp_path / "sandbox"
    source = sandbox / "traces/atof/events.jsonl"
    source.parent.mkdir(parents=True)
    source.write_text("old\nnew\n")
    aux = sandbox / "traces/auxiliary-usage.jsonl"
    foreign = {
        "schema_version": 1,
        "boot_id": "boot",
        "event": "session_end",
        "session_id": "foreign",
    }
    target = {**foreign, "session_id": "target"}
    aux.write_text(json.dumps(foreign) + "\n" + (json.dumps(target) + "\n" if terminal else ""))
    case = tmp_path / "artifacts/run/baseline/task"
    case.mkdir(parents=True)
    (case / "requests.jsonl").write_text(json.dumps({"session_id": "target"}))
    original_path = pathlib.Path

    def mapped(value):
        p = original_path(value)
        return sandbox / p.relative_to("/sandbox") if p.is_relative_to("/sandbox") else p

    def remote(code, *args):
        monkeypatch.setattr(sys, "argv", ["-c", *args])
        with contextlib.redirect_stdout(io.StringIO()) as output:
            exec(code, {})
        return output.getvalue()

    ticks = iter(i * 0.5 for i in range(100))
    monkeypatch.setattr(time, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(time, "sleep", lambda _: None)
    monkeypatch.setattr(pathlib, "Path", mapped)
    monkeypatch.setattr(access, "ROOT", tmp_path)
    monkeypatch.setattr(access, "sandbox_exec", remote)
    monkeypatch.setattr(access, "config", lambda: {"hermes": {"sandbox_name": "test"}})
    downloads = []
    monkeypatch.setattr(access, "shell", lambda *args: downloads.append(args))
    access.snapshot(case, 4, {"capture": {"ready": True, "boot_id": "boot"}, "auxiliary_offset": 0})
    capture = json.loads((case / "capture.json").read_text())
    assert capture["settled"] is terminal
    assert (sandbox / "export/events.jsonl").read_text() == "new\n"
    assert (sandbox / "export/auxiliary-usage.jsonl").read_text() == aux.read_text()
    assert len(downloads) == 3
