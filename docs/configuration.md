# Configuration

On a fresh checkout, [initialize the files for your engine](first-run.md#initialize-configuration).
The initializer uses [nemoclaw.yaml.example](../nemoclaw.yaml.example) and
[toolkit.yaml.example](../toolkit.yaml.example) and records the local socket.
Edit the resulting `nemoclaw.yaml` and `toolkit.yaml` in the checkout. Keep
credentials in the private `.env` file.

## Settings reference

| File | Field | Purpose |
| --- | --- | --- |
| NemoClaw | `metadata.name` | Project name, lowercase letter followed by letters, digits or hyphens, up to 40 characters |
| NemoClaw | `metadata.uid` | Stable deployment identity. Leave the example zero UUID for automatic assignment |
| NemoClaw | `spec.gateway.target.docker.engine` | [Set the local Unix socket](first-run.md#choose-the-docker-socket) once per host. For [Podman](podman.md) use `spec.gateway.target.podman.engine` |
| NemoClaw | `spec.gateway.target.docker.port` | Loopback gateway port, set to 17671 in the example. Podman uses `spec.gateway.target.podman.port` |
| NemoClaw | `spec.inferenceProviders.hosted` | Provider endpoint, API format and credential environment name |
| NemoClaw | `spec.policies` | [Network, filesystem, process and Landlock settings](policies.md) |
| NemoClaw | `spec.sandboxes.toolkit-hermes` | Sandbox name (up to 19 characters), image, network policy selection, harness and agent |
| Sandbox | `harness.settings.interfaces.api.port` | Hermes API port 8642. Use distinct gateway and API ports in 1024–65535 |
| Sandbox | `harness.runtime.max_turns` | Agent turn budget, 12 by default, 1–100 |
| Sandbox | `harness.relay` | Relay plugin activation, pricing source and trace sinks |
| Sandbox | `agent.tools.enabled` | Terminal and file tools in the example |
| Sandbox | `agent.inference.routes` | Provider reference and default route ID for interactive use |
| Toolkit | `hermes` | Official source repository, full commit, exact Relay and Switchyard plugin pins |
| Toolkit | `switchyard` | Schema version, local client name, target IDs and model routing strategies |
| Toolkit | `evaluation.gym_repository`, `gym_ref` | Gym repository and full immutable commit |
| Toolkit | `evaluation.limit` | First N numeric tasks, 3 by default, 1–20 bounded by available tasks |
| Toolkit | `evaluation.timeout_seconds` | Per-request bridge timeout, 180 seconds by default, 10–1800 |
| Toolkit | `evaluation.conditions` | Exactly `baseline` and `routed`, each naming an existing Switchyard route ID |
| Toolkit | `pricing` | USD rates per million tokens, date and provenance |

Run `uv run agent-stack configure` to check both files and write a preview.
It works without Docker or a key. With the complete bundle on PATH the
wrapper also checks the document against the release JSON schema.
`plan` uses native validation. See [version pins](reference.md#pin-set)
and [upgrade guidance](development.md#upgrade-a-dependency).

## Inference and routing

The defaults use NVIDIA's public API Catalog at [build.nvidia.com](https://build.nvidia.com),
through `https://integrate.api.nvidia.com/v1`:

| Target | Real model ID | Default use |
| --- | --- | --- |
| Efficient | [nvidia/nemotron-3-nano-omni-30b-a3b-reasoning](https://build.nvidia.com/nvidia/nemotron-3-nano-omni-30b-a3b-reasoning) | Efficient target for stage routing |
| Capable | [nvidia/nemotron-3-ultra-550b-a55b](https://build.nvidia.com/nvidia/nemotron-3-ultra-550b-a55b) | Fixed baseline and capable routing target |

`baseline` and `routed` are **Hermes API aliases**. They map to Switchyard route
IDs `showcase/baseline` and `showcase/routed`; neither is a hosted model ID.
The baseline route is passthrough to the capable target. The default routed
algorithm is `stage_router` with `efficient_first`, no routing judge model, and
`confidence_threshold: 0.5`. Inspect recorded decisions to learn which target
actually served a call; a routed request does not guarantee a particular model
or saving. The interactive Hermes default is the routed configuration.

To switch providers, edit `spec.inferenceProviders.hosted` in `nemoclaw.yaml`.
Set `endpoint` to the API root, `api` to `openai-completions` or
`openai-responses`, and `credential.env` to the uppercase variable name.
Put the corresponding value in `.env`. Use HTTPS with credentials. A local
HTTP fixture requires removing both the provider credential and agent auth.
Avoid embedded credentials, queries or fragments. Inside the sandbox,
`localhost` addresses the sandbox itself.

In `toolkit.yaml`, set the real model IDs under `switchyard.targets` and update
prices. Match each target’s `llm_client` to `switchyard.client`. The name is
local to Switchyard. The CLI derives its API format and endpoint from the
agent’s selected provider. The plugin uses the Fabric placeholder through
`OPENAI_API_KEY`. Keep the real key off disk except for your private `.env`.

The generated guardian configuration uses the baseline route's actual target
when that route declares `target`. For NVIDIA, thinking is disabled for its short
approval verdict. The native `stack-accounting` observer records auxiliary usage,
and optional model-generated title upgrades are disabled. Native smart approvals
remain enabled. Keep a fixed target for the baseline.
For an experiment change the model ID under `targets.efficient`, add its rate
and retain the client's name and both route IDs. Each target must refer to
your declared client. The condition values must match unique route IDs.
Changing the stage router's picker or threshold changes the experiment.
Record the new settings and run both methods again. Current fallback limitations are recorded in [status](status.md).

Fabric loads Relay inside Hermes. The Agent Config activates Switchyard
using `switchyard_config_path`. The local build installs the generated
`/etc/hermes/switchyard.toml` and `/etc/hermes/pricing.json`. Rebuild and
[review replacement risk](operations.md#change-configuration-and-recreate)
after editing routes or prices. Consult the
[versioned Relay integration guide](https://docs.nvidia.com/nemo/relay/v0.11.0/configure-plugins/switchyard)
and the [Switchyard repository](https://github.com/NVIDIA-NeMo/Switchyard) at the
selected release before changing algorithm fields.

### Example of a one-task comparison

In a new checkout, change only `limit` in the existing `evaluation` section
from `3` to `1`. Keep the repository, commit, timeout and condition mapping
intact. Run `configure`, `build`, `plan` and `up` as in
[first deployment](first-run.md#build-and-inspect). Then `eval` submits the
first numeric task twice, once per method. It can still trigger several
inference requests. This limit has no effect on smoke or coding campaigns.

## Prices

Replace the example's empty `pricing.models` with your chosen rates, keyed by
**actual model ID**. The following numbers are illustrative assumptions, not
NVIDIA prices, a rate card, or an invoice:

```yaml
pricing:
  as_of: '2026-11-03'
  source: illustrative-assumptions-replace-with-your-source
  models:
    nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:
      input_per_million: 0.10
      output_per_million: 0.30
      cache_read_per_million: 0.02
      cache_write_per_million: 0.12
    nvidia/nemotron-3-ultra-550b-a55b:
      input_per_million: 1.00
      output_per_million: 3.00
      cache_read_per_million: 0.10
      cache_write_per_million: 1.20
```

Input and output rates are required for each listed model. Cache rates may be
omitted if that usage is absent, but are required to price nonzero returned cache
usage. Including a write rate does not mean your provider supports or reports
cache writes. Explicit zero is valid only when that is your intended assumption;
a missing rate is unknown. Only USD token costs are supported.

For supported usage shapes, normal input excludes cached reads and writes. These
are priced separately, and reasoning tokens are already included in output.
See [accounting rules](evaluation.md#cost-accounting) for recorded-cost precedence
and incomplete failed attempts.

Each evaluation saves prices in its manifest. Editing today's `toolkit.yaml` and
regenerating an old report **does not reprice that run**. For a new comparison,
update prices, rebuild, review the plan and run a new evaluation under the
new settings. Use a [separate project](#separate-projects) if replacement is
required. Do not modify historical evidence to imply usage that was not captured.

## Separate projects

To try a different build or policy on the same engine, start with your
[initialized files](first-run.md#initialize-configuration) in the checkout
root. Projects in one checkout share `.env`, reports and viewer port 8090.
Run one viewer at a time. Use a separate checkout if you need independent
credentials or reports.

Choose two unused filenames ending in `.local.yaml` so Git ignores them.
The following commands keep the original settings intact. If either
destination already exists, choose a different name throughout this example.

```sh
cp -n nemoclaw.yaml nemoclaw.local.yaml
cp -n toolkit.yaml toolkit.local.yaml
```

Before running any commands for the second project, edit `nemoclaw.local.yaml`.

1. Set `metadata.name` to an unused project name such as `toolkit-next`.
2. Use the zero UID and zero image digest from the [example](../nemoclaw.yaml.example)
   so the new deployment gets its own identity and uses its own build.
3. Keep the engine socket. Choose free ports, for example `17672` for
   `spec.gateway.target.docker.port` (or `spec.gateway.target.podman.port`)
   and `8643` for `spec.sandboxes.toolkit-hermes.harness.settings.interfaces.api.port`.

Make any routing, build or pricing changes in `toolkit.local.yaml`. Run
`configure` first and confirm the preview path includes `toolkit-next`
or your chosen name. Then build and inspect the plan.

```sh
uv run agent-stack --config nemoclaw.local.yaml --toolkit toolkit.local.yaml configure
uv run agent-stack --config nemoclaw.local.yaml --toolkit toolkit.local.yaml build
uv run agent-stack --config nemoclaw.local.yaml --toolkit toolkit.local.yaml plan
```

Check the project name and ports before [starting the agent](first-run.md#start-and-check-readiness).
Repeat both options **before every subcommand** for this project, including
`up`, `status` and `down`. Omitting them selects the default files.
