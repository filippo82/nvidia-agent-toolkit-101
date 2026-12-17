# Getting started

Start here to deploy Hermes in an OpenShell sandbox with NemoClaw. You will
build the project images, inspect the running agent and its access rules,
and open a private dashboard. A live conversation is optional.

Run the checks on the machine that will host the agent. On a laptop, use
Mac Terminal or a local Ubuntu shell. For a remote server, [connect over
SSH](remote.md#connect-from-your-computer) first and run every project
command there. Only your browser and SSH client run on the laptop.

## What you need

**Start with Git and Bash.** After cloning, run [preflight](install.md#run-preflight-checks)
even on a fresh machine. It tells you which prerequisites are missing. You
can run it without uv, Docker, Podman, Python, NemoClaw or an inference key.

| When | Requirements |
| --- | --- |
| Before cloning | Normal user with a writable home, Git, Bash and outbound HTTPS. For a fresh Mac run `xcode-select --install` and wait for completion. On fresh Ubuntu run `sudo apt-get update` then `sudo apt-get install -y git ca-certificates`. |
| Preflight · host tools | Apple Silicon macOS or Linux x86_64/ARM64 with glibc 2.35+. Install uv, curl, tar, awk and SHA-256 tools. Use a recent GitHub CLI with attestation verification for the NemoClaw installer. The platform guides cover these steps. |
| Preflight · one engine | A running local engine accessible without sudo. Choose Docker **or** Podman. Docker needs Engine 28+, Buildx and local repository digests. Podman needs a rootless Linux 5+ API, pasta and private IPv4 on the default interface. |
| After preflight | Install the [NemoClaw bundle](install.md#install-nemoclaw) including OpenShell and OpenTofu, put it on PATH and prepare the locked Python environment. |
| Before deploying | NVIDIA account, key and quota for [both hosted models](first-run.md#configure-hosted-inference). Hosted inference needs no local GPU or model downloads. |
| To view results | A browser on your own computer. Use the private [SSH tunnel](remote.md#open-the-private-viewer) for remote access. |

Budget **4 CPUs, 8 GiB RAM and 40 GiB free disk** for the engine host or VM.
These are planning estimates. Leave room for the OS, image layers, build cache
and reports. Check the engine's storage separately if the checkout is on another
filesystem. Only install system packages on a machine you administer.

Allow HTTPS to GitHub and release assets, package repositories, Docker Hub,
GHCR, Quay and the selected inference provider. Keep [local ports](reference.md#ports-and-environment)
8090, 8642 and 17671 available for the dashboard, API forward and gateway.
The optional standalone documentation preview uses 8091.

## Get the code

Run the following on the **deployment host**. If you already have a checkout,
enter it and run `git status -sb`. Keep existing state and [migrate older
settings](migration.md) before initializing a new configuration.

```sh
cd "$HOME"
git clone https://github.com/filippo82/nvidia-agent-toolkit-101.git
cd nvidia-agent-toolkit-101
git rev-parse HEAD
```

Record the printed Git revision with your deployment notes. To repeat the same
setup elsewhere, check out that revision in a fresh clone before installing.
Use `git switch --detach COMMIT`, replacing `COMMIT` with the full recorded hash.

**Private repository access** — until the repository is public, an anonymous
clone may return “Repository not found”. Install GitHub CLI using the platform
guide for [Mac](mac.md#install-the-command-line-tools) or [Ubuntu](ubuntu.md#install-host-tools),
then use an authorized account on the deployment host.

```sh
cd "$HOME"
gh auth login --hostname github.com --git-protocol https --web
gh repo clone filippo82/nvidia-agent-toolkit-101
cd nvidia-agent-toolkit-101
git rev-parse HEAD
```

For SSH, complete the device challenge in your local browser. Keep tokens out
of clone URLs. Public cloning and GitHub authentication for release verification
are separate steps.

## Run preflight before installing

From the repository root, run the following as your regular user.

```sh
bash scripts/preflight_checks.sh
```

[Read the results and select the exact engine](install.md#run-preflight-checks).
If you already use a named Docker context, add `--context NAME` to the command
above. For example, use `--context colima-toolkit` for the Mac guide's profile.
Fix any failures and repeat the check. Once the host is ready, continue
with [NemoClaw installation](install.md#install-nemoclaw) and
[first deployment](first-run.md).

## Deployment host guides

Use these guides to fix missing tools or prepare a different engine.
Skip the installation steps for tools that already passed.

![Where to run local and remote commands and open the browser](assets/remote.svg)

| Deployment host | Guide | Where to run the check |
| --- | --- | --- |
| Apple Silicon Mac | [Colima](mac.md#option-a-using-colima) or [Docker Desktop](mac.md#option-b-using-docker-desktop) | Mac Terminal, outside the VM |
| Ubuntu 24.04 LTS | [Docker Engine](ubuntu.md) | Local shell or SSH session |
| Ubuntu 26.04 LTS | [Rootless Podman](podman.md), experimental | Local shell or SSH session as your login user |
| Ubuntu server | [SSH and private dashboard tunnel](remote.md) | On the server with either Linux option above |

Keep the checkout, engine, credentials, build cache and state together on the
deployment host. Use one engine throughout. Apple Silicon with Colima is the
most extensively tested path. Check [validation status](status.md) for coverage.

For documentation alone, [preview the guides](documentation.md) with Git and uv.
For an offline report tour after engine setup, follow the
[sample path](routing.md#open-the-sample) without an inference account.
