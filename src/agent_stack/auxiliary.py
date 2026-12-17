"""Reconcile the native Hermes auxiliary-hook ledger with outer ATOF attempts."""

import json
from pathlib import Path


def reconcile(trace, path: Path, prices, sessions, capture, *, required=False):
    from agent_stack.report import price_usage, usage_known

    gaps = trace["gaps"]
    if not required and not path.exists():
        return False
    if not capture.get("ready") or not capture.get("boot_id"):
        gaps.append("auxiliary_capture_not_ready")
    if not capture.get("settled"):
        gaps.append("auxiliary_capture_not_settled")
    if not sessions:
        gaps.append("auxiliary_session_identity_missing")
    rows = []
    try:
        for line in path.read_text().splitlines():
            try:
                row = json.loads(line)
                if not isinstance(row, dict) or row.get("schema_version") != 1:
                    raise ValueError("Unsupported ledger event")
                if row.get("event") not in {"ready", "start", "end", "approval", "session_end"}:
                    raise ValueError("Unsupported ledger event")
                if row.get("event") == "ready":
                    continue
                if any(not isinstance(row.get(k), str) for k in ("session_id", "turn_id")):
                    raise ValueError("Invalid ledger identity")
                if not row["session_id"] or not row["turn_id"]:
                    gaps.append("auxiliary_session_identity_missing")
                    continue
                if row.get("usage") is not None and not isinstance(row["usage"], dict):
                    raise ValueError("Invalid ledger usage")
                if any(
                    row.get(k) is not None and not isinstance(row[k], str)
                    for k in ("model", "response_model", "aux_task", "api_request_id")
                ):
                    raise ValueError("Invalid ledger model/request identity")
                if row.get("boot_id") != capture.get("boot_id"):
                    gaps.append("auxiliary_capture_identity_mismatch")
                    continue
                if row.get("session_id") in sessions:
                    rows.append(row)
            except ValueError:
                gaps.append("invalid_auxiliary_event")
    except OSError:
        gaps.append("missing_auxiliary_ledger")

    attempts, approvals, ends = {}, {}, {}
    for row in rows:
        turn = (row.get("session_id"), row.get("turn_id"))
        event = row.get("event")
        if not all(turn):
            gaps.append("auxiliary_turn_identity_missing")
        if event == "approval":
            approvals[turn] = approvals.get(turn, 0) + 1
        elif event == "session_end":
            if turn in ends and ends[turn] != row:
                gaps.append("conflicting_auxiliary_event")
            ends[turn] = row
            if row.get("writer_errors") != 0:
                gaps.append("auxiliary_capture_write_error")
        elif event in {"start", "end"}:
            key = (row.get("api_request_id"), row.get("retry_count"))
            if not key[0] or type(key[1]) is not int or key[1] < 0:
                gaps.append("auxiliary_attempt_identity_missing")
                continue
            pair = attempts.setdefault(key, {})
            if event in pair and pair[event] != row:
                gaps.append("conflicting_auxiliary_event")
            pair[event] = row

    for session in sessions:
        if not any(turn[0] == session for turn in ends):
            gaps.append("auxiliary_completion_missing")
    for turn, end in ends.items():
        scoped = [
            p
            for p in attempts.values()
            if any((r.get("session_id"), r.get("turn_id")) == turn for r in p.values())
        ]
        if (
            end.get("started") != sum("start" in p for p in scoped)
            or end.get("finished") != sum("end" in p for p in scoped)
            or end.get("approvals") != approvals.get(turn, 0)
        ):
            gaps.append("auxiliary_capture_count_mismatch")

    approval_ids = {}
    for key, pair in attempts.items():
        row = pair.get("end") or pair.get("start")
        turn = (row.get("session_id"), row.get("turn_id"))
        if turn not in ends:
            gaps.append("auxiliary_completion_missing")
        if set(pair) != {"start", "end"}:
            gaps.append("unfinished_auxiliary_call")
        if (
            pair.get("start")
            and pair.get("end")
            and any(
                pair["start"].get(k) != pair["end"].get(k)
                for k in ("session_id", "turn_id", "aux_task", "model")
            )
        ):
            gaps.append("conflicting_auxiliary_event")
        role = "auxiliary:" + str(row.get("aux_task") or "unknown")
        if role == "auxiliary:approval":
            approval_ids.setdefault(turn, set()).add(key[0])
        model = row.get("response_model") or row.get("model")
        usage = row.get("usage") or {}
        amount, source = price_usage(usage, model, prices)
        if "end" not in pair:
            amount, source = None, "missing_usage"
        existing = [c for c in trace["calls"] if (c.get("request_id"), c.get("retry_count")) == key]
        if existing:
            call = existing[0]
            if len(existing) != 1 or call["role"] != role or call["model"] != model:
                gaps.append("conflicting_auxiliary_attempt")
            elif call["cost_usd"] is None and amount is not None:
                call.update(usage=usage, cost_usd=amount, cost_source=source)
            elif amount is not None and call["cost_usd"] is not None:
                # Compare billable buckets rather than exporter-specific usage shapes.
                if abs(call["cost_usd"] - amount) > 1e-12:
                    gaps.append("conflicting_auxiliary_usage")
        else:
            trace["calls"].append(
                {
                    "id": f"aux:{key[0]}:{key[1]}",
                    "request_id": key[0],
                    "retry_count": key[1],
                    "model": model,
                    "role": role,
                    "usage": usage,
                    "cost_usd": amount,
                    "cost_source": source,
                    "outcome": row.get("outcome", "unknown"),
                }
            )
    for turn, count in approvals.items():
        if len(approval_ids.get(turn, set())) != count:
            gaps.append("unreconciled_approval_usage")

    if not trace.get("ambiguous_failed_call_ids") and all(
        any(c["id"] == parent and usage_known(c["usage"]) for c in trace["calls"])
        for parent in trace.get("failed_call_ids", [])
    ):
        gaps[:] = [g for g in gaps if g != "failed_upstream_calls_may_have_unreported_usage"]

    # Rebuild pricing gaps after merging: a ledger may have filled an ATOF gap.
    gaps[:] = [
        g
        for g in gaps
        if not g.startswith(("missing_usage:", "missing_price:", "missing_cache_price:"))
    ]
    for call in trace["calls"]:
        if call["cost_usd"] is None:
            gaps.append(f"{call['cost_source']}:{call['model']}")
    trace["known_cost_usd"] = sum(
        c["cost_usd"] for c in trace["calls"] if c["cost_usd"] is not None
    )
    trace["gaps"] = sorted(set(gaps))
    trace["complete"] = not trace["gaps"]
    trace["cost_usd"] = trace["known_cost_usd"] if trace["complete"] else None
    return bool(approval_ids) and "unreconciled_approval_usage" not in gaps
