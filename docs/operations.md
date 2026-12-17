# Operations and recovery

These instructions use the default project `agent-toolkit-101` and
sandbox `toolkit-hermes`. Use the original checkout, project, account and engine
socket. If you changed the names, substitute them below.

![Build, deploy, pause and resume on the same engine](assets/lifecycle.svg)

## Routine operation

Run these commands from the project directory on the deployment host. For remote
use, [reattach to tmux](remote.md#keep-the-session-alive) first.
For Docker, compare the endpoint in `docker context ls` with the
[socket in your Agent Config](first-run.md#choose-the-docker-socket).
For direct Docker commands, replace `colima-toolkit` below with the matching
context, such as `desktop-linux` or `default`.

```sh
docker context ls
docker --context colima-toolkit version --format '{{.Server.Version}}'
nemoclaw --version
uv run agent-stack status
```

For Podman, replace the two Docker commands above with the
[user socket checks](podman.md#enable-the-user-socket). Confirm the same
rootless user and engine path before starting. Use the same NemoClaw and
`agent-stack` commands on either engine.

If the sandbox is stopped, run `uv run agent-stack up --web` and check status
again. On a fresh checkout follow [first deployment](first-run.md) first.
To see the native inventory even if readiness fails, use the same state folder
that the CLI manages.

```sh
STATE=.runtime/nemoclaw/agent-toolkit-101/state
nemoclaw osh --state-dir "$STATE" -- sandbox list
```

Use `uv run agent-stack web` for reports and documentation alone.
To pause, exit the terminal agent and finish outstanding jobs, then run
`uv run agent-stack down`. This stops the viewer and checks the workload is idle
before stopping it. A failed stop can leave the viewer off and the agent running.
Check native state before stopping the Docker VM. The managed gateway,
sandbox storage, credentials and reports are retained across normal shutdown.

## Change configuration and recreate

1. Record the current Git revision, Docker context, project,
   bundle and build record. Preserve the current configuration and export
   important files before changing pins or settings.
2. For a fresh experiment, [create a separate project](configuration.md#separate-projects)
   with a new name and distinct ports.
   If you stopped the project with `down`, restart it on the original build
   before planning any in-place changes. A stopped deployment requires its
   matching build and configuration to resume. Planning while stopped can
   propose replacement. Run `up` with the original files to resume before
   editing them.
3. Edit the source configuration and run `configure`. Skip `build` for [policy-only changes](policies.md). Rebuild after editing image inputs such as Switchyard routes, model rates or build pins. Run `plan` and review the actions. A
   different digest can require replacement even for a pricing change.
   Startup refuses deletion or replacement. Keep the original deployment and
   validate the separate project first.
4. For an allowed update, run `up --web` and `status`, then smoke only when
   ready to consume provider quota. Confirm the new run's identity, rates and
   route evidence. Never delete a fingerprint, UID or state directory to bypass
   a mismatch.

For a key rotation, update the original credential source and check for an
exported environment variable overriding the file. Run `doctor` and inspect
the plan. A successful presence check does not prove that the existing gateway
uses the new credential. Verify access with a deliberate live smoke before
retiring an old valid key, or use a separately validated project. Revoke a
compromised key immediately through its provider.

## Backup and recovery limits

First let all work finish. With the original deployment running, check
`uv run agent-stack status` for idle. Export to a fresh private directory
on the deployment host. In a remote session the destination is on the server.

```sh
(
  set -eu
  umask 077
  mkdir -p artifacts/backups
  backup=$(mktemp -d "$PWD/artifacts/backups/manual.XXXXXX")
  echo "$backup"
  nemoclaw osh --state-dir .runtime/nemoclaw/agent-toolkit-101/state -- sandbox download toolkit-hermes /sandbox "$backup"
  du -sh "$backup"
)
```

Check the download exit status and inspect the **printed directory**.
Before relying on an export, compare checksums for the files you care about.
For the [Hermes exercise](hermes.md), for example, compare the first column
of these two outputs. Set `BACKUP` to the printed path first.

```sh
BACKUP=/replace/with/the/printed/directory
nemoclaw osh --state-dir .runtime/nemoclaw/agent-toolkit-101/state -- sandbox exec -n toolkit-hermes -- sha256sum /sandbox/hello-toolkit.txt
find "$BACKUP" -name hello-toolkit.txt -type f -exec shasum -a 256 {} +
```

On Ubuntu use `sha256sum` in place of `shasum -a 256` if needed.
If a file is missing, changing or unreadable, stop. Keep the original deployment
and resolve the discrepancy. Store an encrypted copy outside the deployment host
with your original settings, state, reports and image identities. Obtain a
consistent application-specific backup for databases. A live file export
cannot guarantee consistency or restore gateway credentials.

To recover a user file, start a separate validated project. Use the new
project's state directory and `sandbox upload --help` through `nemoclaw osh`.
Upload selected files to unused paths, verify their contents and permissions,
then reconnect. Do not overwrite Fabric state with an old sandbox tree.

### Explicit removal

Follow the [teardown guide](cleanup.md#reset) for the full procedure.
The cleanup helper also stops the dashboard after successful destruction.
The direct command below leaves the dashboard running.

This is an irreversible workload operation. It is unnecessary for routine
shutdown. Verify backups of any data you need before retiring the deployment.
The original configuration, images and an idle running workload
must still be available. Read the deployment UID from the intended project
and compare it with `metadata.uid` in `deployment.yaml`.

```sh
cat .runtime/nemoclaw/agent-toolkit-101/uid
```

The removal command is `uv run agent-stack destroy --confirm DEPLOYMENT_UID`.
Replace the final argument manually with that exact UID. It plans removal,
downloads a private export and compares regular-file SHA-256 hashes
before requesting destruction. Missing or changed files block it. Persistent
storage can remain. See [NemoClaw retention](https://docs.nvidia.com/nemoclaw/v1/usage).
The destructive command has not been tested end to end.

For a disposable sandbox, `uv run agent-stack destroy --confirm DEPLOYMENT_UID --skip-backup`
permanently discards the workload without creating or verifying a new export.
It still requires the same applied configuration and a running, idle sandbox.
See [the cleanup helper](cleanup.md#retire-the-workload) for a preview and
automatic dashboard shutdown.

## Credentials and artifacts

Keep `.env` restricted to its owner and keys out of source, screenshots, shell
arguments, images and logs. The API credential is generated by Fabric on each
start. The host uses it for loopback requests. Gym has no direct network
or credential mount on this path.

Treat `.runtime/`, `artifacts/`, traces, exports and backups as private.
Reports can contain prompts and outputs even when usage records omit them.
The viewer exposes published summaries and selected traces to local clients.
Keep it on loopback. Never serve the checkout with a general file server.
See [what the docs build includes](documentation.md).

## Interrupted runs

A timeout or lost SSH session leaves the outcome uncertain. A second run can
reset the first run's workspace.

1. Reattach to the job and check whether it is active. Wait for a running
   command. The CLI serializes operations on a project, so `status` may wait
   for its lock. Avoid another evaluation, reset or approval while investigating.
2. Inspect `manifest.json` and the affected case's `requests.jsonl`,
   `capture.json` and Gym logs privately. A `remote_may_be_running` flag
   means the requester could not confirm completion.
3. Check the native sandbox list above. A running container alone says nothing
   about active work. After the command exits, use `uv run agent-stack status`
   to check the native work query and process identity. If work remains busy
   or unknown, wait and inspect the original terminal for a pending approval.
   If status cannot establish idle, preserve evidence and keep the project
   out of use until you resolve the cause.
4. After confirming idle, follow [campaign recovery](evaluation.md) only for
   eligible attempts. An unresolved dispatched case remains ineligible even
   after a restart. Start a new run after diagnosis if the old one cannot resume.
   Keep failed attempts and their spend.

## Troubleshooting

| Symptom | Check and recovery |
| --- | --- |
| `docs` fails before setup | Check for `zensical.toml` in the current directory. Run `uv sync --locked` with the development group. Try `docs --port 9091` for a port conflict. |
| Docker daemon unavailable | Start the intended engine. [Compare the context endpoint with the YAML socket](first-run.md#choose-the-docker-socket). An explicit `engine` overrides shell discovery. Keep the original socket for an existing deployment. |
| Permission denied on Ubuntu | Run `id -nG` in a fresh login. Follow [Docker group setup](ubuntu.md#install-docker-on-a-fresh-host) only on a trusted host. |
| Local agent has no repository digest | Check `docker info --format '{{json .DriverStatus}}'`. Use a fresh Docker 29+ engine with the [containerd image store](https://docs.docker.com/engine/storage/containerd/). Switching stores can hide existing data. Keep the old engine and build in a separate project. |
| Docker cannot find Buildx | Run `docker buildx version`. For Homebrew and Colima, follow [Fix Buildx discovery](mac.md#fix-buildx-discovery). On Ubuntu, check that [docker-buildx-plugin](ubuntu.md#install-docker-on-a-fresh-host) is installed. |
| Missing build context | Run from the checkout and check directory sharing on macOS. Allow registry and source downloads. |
| Wrong bundle or missing provider | Check `type -a nemoclaw`, restore the [complete pinned archive](install.md#install-nemoclaw) and recheck PATH. |
| `doctor` reports a missing key | Check the variable name and nonempty assignment in the checkout's `.env`. Do not print its value. |
| Port already in use | Inspect `docker ps` and `lsof -nP -iTCP:8090 -sTCP:LISTEN` on Mac or `ss -ltn` on Ubuntu. Resolve the conflicting viewer or use an alternate local SSH port. |
| Deployment inputs changed | Return to the original socket and settings or rebuild and review the plan. Keep both the state directory and original backup. |
| Gateway or Fabric check deferred | Normal on a first plan. Inspect the apply result, then run `status`. If apply failed, inspect native state before retrying. |
| HTTP 401, 403, 404 or 429 | Verify account access, endpoint, both real model IDs and provider quota. For 429 wait for provider capacity. Check [current limitations](status.md#known-limitations). |
| No reports or incomplete costs | Select the correct saved ID, check `artifacts/index.json` and review [accounting gaps](evaluation.md#cost-accounting). A smoke test alone creates no report. |
| Evaluation stalled or timed out | Follow [interrupted runs](#interrupted-runs) before any retry. |

## Dependency upgrades

Keep the compatible bundle and pin set together. Follow the
[upgrade checklist](development.md#upgrade-a-dependency) and compare evidence
against [recorded validation](status.md) before changing an existing deployment.
