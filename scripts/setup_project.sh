#!/usr/bin/env bash
set -euo pipefail
if (( $# )); then
    echo 'Usage: bash scripts/setup_project.sh'
    [[ $# == 1 && ( $1 == --help || $1 == -h ) ]] && exit 0
    exit 2
fi
cd "$(dirname "$0")/.."
command -v uv >/dev/null || { echo 'Install uv first. See docs/getting-started.md.' >&2; exit 1; }
uv sync --locked
uv run --locked python --version
uv run --locked agent-stack --help
