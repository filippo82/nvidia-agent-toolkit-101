import http.client
import json
import threading
import urllib.error
import urllib.request
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from agent_stack import evaluation
from agent_stack.evaluation import bridge_handler


@pytest.mark.parametrize("message_id", [None, "msg_native"])
def test_bridge_supplies_auth_and_preserves_tool_pairs(tmp_path, message_id):
    received = {}
    result = {
        "status": "completed",
        "usage": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
        "output": [
            {"type": "function_call", "call_id": "1", "name": "terminal", "arguments": "{}"},
            {"type": "function_call_output", "call_id": "1", "output": "12"},
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "12"}],
            },
        ],
    }
    if message_id:
        result["output"][-1]["id"] = message_id

    class Upstream(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            received["auth"] = self.headers.get("Authorization")
            received["session"] = self.headers.get("X-Hermes-Session-Key")
            received["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            payload = json.dumps(result).encode()
            self.send_response(200)
            self.send_header("X-Hermes-Session-Id", "native-session-1")
            self.end_headers()
            self.wfile.write(payload)

    upstream = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
    handler = bridge_handler(
        f"http://127.0.0.1:{upstream.server_port}", "test-key", "baseline", "session-1", tmp_path, 5
    )
    bridge = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    for server in (upstream, bridge):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        request = urllib.request.Request(
            f"http://127.0.0.1:{bridge.server_port}/v1/responses",
            data=json.dumps({"model": "baseline", "input": "task"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request) as response:
            actual = json.load(response)
        assert actual["output"][:2] == result["output"][:2]
        assert actual["output"][-1] == {
            **result["output"][-1],
            "id": message_id or "msg_session-1_2",
        }
        assert actual["usage"] is None
        assert actual["tools"] == []
        assert actual["tool_choice"] == "auto"
        assert json.loads((tmp_path / "hermes-response.json").read_text()) == result
        assert received["auth"] == "Bearer test-key"
        assert received["session"] == "session-1"
        assert received["body"]["model"] == "baseline"
        record = json.loads((tmp_path / "requests.jsonl").read_text())
        assert record["session_id"] == "native-session-1"
        assert record["session_key"] == "session-1"
        assert "test-key" not in (tmp_path / "requests.jsonl").read_text()
    finally:
        for server in (bridge, upstream):
            server.shutdown()
            server.server_close()


@pytest.mark.parametrize(
    ("outcome", "status", "error_kind"),
    [
        (TimeoutError("private-credential"), 504, "timeout"),
        (urllib.error.URLError(TimeoutError("private-credential")), 504, "timeout"),
        (urllib.error.URLError(ConnectionRefusedError("private-credential")), 502, "transport"),
        (urllib.error.HTTPError("http://unused", 401, "private-credential", {}, None), 401, "http"),
        (b"not JSON", 502, "invalid_response"),
        (b"[]", 502, "invalid_response"),
    ],
)
def test_bridge_records_distinct_failures(tmp_path, monkeypatch, outcome, status, error_kind):
    def upstream(*args, **kwargs):
        if isinstance(outcome, Exception):
            raise outcome
        return nullcontext(SimpleNamespace(status=200, headers={}, read=lambda: outcome))

    monkeypatch.setattr(evaluation.urllib.request, "urlopen", upstream)
    handler = bridge_handler(
        "http://unused", "private-credential", "baseline", "session", tmp_path, 5
    )
    bridge = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=bridge.serve_forever, daemon=True).start()
    connection = http.client.HTTPConnection("127.0.0.1", bridge.server_port, timeout=5)
    try:
        connection.request(
            "POST", "/v1/responses", json.dumps({"model": "baseline", "input": "task"})
        )
        response = connection.getresponse()
        assert response.status == status
        body = json.loads(response.read())
        assert "private-credential" not in json.dumps(body)
        record = json.loads((tmp_path / "requests.jsonl").read_text())
        assert record["error_kind"] == error_kind
        assert "private-credential" not in json.dumps(record)
        if error_kind == "timeout":
            assert record["remote_may_be_running"] is True
            assert "remote work may still be running" in body["error"]
        if isinstance(outcome, bytes):
            assert (tmp_path / "hermes-response.json").read_bytes() == outcome
    finally:
        connection.close()
        bridge.shutdown()
        bridge.server_close()
