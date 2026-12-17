#!/usr/bin/env bash
# Use the existing environment. Even a preview must not sync or install anything.
set -euo pipefail
cd "$(dirname "$0")/.."
python=.venv/bin/python
if [[ ! -x "$python" ]]; then
    python=python3
    if ! command -v "$python" >/dev/null; then
        echo 'Run bash scripts/setup_project.sh before cleanup.' >&2
        exit 1
    fi
fi
exec "$python" -B scripts/cleanup.py "$@"
