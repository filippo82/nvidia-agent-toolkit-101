import io
import json
import sys
from contextlib import redirect_stdout
from subprocess import CompletedProcess

import pytest

from agent_stack import access


@pytest.mark.parametrize(
    ("payload", "detail"),
    [
        (
            {"status": "failed", "error": {"message": "upstream provider returned HTTP 401"}},
            "upstream provider returned HTTP 401",
        ),
        (
            {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}},
            "max_output_tokens",
        ),
    ],
)
def test_smoke_reports_native_failure(config, monkeypatch, payload, detail):
    monkeypatch.setattr(access, "config", lambda: config.model_dump(mode="json"))
    monkeypatch.setattr(access, "wait_url", lambda _: None)
    replies = iter([json.dumps({"pid": 1}), "0"])
    monkeypatch.setattr(access, "sandbox_exec", lambda *args: next(replies))
    monkeypatch.setenv("HERMES_API_KEY", "test-local-api-password")
    monkeypatch.setattr(
        access.urllib.request,
        "urlopen",
        lambda request, *, timeout: io.BytesIO(json.dumps(payload).encode()),
    )
    with pytest.raises(RuntimeError, match=f"Hermes baseline did not complete.*{detail}"):
        access.smoke()


def test_smoke_trace_evidence_is_scoped_to_fresh_records(tmp_path, monkeypatch):
    trace = tmp_path / "events.jsonl"
    history = '{"name":"switchyard.routing.decision"}\ncorrupt historical record\n'
    current = '{"category_profile":{"annotated_request":{"model":"showcase/routed"}}}\n'
    trace.write_text(history + current)

    def run_probe(code, *args):
        monkeypatch.setattr(sys, "argv", ["probe", *args])
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            exec(code.replace("/sandbox/traces/atof", str(trace.parent)), {})
        return stdout.getvalue()

    monkeypatch.setattr(access, "sandbox_exec", run_probe)
    offset = str(len(history.encode()))
    assert access.smoke_trace_evidence(offset, "showcase/routed") == {
        "route_seen": True,
        "decision_seen": False,
        "invalid": 0,
    }
    trace.write_text(history + current + '{"name":"switchyard.routing.decision"}\ncorrupt\n')
    assert access.smoke_trace_evidence(offset, "showcase/routed") == {
        "route_seen": True,
        "decision_seen": True,
        "invalid": 1,
    }


DENIAL = (
    "[100.125] [sandbox] [OCSF ] [ocsf] NET:OPEN [MED] "
    "DENIED /usr/bin/curl(0) -> example.com:443 [reason:transparent_tcp_policy_denied]"
)


@pytest.mark.parametrize(
    ("logs", "since", "expected"),
    [
        (DENIAL, 100.0, True),
        (DENIAL, 101.0, False),
        (DENIAL.replace("DENIED", "ALLOWED"), 100.0, False),
        (DENIAL.replace("example.com", "other.example.com"), 100.0, False),
        (DENIAL.replace("/usr/bin/curl", "/usr/local/bin/python3.14"), 100.0, False),
        (DENIAL.replace("transparent_tcp_policy_denied", "connection_refused"), 100.0, False),
        ("curl: (7) Failed to connect to example.com", 100.0, False),
    ],
)
def test_network_denial_requires_fresh_matching_audit_event(logs, since, expected):
    assert access.network_denial_observed(logs, since) is expected


@pytest.mark.parametrize("returncode", [0, 7])
def test_failed_transport_alone_does_not_pass_network_check(monkeypatch, returncode):
    monkeypatch.setattr(access.time, "time", lambda: 100.0)
    monkeypatch.setattr(access.time, "sleep", lambda _: None)
    monkeypatch.setattr(
        access,
        "sandbox_exec",
        lambda _: json.dumps({"returncode": returncode, "output": "refused"}),
    )
    monkeypatch.setattr(access, "shell", lambda *args, **kwargs: CompletedProcess(args, 0, ""))
    with pytest.raises(RuntimeError):
        access.check_denied_network("toolkit-hermes")


def test_tcp_refusal_with_policy_audit_passes(monkeypatch):
    monkeypatch.setattr(access.time, "time", lambda: 100.0)
    monkeypatch.setattr(
        access, "sandbox_exec", lambda _: json.dumps({"returncode": 7, "output": "refused"})
    )
    monkeypatch.setattr(access, "shell", lambda *args, **kwargs: CompletedProcess(args, 0, DENIAL))
    assert "policy-denial evidence" in access.check_denied_network("toolkit-hermes")
