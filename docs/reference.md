# Commands, ports and versions

Run `uv run agent-stack` followed by the command below, from the checkout.
On a remote deployment, use the SSH session. `--config` goes **before** the
command. Its parent directory is the project root and must contain the source,
Docker recipes, docs and web files. Keep alternative YAML files in that root.

```sh
uv run agent-stack --help
uv run agent-stack eval --help
uv run agent-stack --config nemoclaw.local.yaml --toolkit toolkit.local.yaml configure
```

The defaults are `--config nemoclaw.yaml` and a sibling `toolkit.yaml`.
The third example uses [alternative files](configuration.md#separate-projects).
Repeat both options on every command for that project.

## Setup scripts

Run helpers from the checkout, or give Bash the absolute script path. For
Python, use `uv run --directory PATH_TO_CHECKOUT python scripts/init_config.py`
from outside the checkout. Add `--help` to any helper for its options.

| Helper | Contract |
| --- | --- |
| [preflight_checks.sh](../scripts/preflight_checks.sh) | Read-only checks before Python setup. Docker is preferred. Without arguments, Linux hosts with only Podman use Podman. Specify `--engine docker` or `--engine podman` for reproducible automation. Use `--context NAME` for Docker or `--socket unix:///PATH` for either engine. `--engine-only` skips host tools, ports and external HTTPS checks. |
| [setup_project.sh](../scripts/setup_project.sh) | Sync the locked Python environment and check the CLI. Rerun after updating the checkout. |
| [install_nemoclaw.sh](../scripts/install_nemoclaw.sh) | Download the pinned public release anonymously and verify both attestations locally with GitHub CLI. Refuses to overwrite an existing directory. Use `--show-path` to retrieve shell instructions. |
| [init_config.py](../scripts/init_config.py) | Defaults to Docker. Use the explicit engine and endpoint from preflight. Create missing default files once. Stop on conflicting selections. |
| [verify_deployment.sh](../scripts/verify_deployment.sh) | Check status and retrieve both policies for the default config files. Inspect the grants manually. For alternative config names use [the native commands](policies.md#review-apply-and-verify). |
| [cleanup.sh](../scripts/cleanup.sh) | Read-only inventory by default. Use `--list-nemoclaw` for [local versions](cleanup.md#find-installed-nemoclaw-versions). Preview one of `--stop`, `--destroy`, `--remove-images` or `--uninstall-nemoclaw`. See [shutdown and uninstall](cleanup.md) for `--apply`, confirmations and JSON output. |

For automation, `bash scripts/preflight_checks.sh --engine docker --json` emits
an object containing `engine`, `checks` (each with `check`, `status`, `message`)
and `exit_code`. The process exits 0 with passes or warnings, 1 with blocking
failures and 2 for invalid arguments (usage on stderr). Run helpers as the
deployment user with tools already on PATH. They leave system package
installation and interactive logins to the operator. Ansible is planned.

## Command reference

| Command | What happens | Requirements |
| --- | --- | --- |
| `docs` | Build and serve the searchable guides until Ctrl+C | Checkout and locked development dependencies |
| `docs --port 9091` | Change the standalone loopback port | Choose a free port |
| `docs --build-only` | Rebuild `web/docs/` and exit | Use instead of `--port` |
| `configure` | Validate, assign a stable project UID and write a preview | Both YAML files, no key or Docker required |
| `doctor` | Check bundle, schema, engine (including Docker Buildx or Podman networking) and credential references | Engine, bundle and key for default client |
| `build` | Build the agent, Gym and verifier locally and record image identities | Same engine socket used for deployment, network for downloads |
| `plan` | Inspect managed resources and proposed changes | Built images, matching config, bundle and provider environment |
| `up` | Recheck plan, apply and verify readiness, or resume a matching stopped workload | Same inputs as plan |
| `up --web` | Also build and serve the dashboard and guides | Free viewer port or existing project viewer |
| `status` | List native sandboxes and check readiness or report stopped | Existing deployment and matching inputs |
| `web` | Serve saved reports, sample and guides without starting Hermes | Config and engine, no inference key |
| `connect` | Open a separate classic Hermes terminal in the sandbox | Running idle workload and interactive terminal |
| `eval --smoke` | Exercise both aliases and verify policy and routing evidence | Live provider quota, no Gym report |
| `eval` | Run the small numeric comparison | Running stack and live provider quota |
| `eval --suite coding-data` | Run the coding/data campaign, **600 attempts by default** | Review [cost and scope](evaluation.md#codingdata-campaigns) first |
| `eval --resume artifacts/RUN_ID` | Continue an eligible interrupted campaign with its saved settings | Original environment, matching data and no uncertain dispatch |
| `report artifacts/RUN_ID` | Regenerate a report and index from saved evidence | No config, Docker, key or live requests |
| `down` | Stop viewer and idle sandbox, retain gateway and data | Original project and engine |
| `destroy --confirm DEPLOYMENT_UID [--skip-backup]` | Remove a workload with a verified export by default. Only skip the export for disposable data. | [Explicit removal procedure](operations.md#explicit-removal) |

`--smoke`, `--suite` and `--resume` are mutually exclusive.
For a new coding campaign, `--split pilot` selects 20 tasks with one attempt
per method. `--split main` selects 100 with three attempts per method.
`--repeats` accepts 1–10 and `--case-delay` accepts 0–60 seconds (default 30).
Omit these overrides on resume. Only `evaluation.limit` changes the numeric run.

## Ports and environment

| Default | Where it is used | Change it here |
| --- | --- | --- |
| 8090 | Loopback nginx for reports and `/docs/` | Fixed on host. [Change the local tunnel port](remote.md#open-the-private-viewer) if needed |
| 8091 | Standalone docs preview | `docs --port` |
| 8642 | Hermes API and temporary host forward | `harness.settings.interfaces.api.port` |
| 17671 | Managed gateway | `port` under the selected gateway target |
| 22 | SSH to a remote server | SSH configuration |

`NVIDIA_API_KEY` is the default client credential reference. The wrapper
uses a nonempty environment variable first, then a single-line assignment
in `.env` beside the config. Fabric provides its own temporary API token.
`NEMOCLAW_DISABLE_TELEMETRY=1` opts out of [NemoClaw usage records](https://docs.nvidia.com/nemoclaw/v1/install).

For Docker, [set `spec.gateway.target.docker.engine`](first-run.md#choose-the-docker-socket)
in `nemoclaw.yaml` to select one engine across shells. The toolkit passes
this socket to Docker with `--host` and to NemoClaw in the resolved YAML.
If the field is empty or omitted, `agent-stack` checks `DOCKER_HOST` and
then asks Docker for the active context's endpoint. `DOCKER_CONTEXT`
can influence this last step. Direct Docker commands do not read the
Agent Config. Use `docker --context NAME` or `docker --host SOCKET` for those.
The wrapper accepts local Unix sockets. It cannot drive a remote SSH Docker
context. Run the wrapper on the server instead.

For Podman, set `spec.gateway.target.podman.engine` to the
[local rootless socket](podman.md#enable-the-user-socket). If omitted, the
default is `unix:///run/user/UID/podman/podman.sock` for the current user.
Use `podman --url SOCKET` for direct commands.

## What to keep

| Location | Purpose |
| --- | --- |
| `nemoclaw.yaml`, `toolkit.yaml`, `.env` | Your settings and private credential file |
| `.runtime/nemoclaw/PROJECT/` | Stable UID, generated settings, preview, deployment, fingerprints, build and applied image records |
| `.runtime/nemoclaw/PROJECT/state/` | NemoClaw's retained workspace and identities. Preserve it with the deployment |
| `/sandbox/work` | Scratch space inside the sandbox, reset by evaluations |
| `/sandbox/traces` | Agent observations and auxiliary usage, inside the sandbox |
| `artifacts/RUN_ID/` | Reports, original responses and [per-case evidence](evaluation.md) on the host |
| `artifacts/backups/` | Private exports. Keep another copy outside the host |
| `web/docs/` | Regenerable static site. Never put user files here |

## Pin set

| Component | Default |
| --- | --- |
| Host Python | 3.13 selected by uv |
| Docker | Server 28+ with digest support, prefer fresh 29+ |
| Podman | Experimental native Linux 5+ with a rootless API, pasta and private IPv4 |
| NemoClaw | [0.1.0 bundle](../src/agent_stack/nemoclaw.version), v1 workflow, `nemoclaw.nvidia.com/v1alpha1` |
| OpenShell | 0.1.10 supplied by the bundle |
| Fabric | `1b200fa125a43168538a234be079c8510d75ccfb` |
| Hermes | 1.0.4 at `3158e0779add50282a6fa69e16e4eb2a26a9a623` |
| NeMo Relay | 0.11.0 from Hermes's lockfile |
| NeMo Switchyard | 0.4.0 native plugin |
| NeMo Gym | `e9e3a4da48a7fe24180cb17d23bda36b8e7691c5` |
| Viewer | `nginx:1.28.0-alpine` |

Check [current validation](status.md) and the [example configuration](../toolkit.yaml.example)
before changing versions.
