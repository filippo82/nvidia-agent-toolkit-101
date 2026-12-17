# First deployment

Start in the checkout on the **deployment host**, after [installation](install.md).
For SSH, use the server shell for commands and your local browser for links.
Each block is a checkpoint. Stop on an error and use [troubleshooting](operations.md#troubleshooting)
before continuing.

## Initialize configuration

Choose the **same row as preflight** and run the command from the checkout root.

| Engine | Command |
| --- | --- |
| Colima profile `toolkit` | `uv run python scripts/init_config.py --engine docker --context colima-toolkit` |
| Docker Desktop | `uv run python scripts/init_config.py --engine docker --context desktop-linux` |
| Ubuntu Docker | `uv run python scripts/init_config.py --engine docker --context default` |
| Ubuntu rootless Podman | `uv run python scripts/init_config.py --engine podman` |

The [initializer](../scripts/init_config.py) creates missing files with
owner-only permissions. It preserves existing files and stops on a conflicting
selection. Expect three `Created` or `Kept` messages and the engine socket.
A later rerun cannot move an existing deployment between engines.

| File | What you control |
| --- | --- |
| [nemoclaw.yaml](agent-configs.md) | Gateway, provider, sandbox image, [network and filesystem policy](policies.md), Hermes and Relay |
| [toolkit.yaml](configuration.md) | Pinned builds, Switchyard routes, optional prices and Gym settings |
| `.env` | Local provider credential, ignored by Git |

```sh
uv run agent-stack configure
grep 'engine:' nemoclaw.yaml
grep 'engine:' .runtime/nemoclaw/agent-toolkit-101/deployment.preview.yaml
```

With the example project name, both lines must match the socket printed by the
initializer. For a custom project, use the preview path printed by `configure`.
The preview has a placeholder image digest. Edit only the source files above.
For Podman compare the socket with [the user service](podman.md#enable-the-user-socket).

**If the socket matches**, continue to [hosted inference](#configure-hosted-inference).
For an optional credential-free viewer, [open the sample](routing.md#open-the-sample).

### Choose the Docker socket

Skip this section if the initializer recorded your socket. For an existing
Docker file without a socket, set
`spec.gateway.target.docker.engine` in **`nemoclaw.yaml`** once on the
Docker host. This [native NemoClaw setting](https://docs.nvidia.com/nemoclaw/v1/usage)
selects the engine for the managed gateway and sandbox. The toolkit uses
the same socket for local builds, the viewer, Gym and the verifier.
The setting persists across terminals, including fish, bash and zsh.
It leaves the default context for other Docker projects alone.

**1. Find the socket.** Run `docker context ls`. Choose the engine you
prepared, even if another row has the active-context star. Run the matching
command below, substituting your actual context name if different.

| Docker host | Command to print the endpoint |
| --- | --- |
| Mac, Colima profile `toolkit` | `docker context inspect colima-toolkit --format '{{.Endpoints.docker.Host}}'` |
| Mac, default Colima profile | `docker context inspect colima --format '{{.Endpoints.docker.Host}}'` |
| Mac, Docker Desktop | `docker context inspect desktop-linux --format '{{.Endpoints.docker.Host}}'` |
| Ubuntu, local or over SSH | `docker context inspect default --format '{{.Endpoints.docker.Host}}'` |

For SSH, run this **on the server**. A standard Ubuntu installation usually
prints `unix:///var/run/docker.sock`. The toolkit requires a local Unix
socket. If you see `ssh://` or `tcp://`, select a local context on the host
that actually runs Docker. For an existing deployment, keep its original
engine and socket. Changing the address cannot move a sandbox or its data.

**2. Edit the existing gateway.** Run `nano nemoclaw.yaml`. Find `docker:`
under `spec → gateway → target`. Add or uncomment one `engine:` line aligned
with `port:` (eight spaces in the example). Paste the entire address printed
above, including `unix:///`. Use the literal path. Shell variables, `~` and
context names do not expand in this field.

For example, a Mac user named `alex` with the Colima profile `toolkit` would
have this section. Keep the rest of the file, including the other keys
under `spec`. Avoid adding a second `spec`, `gateway` or `engine` key.

```yaml
spec:
  gateway:
    management: managed
    target:
      docker:
        engine: unix:///Users/alex/.colima/toolkit/docker.sock
        port: 17671
```

Save with Ctrl+O, Enter, then exit with Ctrl+X. The port belongs to the
OpenShell gateway. Keep it separate from the socket address.

**3. Verify the selection.** Rerun the [initializer](#initialize-configuration)
to create any missing companion files. Replace the example address below with the
same value you pasted into the YAML. Expect a Docker server version of 28
or newer. If the connection fails, start that Colima profile, Docker Desktop
or the Ubuntu Docker service and check the socket again.

```sh
docker --host unix:///Users/alex/.colima/toolkit/docker.sock version --format '{{.Server.Version}}'
uv run agent-stack configure
```

Open the preview file printed by `configure` and compare the `engine:`
line with your chosen socket. With the default project name, run
`grep 'engine:' .runtime/nemoclaw/agent-toolkit-101/deployment.preview.yaml`.
If it differs, correct the source YAML and rerun `configure`. The preview
is regenerated on each run.

## Configure hosted inference

1. Sign in to [NVIDIA's API catalog](https://build.nvidia.com/). Open the
   [efficient model](https://build.nvidia.com/nvidia/nemotron-3-nano-omni-30b-a3b-reasoning)
   and the [capable model](https://build.nvidia.com/nvidia/nemotron-3-ultra-550b-a55b).
   Check that both are available to your account, review applicable terms and
   quota, and use the API key creation control on the hosted API page.
   Store the key in a password manager. Model availability can change.
2. On the deployment host, run `nano .env`. Put the key after `NVIDIA_API_KEY=`
   on a single line. Fabric creates the agent's
   separate credential. Save with Ctrl+O, Enter, Ctrl+X. Keep keys out of
   command arguments, screenshots, Git and both YAML files.
3. Run `nano toolkit.yaml`. Leave the default model IDs alone if both are
   available. Otherwise follow [provider selection](configuration.md#inference-and-routing).
   An exported nonempty `NVIDIA_API_KEY` takes precedence over `.env`. Use
   `set -e NVIDIA_API_KEY` in fish or `unset NVIDIA_API_KEY` in bash or zsh
   to select the file in this shell.

If you intend to compare costs later, review the [Switchyard use case](routing.md#prepare-a-real-comparison)
before the first build. The default deployment needs no prices.

The following checks do not send a model prompt. The doctor checks that
a credential reference resolves. Only a real request verifies quota and access.

```sh
uv run agent-stack doctor
uv run agent-stack configure
```

Expect passing engine checks followed by `NemoClaw 0.1.0`,
the exact socket you entered in `nemoclaw.yaml` and
`credential references available`. Stop before building if the socket differs.

## Build and inspect

```sh
uv run agent-stack build
```

Allow time for the first downloads. Three custom images are built on this host.
The agent extends NVIDIA's Hermes image with the pinned Hermes release, locked
dependencies and plugins. Gym and the restricted Python verifier are separate
images. The official gateway, sandbox runtime, supervisor and viewer are reused.
Nothing needs to be pushed to a registry.

Expect a `Deployment:` path ending in `deployment.yaml`. With the default project
inspect it locally. In `less` use Space to advance and Q to quit.

```sh
less .runtime/nemoclaw/agent-toolkit-101/deployment.yaml
uv run agent-stack plan
```

Look for your endpoint and credential **variable name**, an agent image with a
real `@sha256` digest, a managed gateway and the `toolkit-hermes` sandbox.
Expect `create` entries on first use. Some gateway and Fabric checks are
deferred until apply. An unchanged deployment can show `No deployment changes`.
If a resource would be replaced or deleted, stop and review
[how to change a deployment safely](operations.md#change-configuration-and-recreate).

## Start and check readiness

Starting creates resources on the selected engine. To disable
[NemoClaw usage telemetry](https://docs.nvidia.com/nemoclaw/v1/install)
in this session, run `set -gx NEMOCLAW_DISABLE_TELEMETRY 1` in fish or
`export NEMOCLAW_DISABLE_TELEMETRY=1` in bash or zsh before applying.

```sh
uv run agent-stack up --web
bash scripts/verify_deployment.sh
```

Startup plans again before applying. Look for `Hermes ready` and the dashboard
URL. The [verification script](../scripts/verify_deployment.sh) runs
`uv run agent-stack status`. Look for the sandbox and this message.

```text
Hermes idle, baseline and routed available, Switchyard configured, accounting ready.
```

The temporary API forward closing after the check is normal. The agent remains
running. The status check verifies the installed revision, aliases, approval
configuration, routing plugin and accounting observer. It cannot verify hosted
responses. A working dashboard alone says nothing about the agent's health.

### Inspect the loaded policy

The script then prints OpenShell's base and full policies for your sandbox.
For the supplied example, compare the output with [the access table](policies.md#what-the-example-permits).
Check user 10001, the read/write grants for `/sandbox` and `/tmp`, the Landlock
requirement and the absence of general egress grants in the base policy.
Find the provider endpoint in the effective policy. If a grant is unexpected,
stop and [review the source and applied rules](policies.md#review-apply-and-verify)
before sending prompts. Reading policy shows configuration. The optional
smoke test below exercises enforcement.

Open [the dashboard](http://127.0.0.1:8090/) and [integrated guides](http://127.0.0.1:8090/docs/).
For remote deployments [start the SSH tunnel](remote.md#open-the-private-viewer)
on your laptop first. The viewer shows saved data, including an illustrative
sample. Gym and the verifier start only during evaluation.

**Deployment is complete.** You can [stop here](#stop-and-come-back), talk to
Hermes or explore the [Switchyard use case](routing.md).

## Try the agent and check the integration

**From here, prompts and evaluation commands use provider quota.** For an
interactive exercise, follow [talk to Hermes](hermes.md). Exit the session
before running the smoke test. Keep other users and scheduled tasks off the
evaluation workspace. Save any personal work outside `/sandbox/work` first.

```sh
uv run agent-stack eval --smoke
```

This sends requests to both aliases, uses a sandboxed tool and checks fresh
routing and network-denial evidence. Look for this final line.

```text
Sandboxed tools, two API aliases, routing telemetry and stable Hermes process verified.
```

Smoke produces no Gym report. If it times out, [check native work](operations.md#interrupted-runs)
before trying anything else.

## Stop and come back

For [permanent removal](cleanup.md#reset), leave the sandbox running and idle
so the helper can export your files. To pause and return later, run the following.

```sh
uv run agent-stack down
```

Expect a message confirming retained storage. Close any SSH tunnel with Ctrl+C.
Keep the checkout, engine and state. To return in the same environment
use `uv run agent-stack up --web` and `uv run agent-stack status`. Reopen
the tunnel if needed. For reports alone run `uv run agent-stack web`.
See [operations](operations.md) for backups and changes.
