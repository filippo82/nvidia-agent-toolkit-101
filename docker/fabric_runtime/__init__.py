"""Publish only non-secret readiness evidence from Fabric's native API child."""

import json
import os
from pathlib import Path


def register(ctx):
    if not os.getenv("API_SERVER_KEY"):
        return
    from approval.gate import _YOLO_MODE_FROZEN
    from hermes_cli.config import load_config

    cfg = load_config()
    routes = cfg["gateway"]["platforms"]["api_server"]["model_routes"]
    state = {
        "pid": os.getpid(),
        "unsafe_approvals": _YOLO_MODE_FROZEN,
        "approval_model": cfg["auxiliary"]["approval"]["model"],
        "routes": {name: spec["model"] for name, spec in routes.items()},
        "relay_config": os.getenv("HERMES_NEMO_RELAY_PLUGINS_TOML"),
    }
    path = Path("/sandbox/traces/api-runtime.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state))
