#!/usr/bin/env bash
set -euo pipefail
if (( $# )); then
    echo 'Usage: bash scripts/verify_deployment.sh'
    echo 'Check readiness and print the base and effective policy for the default config files.'
    [[ $# == 1 && ( $1 == --help || $1 == -h ) ]] && exit 0
    exit 2
fi
cd "$(dirname "$0")/.."
uv run --locked agent-stack status
uv run --locked python - <<'PY'
import subprocess
from pathlib import Path

from agent_stack.config import load, runtime_dir
from agent_stack.nemoclaw import osh

root = Path.cwd()
cfg = load(root / "nemoclaw.yaml")
out = runtime_dir(root, cfg)
if (out / "stopped").exists():
    raise SystemExit("Start the sandbox with uv run agent-stack up --web and retry.")
for mode in ("--base", "--full"):
    print(f"Loaded OpenShell policy {mode}", flush=True)
    subprocess.run([*osh(out), "policy", "get", cfg.hermes.sandbox_name, mode], check=True)
PY
