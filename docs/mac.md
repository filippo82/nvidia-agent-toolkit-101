# Docker on an Apple Silicon Mac

Run everything here in **Terminal on your Mac**. Use one Docker engine for the
whole walkthrough. Colima is the tested path. Docker Desktop is an alternative
if you prefer a graphical settings panel.

## Check the machine

```sh
uname -m
sw_vers -productVersion
sysctl -n hw.logicalcpu
sysctl -n hw.memsize
df -h "$HOME"
```

Expect `arm64`. Memory is printed in bytes. Divide by 1,073,741,824 for GiB.
Check [resource guidance](getting-started.md#what-you-need). If you see `x86_64`
on Apple Silicon, reopen Terminal without Rosetta. An Intel Mac has no matching
prebuilt macOS bundle in this release. Use [remote Ubuntu](remote.md) instead.

## Install the command-line tools

If `xcode-select -p` fails, run `xcode-select --install`, accept the dialog and
wait for it to finish. If `brew --version` fails, use the official
[Homebrew installer](https://brew.sh/). Review the installer before running it.

```sh
curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh -o "$HOME/install-homebrew.sh"
/bin/bash "$HOME/install-homebrew.sh"
```

For the standard Apple Silicon prefix, choose the block for your shell.
Run it only once after installing Homebrew.

**zsh**

```sh
echo 'eval "$(/opt/homebrew/bin/brew shellenv)"' >> "$HOME/.zprofile"
eval "$(/opt/homebrew/bin/brew shellenv)"
```

**fish**

```fish
mkdir -p "$HOME/.config/fish"
echo '/opt/homebrew/bin/brew shellenv fish | source' >> "$HOME/.config/fish/config.fish"
/opt/homebrew/bin/brew shellenv fish | source
```

Then install the shared tools.

```sh
brew install git gh uv
git --version
gh --version
uv --version
```

## Option A using Colima

[Colima](https://colima.run/docs/getting-started/) runs Docker inside a small
Linux VM. The Docker CLI and its Buildx plugin run on your Mac. The toolkit
uses Buildx to pass generated settings into the agent image build.

### Install and verify Buildx

```sh
brew install colima docker docker-buildx
docker buildx version
```

This check works before you start Colima or clone the project. If you see
`github.com/docker/buildx` followed by a version, **skip directly to
[Start Colima](#start-colima)**. Leave your Docker configuration and any
working plugin links alone.

### Fix Buildx discovery

If Docker reports that `buildx` is an unknown command, follow
[Homebrew's plugin discovery instructions](https://formulae.brew.sh/formula/docker-buildx).
Print the plugin directory and check that it contains the executable.

```sh
echo "$(brew --prefix)/lib/docker/cli-plugins"
ls -l "$(brew --prefix)/lib/docker/cli-plugins/docker-buildx"
```

If the file is missing, run `brew reinstall docker-buildx` and repeat the
checks. If the file exists but Docker cannot find it, open the Docker CLI
configuration. The default file is `~/.docker/config.json`. If
`printenv DOCKER_CONFIG` prints a directory, use that directory in place
of `$HOME/.docker` in both commands.

```sh
mkdir -p "$HOME/.docker"
nano "$HOME/.docker/config.json"
```

For a **new or empty file**, use the following JSON. Substitute the directory
printed above if your Homebrew prefix differs.

```json
{
  "cliPluginsExtraDirs": [
    "/opt/homebrew/lib/docker/cli-plugins"
  ]
}
```

For an **existing file**, keep all other settings. If `cliPluginsExtraDirs`
already exists, append the directory to its list only if absent. Otherwise
add the field inside the outer braces, separating it from the preceding field
with a comma. Use the actual path because JSON does not expand shell commands.

Save with Ctrl+O, Enter, then exit with Ctrl+X. Run the check again.

```sh
docker buildx version
```

Continue once Docker prints the version without a configuration warning.
If it still fails, check the JSON commas and quotes, the directory path and
which Docker CLI is active with `command -v docker`.

### Start Colima

These commands create a separate profile called `toolkit`. Keep the checkout
under your home directory for bind mounts. Run `colima list` first. If that
name already belongs to a different VM, choose an unused name and replace
`toolkit` in the profile and context names below.

```sh
colima list
```

```sh
colima start --profile toolkit --runtime docker --cpus 4 --memory 8 --disk 48 --kubernetes=false --activate=false
colima status --profile toolkit
docker context inspect colima-toolkit --format '{{.Endpoints.docker.Host}}'
```

Use `--runtime docker` even though the Docker **image store** uses containerd.
`--activate=false` leaves your current Docker context alone. Save the full
`unix:///` address printed by the last command for
[nemoclaw.yaml](first-run.md#choose-the-docker-socket). The context for
Colima’s default profile is usually `colima`. Check `docker context ls`
if you use an existing profile.
Continue with [Verify either engine](#verify-either-engine).

## Option B using Docker Desktop

Install [Docker Desktop for Apple Silicon](https://docs.docker.com/desktop/setup/install/mac-install/).
Open the downloaded disk image, drag Docker to Applications, launch Docker and
finish its setup. Wait for the engine to start.

1. In **Settings → General**, confirm that the containerd image store is enabled.
   [Switching stores](https://docs.docker.com/desktop/features/containerd/) can
   hide images and containers from the previous store. Check existing workloads
   before changing this setting.
2. In **Resources**, allow enough processors, memory and disk space. Keep the
   checkout in a shared directory under your home. Apply settings and restart
   Docker Desktop if prompted.
3. In Terminal, find the Desktop Linux engine and copy its socket address for
   [nemoclaw.yaml](first-run.md#choose-the-docker-socket).

```sh
docker context ls
docker context inspect desktop-linux --format '{{.Endpoints.docker.Host}}'
```

If your installation lists another name, use the context showing Docker Desktop's
Unix socket. If the Docker command is missing, enable CLI tool installation in
Docker Desktop settings and open a fresh Terminal.

## Verify either engine

Use the explicit context in each command. For Docker Desktop, replace
`colima-toolkit` with `desktop-linux` or the name you found above. These
commands work in fish, zsh and bash without changing shell variables.

```sh
docker --context colima-toolkit version --format '{{.Server.Version}}'
docker buildx version
docker --context colima-toolkit info --format '{{json .DriverStatus}}'
docker --context colima-toolkit run --rm hello-world
```

Check for server 28 or newer, a Buildx
version, `io.containerd.snapshotter.v1` and the Docker greeting. If the engine
is unreachable, start the selected application or profile and verify its name.
If the store is different, check [digest troubleshooting](operations.md#troubleshooting).
Use the same engine for build and deployment.

**Next** — Return to the checkout and [rerun preflight for this context](install.md#run-preflight-checks). When finished, use `uv run agent-stack down`
before `colima stop --profile toolkit` or quitting Desktop. To return, run
`colima start --profile toolkit --activate=false` or reopen Desktop
and follow [restart instructions](operations.md#routine-operation).
