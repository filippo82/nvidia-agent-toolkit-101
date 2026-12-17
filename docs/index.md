# NVIDIA Agent Toolkit 101

Learn how to deploy an agent with the [NVIDIA Agent Toolkit](https://www.nvidia.com/en-us/ai-data-science/products/nemo/)
and inspect what it can do. The example uses Hermes as
the agent harness. The [retired NeMo Agent Toolkit](https://github.com/NVIDIA/NeMo-Agent-Toolkit)
was a separate application framework.

> **Independent educational project**
>
> NVIDIA Agent Toolkit 101 is unofficial. NVIDIA does not sponsor, endorse or
> support this project. All trademarks belong to their respective owners.
> Review the configuration and security implications before any production use.

**[Get started](getting-started.md)** · [Architecture](architecture.md) ·
[Security model](architecture.md#security-model) · [Validation status](status.md)

[![NemoClaw deploys OpenShell, NeMo Fabric starts Hermes, and Relay and Switchyard handle inference](assets/stack.svg)](architecture.md)

## Start with a goal

| Goal | Guide |
| --- | --- |
| Start on a laptop or server | [Clone](getting-started.md#get-the-code) → [Run preflight](install.md#run-preflight-checks) → [Install NemoClaw](install.md#install-nemoclaw) → [First deployment](first-run.md) |
| Connect to a server first | [Remote Linux over SSH](remote.md) |
| Fix missing host tools | [Mac with Docker](mac.md) · [Ubuntu Docker](ubuntu.md) · [Ubuntu Podman](podman.md) |
| Inspect a running deployment | [Verify the stack](first-run.md#start-and-check-readiness) · [Talk to Hermes](hermes.md) |
| Control network and disk access | [NemoClaw Agent Configs](agent-configs.md) · [Sandbox policies](policies.md) |
| Change settings or recover | [Configuration](configuration.md) · [Commands](reference.md) · [Operations](operations.md) |
| Stop the stack or remove it | [Shutdown, teardown and uninstall](cleanup.md) |

## Use cases

- [Compare model routing and cost with NeMo Switchyard](routing.md).
- [Evaluate agent responses with NeMo Gym](evaluation.md).
- [Open a sample without a key](routing.md#open-the-sample) or [read the dashboard](dashboard.md).

## Project resources

[Source on GitHub](https://github.com/filippo82/nvidia-agent-toolkit-101) ·
[Contributing](../CONTRIBUTING.md) · [Report a vulnerability privately](../SECURITY.md) ·
[Development](development.md) · [Build the guides](documentation.md) ·
[Changelog](changelog.md)
