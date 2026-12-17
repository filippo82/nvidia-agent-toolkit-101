# NVIDIA Agent Toolkit 101

Learn how to run an agent in a controlled environment using the
[NVIDIA Agent Toolkit](https://www.nvidia.com/en-us/ai-data-science/products/nemo/).
This hands-on guide walks you from a fresh laptop or Linux server
to a working **Hermes** agent. Inference runs on a hosted service, so you can
follow along without a GPU. The [retired NeMo Agent Toolkit](https://github.com/NVIDIA/NeMo-Agent-Toolkit)
was a separate application framework.

> **Independent educational project**
>
> NVIDIA Agent Toolkit 101 is unofficial. NVIDIA does not sponsor, endorse or
> support this project. All trademarks belong to their respective owners.
> Review the configuration and security implications before any production use.

**[Start here](docs/getting-started.md)** · [Architecture](docs/architecture.md) ·
[Security model](docs/architecture.md#security-model) · [All guides](docs/index.md)

[![How deployment, agent execution, inference and optional evaluation fit together](docs/assets/stack.svg)](docs/architecture.md)

Describe the deployment in a **NemoClaw Agent Config**. OpenShell enforces
sandbox policies and mediates provider access. NeMo Fabric starts Hermes,
which runs the agent loop and tools. NeMo Relay and NeMo Switchyard handle
telemetry and routing inside Hermes. You can inspect the effective permissions
before making a model call.

## Deploy the stack

For remote Ubuntu, [connect over SSH](docs/remote.md) first. On the machine
that will run the agent, [check the prerequisites and clone](docs/getting-started.md#what-you-need).
Run this from the checkout before installing the project.

```sh
bash scripts/preflight_checks.sh
```

[Review the results](docs/install.md#run-preflight-checks). If something is
missing, follow the fixes for [Mac with Colima or Docker Desktop](docs/mac.md),
[Ubuntu Docker](docs/ubuntu.md) or [Ubuntu rootless Podman](docs/podman.md).
Once preflight passes, [install NemoClaw and prepare Python](docs/install.md#install-nemoclaw),
then [configure, build and verify](docs/first-run.md).

## Read the searchable guides

With Git and [uv](https://docs.astral.sh/uv/getting-started/installation/) installed,
run these commands in a terminal. For a private checkout, follow the
[access instructions](docs/getting-started.md#get-the-code). In an existing checkout,
start at `uv sync`.

```sh
git clone https://github.com/filippo82/nvidia-agent-toolkit-101.git
cd nvidia-agent-toolkit-101
uv sync --locked
uv run agent-stack docs
```

Open [the guides](http://127.0.0.1:8091/) and press Ctrl+C in the terminal to
stop the preview. No Docker, configuration or API keys are needed. You can also
[read all guides directly on GitHub](docs/index.md).

## Two files control the stack

- [nemoclaw.yaml](nemoclaw.yaml.example) configures the managed OpenShell gateway, [sandbox policies](docs/policies.md), provider, Hermes harness, agent and Relay plugins.
- [toolkit.yaml](toolkit.yaml.example) defines Switchyard routing, component pins, NeMo Gym experiments and model prices. Provider secrets belong in `.env`.

Already have `config.yaml` or `config.local.yaml`? Start with [migration](docs/migration.md) before copying the examples.

## After deployment

- [Talk to Hermes](docs/hermes.md) and [inspect sandbox policies](docs/policies.md).
- [Operate, stop and recover the stack](docs/operations.md).

## Use cases

Explore [model routing and cost optimization with NeMo Switchyard](docs/routing.md),
[evaluate results with NeMo Gym](docs/evaluation.md) or [open the sample dashboard](docs/routing.md#open-the-sample)
without an API key.

## Evidence and contribution

The two-file deployment was exercised on Apple Silicon with Colima and canned
model replies. See [validation and limits](docs/status.md) for platform coverage
and the [changelog](docs/changelog.md) for release notes.

Read the [contributor guide](CONTRIBUTING.md) before opening a pull request.
For suspected vulnerabilities, follow the [security policy](SECURITY.md)
to report privately. See also [development](docs/development.md),
[repository guidance](AGENTS.md) and the [Apache 2.0 license](LICENSE).
