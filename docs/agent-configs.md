# Deploying Hermes with NemoClaw Agent Configs

## Managed deployment

For step-by-step setup, start with [getting started](getting-started.md).

Install Git, uv, [a local engine](getting-started.md#what-you-need), and the verified [NemoClaw 0.1.0 CLI bundle](https://docs.nvidia.com/nemoclaw/v1/install).
Keep the bundle intact and put its bin directory on PATH. The v1 Agent Configs
workflow uses schema `nemoclaw.nvidia.com/v1alpha1`. The bundle supplies the
matching OpenShell 0.1.10 CLI, OpenTofu, providers and gateway image pins.
A standalone OpenShell installation is unnecessary. For Apple Silicon, start
Colima and [record the profile's Docker socket](first-run.md#choose-the-docker-socket)
in `nemoclaw.yaml`. The containerd image store is the tested choice.

## Read the Agent Config

Edit `nemoclaw.yaml` on the deployment host.
NemoClaw's **v1** workflow is packaged as CLI release **0.1.0**. That CLI
reads a `NemoClawConfig` document with API version `nemoclaw.nvidia.com/v1alpha1`.
Keep those fields in their respective files.

Start with the [complete native example](../nemoclaw.yaml.example). The CLI
copies this document and resolves three local values in `deployment.yaml`.
It retains every other field, including native policies and plugin settings.
Use this map when reviewing a plan.

| Section | What to check |
| --- | --- |
| `metadata` | Project name and stable deployment UID. Two workspaces need distinct identities |
| `spec.gateway` | Managed gateway, local Unix socket and gateway port |
| `spec.inferenceProviders.hosted` | OpenAI-compatible API format, endpoint and credential environment **name** |
| `spec.sandboxes.toolkit-hermes.image.ref` | The local agent's immutable repository digest |
| `spec.policies.restricted` and the sandbox’s `network.policyRef` | Filesystem limits, sandbox user and Landlock policy. NemoClaw supplies the provider's network grant |
| `harness` | Fabric Hermes adapter, API interface, turn budget, accounting observer, Relay and the path to the Switchyard file |
| `agent` | Name, toolsets and primary route. API aliases let evaluations choose a method per request |

The zero UUID requests a new identity on first configure. Later runs reuse
`.runtime/nemoclaw/PROJECT/uid`. Never copy another project's UID or state.
An explicit UUID must match the retained identity. With `docker.engine` set,
the preview shows the configured socket. If omitted, the preview uses
`unix:///var/run/docker.sock` as a placeholder and build performs
[engine discovery](reference.md#ports-and-environment). Build
replaces the zero digest with the verified local repository
digest. A user-supplied digest must match the local build.

The wrapper supports a managed local gateway, one sandbox, the `main` Hermes
agent, one referenced OpenAI-compatible inference provider and the two
evaluation aliases. Keep the readiness and accounting plugins enabled.
[Toolkit settings](configuration.md) supply the routing and pricing files
that the native harness loads. Change [sandbox access](policies.md) directly
in the Agent Config. To use alternate filenames, see [separate projects](configuration.md#separate-projects).

## Build and review

Put the provider key in the referenced environment variable or a single-line
assignment in `.env`. Fabric generates a new API credential for each start.

```sh
uv run agent-stack doctor
uv run agent-stack build
uv run agent-stack plan
```

Configure writes a non-deployable preview with a placeholder digest. Build resolves
the agent digest and writes the actual `deployment.yaml` in
`.runtime/nemoclaw/PROJECT/`. Inspect it alongside the plan. This private directory
also holds the stable UID, generated settings, build record, active runtime ID
and NemoClaw's retained state. A missing image digest requires an engine that keeps
repository digests for local builds. No registry push is needed.

The agent derives from the official NemoClaw Hermes image. The official release
contains Hermes 0.22.7. The local build installs the checked Hermes 1.0.4 archive,
its locked Python dependencies, Switchyard 0.4.0 and the project's readiness and
accounting plugins. Keep the archive checksum and full commit in sync when
upgrading. The pinned Fabric adapter and catalog stay in place. The OpenShell
gateway, runtime, supervisor and nginx use official images. Gym and the restricted
artifact verifier build locally. There is no access service in this deployment.

## Run and evaluate

```sh
uv run agent-stack up --web
uv run agent-stack status
```

NemoClaw plans again before apply. The wrapper refuses replacement or deletion
during ordinary startup. First plans may defer image and gateway checks until
apply. Readiness checks the native aliases, approval model and bypass flag,
Switchyard validation, accounting plugin, live work and API PID. Readiness
does not call a model. Use `uv run agent-stack connect` for a separate native
Hermes classic terminal session. Close it before evaluating.

These commands consume hosted inference quota with the example provider.

```sh
uv run agent-stack eval --smoke
uv run agent-stack eval
```

The [evaluation guide](evaluation.md) covers campaign modes. The host forwards
the Fabric API through the bundled OpenShell client for the command's lifetime.
Gym runs with container networking disabled. Its compatibility bridge exchanges
one buffered request at a time with the host through a temporary directory. The
host attaches the per-start credential and keeps it out of the Gym container.
The host uses the same gateway and workspace for fixtures, trace snapshots,
and independent artifact grading. A timeout may leave work active. Stop, inspect
the native agent and wait for confirmed idle before retrying. Never replay an
unresolved dispatched campaign attempt.

## Persistence and recovery

`uv run agent-stack down` stops the local viewer and the idle workload through
OpenShell. It retains the managed gateway, sandbox files and reports. Use
`uv run agent-stack up` with the same settings to restart. For native diagnostics
use `nemoclaw osh --state-dir .runtime/nemoclaw/PROJECT/state -- sandbox list`
with the actual project name. Avoid running a second lifecycle operation in that
workspace while an evaluation or terminal is active.

For an incompatible change, retain the old configuration, bundle, image IDs,
deployment directory and private artifacts. Prefer a separate project and
validate it first. Restore selected user files through native OpenShell
operations. Switching Git revisions cannot restore deleted state.

The explicit `destroy --confirm DEPLOYMENT_UID` command requires the applied
configuration and a running, idle workload. By default it plans removal, downloads
`/sandbox` to a new private backup folder, and checks regular files against
remote SHA-256 hashes. Changed, missing or unreadable files stop teardown.
For disposable workloads, [`--skip-backup`](cleanup.md#retire-the-workload)
omits the download and checksum checks. A file export cannot guarantee a transactionally consistent live
database or restore gateway credentials. Make a separate consistent backup of
important databases before destruction. Review [NemoClaw retention](https://docs.nvidia.com/nemoclaw/v1/usage)
for remaining gateway storage and networks. Preserve the state directory.

## Podman assessment

The [managed Podman gateway](https://docs.nvidia.com/nemoclaw/v1/usage#using-a-managed-podman-gateway)
is an [experimental target](podman.md) for hosted inference on Linux. Set
the key under `spec.gateway.target` to `podman`, use a separate project, and start a local
rootless Podman 5+ API service with pasta networking. Set `engine` under `podman` to `unix:///run/user/UID/podman/podman.sock`, replacing UID with the output of `id -u`. A private IPv4 address is required
on the default-route interface. The Docker and Podman image stores are separate.

Before relying on this path, verify local named build contexts and digest
retention, rootless UID and volume permissions, cgroup limits, verifier
network isolation, API forwarding, policy evidence, both Gym verification
paths, stop/start and unchanged apply. No Linux Podman end-to-end test has
been recorded. macOS Podman Machine is outside this native target. Docker
with Colima remains the tested local path.
