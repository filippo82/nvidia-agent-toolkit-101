# Changelog

## Unreleased

- [Install NemoClaw](install.md#run-the-installer) without a GitHub login.
  The installer retrieves public attestations anonymously and verifies both
  the checksum list and release archive with GitHub CLI.
- [List local NemoClaw versions](cleanup.md#find-installed-nemoclaw-versions)
  with `bash scripts/cleanup.sh --list-nemoclaw`. Uninstalling a verified
  bundle also removes its exact universal fish PATH entry.
- Preview and apply [shutdown, teardown and uninstall](cleanup.md) with
  `scripts/cleanup.sh`. New installations record a manifest so the helper
  can verify the NemoClaw bundle before removing it. Both `cleanup.sh --destroy`
  and `agent-stack destroy` accept `--skip-backup` for disposable sandboxes.
- Start deployments with `nemoclaw.yaml` and `toolkit.yaml`. The CLI now
  accepts only the two-file setup. See [separate projects](configuration.md#separate-projects)
  to try different settings without changing the default files.

## 0.1.0

This first version walks through deploying Hermes with the NVIDIA Agent
Toolkit, inspecting its permissions and evaluating the results.

- [Check the host and install the tools](getting-started.md) on Apple Silicon
  or Ubuntu, including a remote host reached over SSH.
- [Configure the deployment](agent-configs.md) with a NemoClaw Agent Config.
  OpenShell enforces sandbox policies and NeMo Fabric starts Hermes.
  A [companion file](configuration.md) holds build pins, routing, evaluation
  settings and optional prices.
- [Inspect network and filesystem access](policies.md) before making a
  hosted model request.
- [Compare fixed and routed inference](routing.md) with NeMo Relay and
  NeMo Switchyard inside Hermes. Grade tasks with NeMo Gym and review
  quality, latency and estimated spend in the [dashboard](dashboard.md).
- [Search the guides locally](documentation.md) or open them from the
  dashboard. A bundled sample lets you explore reports without a provider key.

Check [validation and limits](status.md) before choosing an engine or
planning a live evaluation.
