# Preflight and installation

[Clone the repository](getting-started.md#get-the-code) first. Run these
commands in the checkout as your regular user. For a remote deployment, use
the [SSH session](remote.md#connect-from-your-computer) on the server.
If you opened a new terminal, run `cd "$HOME/nvidia-agent-toolkit-101"`
for the default checkout.

## Run preflight checks

**Run this first**, even if you have yet to install the host tools.
If you already ran it after cloning, use those results.

```sh
bash scripts/preflight_checks.sh
```

The [script](../scripts/preflight_checks.sh) checks the
[prerequisites](getting-started.md#what-you-need) without installing anything.
It reports which engine CLIs it finds. You only need **one**. By default it
checks Docker using `DOCKER_HOST` or the active Docker context. On Linux
with only Podman installed it checks Podman instead.

**Verify the engine you plan to use.** If both are installed, the default
context points elsewhere, or you have just fixed a failure, run the matching
command below. Use the same engine and context later when you
[initialize configuration](first-run.md#initialize-configuration).

| Intended deployment | Command to run in the checkout |
| --- | --- |
| Mac with Colima profile `toolkit` | `bash scripts/preflight_checks.sh --engine docker --context colima-toolkit` |
| Mac with Docker Desktop | `bash scripts/preflight_checks.sh --engine docker --context desktop-linux` |
| Ubuntu Docker | `bash scripts/preflight_checks.sh --engine docker --context default` |
| Ubuntu rootless Podman | `bash scripts/preflight_checks.sh --engine podman` |

For a different Docker profile, find the name with `docker context ls` and
replace the value after `--context`. This does not change your global context.
On a server, run the Ubuntu command inside SSH and use a local Unix socket.

- **FAIL** — stop here. Use the [fixes below](#fix-missing-prerequisites)
  and rerun the same check. A fresh machine may have several failures.
- **WARN** — review the advice before continuing. CPU, RAM and storage are
  estimates. Confirm free space inside the engine VM separately. A port
  warning can mean an existing stack is running.
- **PASS** — the check succeeded. When all checks pass, skip the host setup
  guides and [install NemoClaw](#install-nemoclaw). Over SSH, [start tmux](remote.md#keep-the-session-alive)
  first so a dropped connection won't interrupt setup.

The script checks public HTTPS endpoints without sending a model request.
Later, [doctor checks for a credential and build verifies the image digest](first-run.md#configure-hosted-inference).
Only a [live request](first-run.md#try-the-agent-and-check-the-integration)
can confirm access to the models.
See the [script reference](reference.md#setup-scripts) for JSON and exit codes.

## Fix missing prerequisites

| Check | What to do before rerunning |
| --- | --- |
| Platform, account or glibc | Check [supported hosts](getting-started.md#deployment-host-guides). Use a normal user with a writable home and checkout. |
| Git, uv, curl, tar, awk, SHA-256 tools or GitHub CLI | Follow [Mac command-line tools](mac.md#install-the-command-line-tools) or [Ubuntu host tools](ubuntu.md#install-host-tools) for either Linux engine. Verify `uv --version` in this terminal. |
| No engine or missing Docker context | Choose [Colima](mac.md#option-a-using-colima), [Docker Desktop](mac.md#option-b-using-docker-desktop), [Ubuntu Docker](ubuntu.md) or [Ubuntu Podman](podman.md). |
| Docker socket, version, Buildx or image store | [Check the Mac engine](mac.md#verify-either-engine), [fix Homebrew Buildx](mac.md#fix-buildx-discovery) or [verify Ubuntu Docker](ubuntu.md#verify-docker). Reconnect after a group change. |
| Podman socket, pasta or private IPv4 | Check the [rootless user service](podman.md#enable-the-user-socket) and [network prerequisites](podman.md#install-packages). |
| Network, ports or disk | Review [host requirements](getting-started.md#what-you-need) and [port assignments](reference.md#ports-and-environment). Confirm the owner of any busy port before starting a new deployment. |

Return to the checkout and [rerun preflight](#run-preflight-checks).
The checks leave packages, services, profiles and credentials unchanged.

**Only exploring the sample dashboard?** With uv and a working engine, skip
the bundle and go to [Python setup](#set-up-the-projects-python-environment)
then [open the sample](routing.md#open-the-sample).

## Install NemoClaw

The toolkit uses [NemoClaw v0.1.0](https://github.com/NVIDIA/NemoClaw/releases/tag/v0.1.0)
for the v1 Agent Configs workflow. Its bundle includes the compatible OpenShell
CLI, providers and OpenTofu. Keep the entire bundle together.

The installer, CLI and cleanup helper share one [release pin](../src/agent_stack/nemoclaw.version).
You can [list installed versions](cleanup.md#find-installed-nemoclaw-versions)
before upgrading. If you already installed this release from a verified bundle, skip to
[Verify the installation](#verify-the-installation).

### Run the installer

Review `release-evidence.json` on the release page as described in
[NVIDIA’s verification procedure](https://docs.nvidia.com/nemoclaw/v1/install).
**No GitHub account, token or organization sign-in is required.** The
installer downloads the release and its public attestations anonymously.
Leave any existing GitHub CLI login in place.

From the repository root, run the [installer](../scripts/install_nemoclaw.sh)
as your normal user. The same command works from zsh, Bash and fish.

```sh
bash scripts/install_nemoclaw.sh
```

The script selects the Apple Silicon, Linux x86_64 or Linux ARM64 archive.
It first verifies the signed checksum list. It then downloads the archive,
checks its SHA-256 digest and verifies its signature before extraction.
For each file, [the helper](../scripts/fetch_attestations.py) retrieves
[public attestations](https://docs.github.com/en/rest/repos/attestations#list-attestations)
by digest. GitHub CLI verifies the local bundles against `NVIDIA/NemoClaw`
using [`gh attestation verify --bundle`](https://cli.github.com/manual/gh_attestation_verify).
The first run may download Python 3.13 and a pinned Snappy decoder through
`uv` for this step. This runs independently of the project's Python environment.

The script confirms the CLI version and installs under
`~/.local/opt/nemoclaw/v0.1.0/` and leaves your shell settings unchanged.
Keep the hidden `.agent-toolkit-101.manifest` in that directory. It records
the verified bundle contents for [optional uninstallation](cleanup.md#optional-nemoclaw-removal).

Look for a checksum ending in `OK`, then `Installed nemoclaw 0.1.0` and two
shell commands. Continue with [Put the bundle on PATH](#put-the-bundle-on-path).
If the script stops, see [Installation troubleshooting](#installation-troubleshooting).

### Put the bundle on PATH

`PATH` tells your shell and `agent-stack` where to find the `nemoclaw`
executable. The installer prints commands containing the correct directory
for your machine. **Choose only the command for your shell.** On a remote host,
use the shell on the server. Run `echo "$SHELL"` to see your login shell.

To print the commands again without downloading or changing anything, run
this from the project root.

```sh
bash scripts/install_nemoclaw.sh --show-path
```

**Bash or zsh**

1. Copy the entire `export PATH=...` line printed under **Bash or zsh** and
   run it in the current terminal. It takes effect immediately.
2. To keep it for future terminals, open your startup file with
   `nano ~/.zshrc` for zsh (the Mac default) or `nano ~/.bashrc` for Bash
   (the Ubuntu default).
3. Paste the same line once at the end of the file. Save with Ctrl+O,
   press Enter and exit with Ctrl+X. Existing terminals each need step 1.

**Fish**

Run the `fish_add_path ...` line printed under **Fish** once. Fish remembers
the directory for the current session and future sessions. The
[uninstaller](cleanup.md#check-path-after-uninstall) removes this exact
entry from the universal `fish_user_paths` variable.

### Verify the installation

```sh
command -v nemoclaw
nemoclaw --version
```

Expect the executable inside the installed bundle. On Apple Silicon its path
ends in `/dist/darwin_arm64/bin/nemoclaw`. The version should read
`nemoclaw 0.1.0`. If the command is missing, check the PATH in this terminal,
including inside tmux.

## Set up the project’s Python environment

Run these commands from the repository root on the **deployment host**. For a
remote deployment, stay in the server’s tmux session for the rest of setup.

```sh
pwd
ls nemoclaw.yaml.example toolkit.yaml.example pyproject.toml uv.lock
bash scripts/setup_project.sh
```

The [setup script](../scripts/setup_project.sh) runs `uv sync --locked`.
This creates or updates the project’s virtual environment in
`.venv/` using the dependencies recorded in `uv.lock`. uv downloads Python
3.13 if needed. Each `uv run` command uses this environment automatically,
so you can leave your shell’s Python settings alone.

Expect `Python 3.13.x` and a list of commands including `doctor`, `plan` and
`connect`. If the files or commands are missing, check your current directory
and Git revision before continuing. Keep the committed lockfile unchanged.

**Next** — [Configure and start the stack](first-run.md).

## Installation troubleshooting

- **Existing version directory.** The script refuses to overwrite it. Run
  the full-path version check it prints. If this is the verified bundle you
  intended to use, [add it to PATH](#put-the-bundle-on-path).
- **Missing command or wrong version.** Run `type -a nemoclaw` to check for
  aliases and older installations. Confirm that you added the directory
  ending in `/bin` for this host, then repeat the verification commands.
- **GitHub public API rate limit.** GitHub [limits anonymous requests by IP address](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api#primary-rate-limit-for-unauthenticated-users).
  A shared network can exhaust its quota. Wait until the printed UTC reset
  time and rerun `bash scripts/install_nemoclaw.sh`.
- **GitHub CLI asks for SSO.** Confirm you are running this checkout's
  installer. Older scripts and direct `gh attestation verify` commands
  without `--bundle` can use your signed-in account. Check that
  `gh attestation verify --help` lists `--bundle`. Upgrade GitHub CLI if
  that option is missing.
- **Checksum or attestation failure.** Stop. Check the release version and
  HTTPS access to GitHub's API, release assets, attestation storage, Sigstore
  and PyPI. Never skip either verification. After fixing the problem, rerun
  `bash scripts/install_nemoclaw.sh`.
- **macOS blocks the archive.** Follow the signed package instructions in
  [NVIDIA’s guide](https://docs.nvidia.com/nemoclaw/v1/install). Use the
  package’s installation path when checking the executable.
