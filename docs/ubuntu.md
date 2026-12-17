# Docker Engine on Ubuntu 24.04

Run these commands on **the Ubuntu host**. For a remote server this means
Terminal 1, inside [your SSH session](remote.md). Use a normal account with
`sudo` access. All project commands run as that account.

## Inspect the host

```sh
cat /etc/os-release
uname -m
getconf GNU_LIBC_VERSION
nproc
free -h
df -h "$HOME" /var/lib
id
sudo -v
```

Expect Ubuntu 24.04 (Noble), `x86_64` or `aarch64`, glibc 2.35 or later,
and resources close to the [planning estimates](getting-started.md#what-you-need).
The engine stores images under its own data directory. Check free space there
as well as where you keep the checkout.

## Install host tools

These steps target a **fresh host**. Skip repository setup for tools already
installed at suitable versions. If Docker is already installed, [verify it](#verify-docker)
before changing packages. Do not remove existing packages or change a shared daemon
to follow this tutorial.

```sh
sudo apt-get update
sudo apt-get install -y ca-certificates curl git less nano tmux tar mawk coreutils
sudo install -m 0755 -d /etc/apt/keyrings
```

Use the [GitHub CLI repository](https://github.com/cli/cli/blob/trunk/docs/install_linux.md)
so the CLI can verify release attestations. Run each block only if the previous one succeeded.

```sh
sudo curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg -o /etc/apt/keyrings/githubcli-archive-keyring.gpg
sudo chmod a+r /etc/apt/keyrings/githubcli-archive-keyring.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" | sudo tee /etc/apt/sources.list.d/github-cli.list
sudo apt-get update
sudo apt-get install -y gh
gh attestation verify --help
```

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) for your
user. Inspect the downloaded shell installer with `less` first and press `q` to exit.

```sh
curl -fsSL https://astral.sh/uv/install.sh -o "$HOME/install-uv.sh"
less "$HOME/install-uv.sh"
sh "$HOME/install-uv.sh"
export PATH="$HOME/.local/bin:$PATH"
uv --version
git --version
```

If `uv` is missing after a new login, add the export line once to `~/.bashrc`.

**Podman on Ubuntu 26.04** — [return to the Podman packages](podman.md#install-packages)
now. The remaining steps apply only to Docker on Ubuntu 24.04.

## Install Docker on a fresh host

Use [Docker's Ubuntu packages](https://docs.docker.com/engine/install/ubuntu/).
The repository below explicitly targets Noble. If `docker.io`, `podman-docker`
or another container runtime is already installed, review package conflicts
in the official instructions with your administrator first.

```sh
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
sudo tee /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: noble
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin
sudo systemctl enable --now docker
sudo systemctl is-active docker
```

Expect `active`.
The managed path talks directly to Docker.

**Docker group membership grants root-level privileges.** Only add a trusted
account on a machine you administer. Read [Docker's permissions guidance](https://docs.docker.com/engine/install/linux-postinstall/).
If this is a managed machine, have the administrator provide authorized Docker access.

```sh
sudo usermod -aG docker "$USER"
```

Log out completely and log back in. Over SSH, run `exit` then reconnect from
your laptop. Open a fresh login before starting tmux. A pre-existing session
can retain old group membership.

## Verify Docker

```sh
id -nG
docker context ls
docker context inspect default --format '{{.Endpoints.docker.Host}}'
docker --context default version --format '{{.Server.Version}}'
docker buildx version
docker --context default info --format '{{json .DriverStatus}}'
docker --context default run --rm hello-world
```

Expect the `docker` group, the local `default` context, `unix:///var/run/docker.sock`,
a server version of at least 28, working Buildx and the greeting. Prefer a
fresh Engine 29+ installation. Look for `io.containerd.snapshotter.v1`.
[Upgraded engines can retain an older store](https://docs.docker.com/engine/storage/containerd/).
If your store lacks local repository digests, see [troubleshooting](operations.md#troubleshooting).

**Next** — Return to the checkout and [rerun preflight for Ubuntu Docker](install.md#run-preflight-checks).
Once it passes, remote users can [start tmux](remote.md#keep-the-session-alive).
