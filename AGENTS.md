# Repository guidance

This is a learning showcase of OpenShell + Hermes + embedded Relay/Switchyard,
with hosted inference, Gym evaluation, and an offline report viewer.

## Find context

- Start with [README](README.md) for reader navigation.
- Use [architecture](docs/architecture.md) for boundaries and source responsibilities.
- Use [configuration](docs/configuration.md) and [operations](docs/operations.md)
  for runtime changes, credentials, persistence, fingerprints and recovery.
- Use [evaluation](docs/evaluation.md) for grading and accounting contracts.
- Use [development](docs/development.md) for issue/upgrade workflows and checks.
- Use [status](docs/status.md) for current evidence and the
  [changelog](docs/changelog.md) for release notes.

Read the guides relevant to the task; a full documentation read is not required
for every edit. Preserve unrelated work and keep changes scoped to the request.

## Preserve project contracts

- Hermes owns the agent loop/tools; OpenShell owns sandbox lifecycle/policy.
  Relay and Switchyard run inside Hermes, not as extra services.
- Pin Hermes/Gym by full commit and other components by exact version. Respect
  Hermes's committed dependency lockfile; do not force a Relay override.
- Prefer supported config/upstream changes. Do not silently patch pinned upstream
  sources or remove the native tool-callback guard to obtain more telemetry.
- Preserve native smart approvals, deployment fingerprint checks, historical
  artifacts and original responses. Missing usage is unknown, never free.
- Keep real keys out of source, images, logs and command arguments. Artifacts and
  backups can contain private content even when their usage ledger is redacted.
- Grade artifacts independently; retain failed-task spend. Version task/grader
  contract changes and preserve report compatibility.
- Treat timeouts as uncertain remote work. Avoid overlapping evaluations or
  workspace resets; follow native recovery before a new attempt.

## Validate and hand off

Setup is `uv sync --locked`. Relevant offline checks are:

```sh
uv run python scripts/check_docs.py
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run pre-commit run --all-files
```

Scale checks to the change as described in the development guide. Live inference,
recreation and publication follow the user's authorized scope; ordinary code/docs
work does not imply those actions. Existing session authorization still applies.
Before destructive recreation, preserve and verify the needed sandbox state.
Distinguish offline tests from native/live evidence and name material untested work.
Update affected guides/status when behavior or validation evidence changes.
