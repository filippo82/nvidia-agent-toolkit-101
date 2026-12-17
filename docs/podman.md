# Rootless Podman on Ubuntu 26.04

This experimental installation path targets a fresh Ubuntu 26.04 LTS machine
with systemd. Run everything on the Linux host as your regular login user,
including when working [over SSH](remote.md). Use a separate checkout and
deployment identity if another engine already hosts this project. Docker and
Podman have separate storage. Changing a socket cannot move existing state.

[NemoClaw's managed Podman gateway](https://docs.nvidia.com/nemoclaw/v1/usage#using-a-managed-podman-gateway)
requires a native rootless Linux API with Podman 5+ and pasta. Ubuntu 24.04's
stock Podman 4.9 cannot report the required networking mode. Use
[Ubuntu 26.04 packages](https://packages.ubuntu.com/resolute/podman) or choose
[Docker on 24.04](ubuntu.md). On macOS use [Docker](mac.md) or an SSH server.
This guide uses hosted inference and does not provision a local model server.

## Inspect the host

```sh
cat /etc/os-release
uname -m
getconf GNU_LIBC_VERSION
nproc
free -h
df -h "$HOME"
id
echo "$XDG_RUNTIME_DIR"
```

Expect 26.04, x86_64 or aarch64, a nonzero user ID and a runtime directory
such as `/run/user/1000`. If it is blank, sign in directly as the intended
user over SSH or at the console. Check [resource estimates](getting-started.md#what-you-need).

## Install packages

Complete [Install host tools](ubuntu.md#install-host-tools) for Git, GitHub CLI
and uv, then return here **before the Docker installation section**.

```sh
sudo apt-get install -y podman passt uidmap fuse-overlayfs dbus-user-session iproute2
podman --version
command -v pasta
grep "^$(id -un):" /etc/subuid /etc/subgid
ip -4 route show default
ip -o -4 addr show
```

If apt cannot locate Podman, enable Ubuntu's Universe component with
`sudo apt-get install -y software-properties-common`, `sudo add-apt-repository universe`
and `sudo apt-get update`, then retry. Expect version 5 or later, a pasta
executable and a subordinate range for this user in each file. If either range
is missing, have the administrator allocate non-overlapping subordinate UID
and GID ranges before initializing Podman. Use a fresh login after allocation.

Find the interface after `dev` on the default route. It needs an IPv4 address
in 10.0.0.0/8, 172.16.0.0/12 or 192.168.0.0/16 for OpenShell callbacks.
For a public-only interface, provision a host on a private subnet or use Docker.

## Enable the user socket

```sh
systemctl --user enable --now podman.socket
systemctl --user is-active podman.socket
echo "unix://$XDG_RUNTIME_DIR/podman/podman.sock"
podman --url "unix://$XDG_RUNTIME_DIR/podman/podman.sock" info --format '{{.Version.Version}} {{.Host.Security.Rootless}} {{.Host.RootlessNetworkCmd}}'
```

Expect `active`, a local socket such as `unix:///run/user/1000/podman/podman.sock`,
and a version followed by `true pasta`. If the bus is unavailable, reconnect
after installing the packages. For `false`, check your user and socket. For
another network mode, check existing containers.conf overrides with the host
administrator before changing shared settings. Use a fresh host if necessary.

Keep the [Podman API](https://docs.podman.io/en/v5.7.0/markdown/podman-system-service.1.html)
private to your user. If the workload must survive the last SSH logout, enable
lingering with `sudo loginctl enable-linger "$USER"` on an authorized host.
Check with `loginctl show-user "$USER" -p Linger`. This keeps your user service
manager running outside login sessions. Undo with `sudo loginctl disable-linger "$USER"`
when no user services need it.

## Continue with deployment

Return to the checkout and [rerun preflight for Podman](install.md#run-preflight-checks).
Once it passes, remote users can [start tmux](remote.md#keep-the-session-alive). Choose the Podman row in
both preflight and configuration. Confirm `spec.gateway.target.podman.engine`
matches the printed socket. Build, plan, verify and stop using the same CLI as
Docker. Keep the user socket active across restarts.

If a build fails on a named context or repository digest, record the Podman
version and failing step. Stop before apply and check the
[remaining validation gaps](agent-configs.md#podman-assessment). Avoid switching
to a rootful service or substituting a tag for the verified digest.
