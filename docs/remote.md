# Remote Ubuntu over SSH

Start with an Ubuntu 24.04 (Docker) or 26.04 (Podman) server, its address, a non-root login with
`sudo` and the initial password or SSH key supplied by its administrator.
You need SSH access from your computer, normally TCP 22. Keep the dashboard,
gateway and agent ports off the public network. All builds, commands and
artifacts stay on the server.

![Local browser and terminal reach Ubuntu through separate SSH connections](assets/remote.svg)

## Connect from your computer

**Local computer · Terminal 1.** Use macOS or Linux OpenSSH in Bash or zsh.
If your shell is fish, run `bash` in each local terminal first.
Set these two variables in each new local terminal. Replace the example values
with the login name and DNS name or IP supplied to you.

```sh
SERVER_USER=ubuntu
SERVER_HOST=server.example.org
ssh -V
ssh "$SERVER_USER@$SERVER_HOST"
```

Before accepting a new host key, compare the displayed fingerprint with the one
from the server console or administrator over a trusted channel. Stop on a
mismatch. If you have a supplied private key, keep it on your computer and use
the following login instead, substituting its actual path.

```sh
chmod 600 "$HOME/.ssh/toolkit-server"
ssh -i "$HOME/.ssh/toolkit-server" "$SERVER_USER@$SERVER_HOST"
```

If your server uses a nonstandard SSH port, add `-p PORT` before the destination
in **each** SSH command below. To check your location after logging in, run
`hostname`, `whoami` and `pwd`. Expect the server, your login and its home directory.

### Set up a key after a password login

Skip this if key login works already. Keep the original session open.
In **another local terminal** set the two variables again. Choose a new
filename if `toolkit-server` exists. Never overwrite a working key pair.

```sh
mkdir -p "$HOME/.ssh"
chmod 700 "$HOME/.ssh"
ssh-keygen -t ed25519 -f "$HOME/.ssh/toolkit-server" -C "toolkit server login"
cat "$HOME/.ssh/toolkit-server.pub" | ssh "$SERVER_USER@$SERVER_HOST" 'umask 077 && mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys'
ssh -i "$HOME/.ssh/toolkit-server" "$SERVER_USER@$SERVER_HOST"
```

Choose a passphrase. Only the `.pub` file goes to the server. Confirm that the
second login works before closing the first. If password login is disabled and
you have no key, install the public key through the administrator's console.

### Save a short name

**Local computer.** In `nano ~/.ssh/config` add this block once. Substitute the
real values and omit `IdentityFile` if your standard key already works.
Use an unused alias. Save with Ctrl+O, Enter, Ctrl+X.

```text
Host toolkit-lab
    HostName server.example.org
    User ubuntu
    Port 22
    IdentityFile ~/.ssh/toolkit-server
```

```sh
chmod 600 "$HOME/.ssh/config"
ssh toolkit-lab
```

**Remote server · Terminal 1.** [Clone the repository](getting-started.md#get-the-code)
in the server home directory. Before installing any project dependencies,
[run preflight](install.md#run-preflight-checks) on the server.

```sh
bash scripts/preflight_checks.sh
```

If anything is missing, use [Docker on Ubuntu 24.04](ubuntu.md) or
[rootless Podman on Ubuntu 26.04](podman.md). Reconnect with `ssh toolkit-lab`
after changing groups. Return to the checkout and repeat the
[check for your chosen engine](install.md#run-preflight-checks) until it passes.
Keep the engine socket local to the server. Leave your laptop's Docker context unchanged.

## Keep the session alive

**Remote server · Terminal 1.** Once preflight passes, use tmux for long
builds and evaluations. If `tmux -V` fails, install it with `sudo apt-get install -y tmux`.

```sh
tmux new -s toolkit
```

A status bar appears. Work in this shell. To leave it running, press Ctrl+B,
release both keys, then press D. After reconnecting, run `tmux ls` followed by
`tmux attach -t toolkit`. Read the current output before issuing more commands.
If the connection drops, reattach first. Starting a second evaluation could
interfere with the same workspace. A server reboot also ends tmux sessions.

1. In tmux run `cd "$HOME/nvidia-agent-toolkit-101"` and [install NemoClaw](install.md#install-nemoclaw). Use the server's Linux bundle.
   If you need a browser for GitHub CLI authorization, open the displayed
   device URL on your own computer and enter the code from the server.
2. Follow [first deployment](first-run.md) on the server. Create `.env` there
   with restricted permissions. Do not upload your laptop's credentials.
3. As soon as `agent-stack up --web` prints the dashboard URL, use Terminal 2 below.
   Leave Terminal 1 available for `up`, `status`, `connect` and evaluations.

## Open the private viewer

**Local computer · Terminal 2.** Start an [OpenSSH local forward](https://man.openbsd.org/ssh.1#L).

```sh
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8090:127.0.0.1:8090 toolkit-lab
```

A quiet terminal is normal. Leave it open. SSH accepts connections from your
laptop's loopback interface and sends them to the server's loopback interface.
**Local browser** — open [the dashboard](http://127.0.0.1:8090/) and
[the guides](http://127.0.0.1:8090/docs/). No public web port is required.

If port 8090 is busy locally, change only the first port.

```sh
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18090:127.0.0.1:8090 toolkit-lab
```

Use [port 18090](http://127.0.0.1:18090/) and its **Documentation** link.
For the standalone docs preview, run `uv run agent-stack docs` on the server
and substitute `127.0.0.1:8091:127.0.0.1:8091` in the tunnel command.

| Symptom | What to do |
| --- | --- |
| Permission denied on SSH login | Check host, user, key filename and file permissions. Ask the administrator to check your public key. |
| Address already in use | Use the alternate local port above or close your previous tunnel. |
| Connection refused in Terminal 2 | In Terminal 1 run `curl -I http://127.0.0.1:8090/`. If it fails, start `uv run agent-stack web` in the checkout. |
| Administratively prohibited | Ask the server administrator whether forwarding is allowed. Keep the viewer private. |
| Disconnected during evaluation | Reconnect and reattach to tmux. Follow [interrupted runs](operations.md#interrupted-runs) if the job ended unexpectedly. |

## Finish and return

If retiring the server, follow [teardown and uninstall](cleanup.md) in the
SSH session while the sandbox is running and idle. For a pause, continue below.

**Remote server.** Exit interactive Hermes first, let any evaluation finish and
run `uv run agent-stack down` in the checkout. This retains the managed gateway,
files and reports. Detach from tmux and log out. A rented machine may still incur
charges while running. Check your provider's storage policy before stopping it.

**Local computer.** Press Ctrl+C in Terminal 2 to close only the tunnel.
Next time, reconnect with `ssh toolkit-lab`, reattach to tmux, change to the
checkout if necessary, run `uv run agent-stack up --web` and reopen the tunnel.
