"""Observe native hooks without entering Relay or changing approval decisions."""

import json
import logging
import os
import threading
import time
import uuid
from collections import defaultdict
from pathlib import Path

logger = logging.getLogger(__name__)


def turn_identity():
    from agent.relay_runtime import current_turn

    turn = current_turn()
    if turn is None:
        return {}
    return {
        "session_id": str(turn.lease.session_id),
        "turn_id": str(turn.turn_id),
        "task_id": str(turn.task_id),
    }


class Recorder:
    def __init__(self, path, identity=turn_identity):
        self.path = Path(path)
        self.identity = identity
        self.boot_id = uuid.uuid4().hex
        self.lock = threading.RLock()
        self.errors = 0
        self.turns = defaultdict(lambda: {"started": 0, "finished": 0, "approvals": 0})
        self.emit("ready", pid=os.getpid(), turn_status=True)

    def emit(self, event, **fields):
        with self.lock:
            row = {
                "schema_version": 1,
                "boot_id": self.boot_id,
                "event": event,
                "timestamp": time.time(),
                **fields,
            }
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                # One process, multiple hook workers. Serialize complete lines and close
                # before returning; no asynchronous exporter or background queue.
                with self.path.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(row, allow_nan=False) + "\n")
            except Exception:
                self.errors += 1
                logger.warning("stack-accounting ledger write failed")

    def observe(self, event, **payload):
        try:
            self._observe(event, payload)
        except Exception:
            # Observability cannot grant, deny or prevent a provider request.
            with self.lock:
                self.errors += 1
            logger.warning("stack-accounting hook capture failed")

    def _observe(self, event, payload):
        ident = self.identity()
        for field in ("session_id", "turn_id", "task_id"):
            if payload.get(field):
                ident[field] = str(payload[field])
        key = (ident.get("session_id", ""), ident.get("turn_id", ""))
        with self.lock:
            state = self.turns[key]
            if event == "approval":
                if payload.get("surface") != "smart":
                    return
                state["approvals"] += 1
                self.emit(event, **ident)
                return
            if event == "session_end":
                reason = str(payload.get("turn_exit_reason") or "")
                if payload.get("interrupted"):
                    exit_kind = "interrupted"
                elif payload.get("failed"):
                    exit_kind = "failed"
                elif reason.startswith(("budget_exhausted", "max_iterations_reached(")):
                    exit_kind = "budget_exhausted"
                elif payload.get("completed"):
                    exit_kind = "completed"
                else:
                    exit_kind = "incomplete"
                self.emit(event, **ident, **state, writer_errors=self.errors, exit_kind=exit_kind)
                self.turns.pop(key, None)
                return
            state["started" if event == "start" else "finished"] += 1
            fields = {
                name: payload.get(name)
                for name in (
                    "api_request_id",
                    "retry_count",
                    "aux_task",
                    "model",
                    "response_model",
                    "provider",
                    "api_mode",
                    "streaming",
                    "started_at",
                    "ended_at",
                    "error_type",
                )
            }
            if event == "end":
                usage = payload.get("usage")
                # Explicit allowlist: never persist messages, command text or error bodies.
                fields["usage"] = (
                    {
                        k: v
                        for k, v in (usage or {}).items()
                        if k
                        in {
                            "input_tokens",
                            "prompt_tokens",
                            "output_tokens",
                            "completion_tokens",
                            "cache_read_tokens",
                            "cached_input_tokens",
                            "uncached_input_tokens",
                            "cache_write_tokens",
                            "cache_creation_input_tokens",
                            "total_tokens",
                            "cost_usd",
                        }
                    }
                    if isinstance(usage, dict)
                    else None
                )
                fields["outcome"] = "error" if payload.get("error_type") else "ok"
            self.emit(event, **ident, **fields)


def register(ctx):
    recorder = Recorder("/sandbox/traces/auxiliary-usage.jsonl")
    for hook, event in (
        ("pre_auxiliary_call", "start"),
        ("post_auxiliary_call", "end"),
        ("pre_approval_request", "approval"),
        ("on_session_end", "session_end"),
    ):
        ctx.register_hook(hook, lambda _event=event, **kw: recorder.observe(_event, **kw))
