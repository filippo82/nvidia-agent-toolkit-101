# Migrate an existing installation

The CLI now deploys through NemoClaw exclusively. The offline converter reads
an old toolkit YAML file and writes **two new files**. It leaves your old files,
`.env`, running services, runtime directories and historical reports alone.

First identify the source in the checkout on the deployment host.

```sh
grep '^schema_version:' config.local.yaml
```

Substitute `config.yaml` if that is the file you used. An omitted version in
an old toolkit configuration means schema 1. If you already have a file with
`kind: NemoClawConfig`, it is native. Keep it and check its companion against
[the settings reference](configuration.md).

## Before leaving Compose

Skip this section for schema 2. Use the **original checkout and revision**
that still have the Compose manifest. Close interactive sessions and confirm
that all evaluation work has finished. Preserve the original source, YAML,
credentials, gateway data directory and reports in private storage. With the
old access service and sandbox still running, export to a fresh directory.
Change `toolkit-hermes` if your sandbox name differs.

```sh
mkdir -p artifacts/backups
backup="artifacts/backups/compose-$(date +%Y%m%d-%H%M%S)"
docker compose --env-file .runtime/compose.env exec -T access \
  openshell sandbox download toolkit-hermes /sandbox "/stack/$backup"
du -sh "$backup"
```

Check the exit status, inspect the export and compare hashes of important
files against their originals before relying on it. For example, if you have
`/sandbox/work/result.txt`, compare the first columns from these commands.

```sh
docker compose --env-file .runtime/compose.env exec -T access \
  openshell sandbox exec -n toolkit-hermes -- sha256sum /sandbox/work/result.txt
shasum -a 256 "$backup/work/result.txt"
```

Preserve a consistent backup of any databases separately. This export covers
sandbox files only. Store it securely since it may include credentials.
Use the **old CLI** and its original config to run `uv run agent-stack down`
when ready to stop. Docker Compose alone can leave sibling workloads running.
Keep that checkout available for rollback.

## Convert the settings

From the updated checkout, run `uv sync --locked`. Before copying any new
examples choose **one** source. For the Mac configuration called
`config.local.yaml`, run this command.

```sh
uv run agent-stack migrate --from config.local.yaml
```

For the old default file use `uv run agent-stack migrate --from config.yaml`.
You can supply an absolute source path from an older checkout. The converter
refuses to overwrite either destination. It needs no Docker engine or API key.

- **Schema 2** retains the project name. Use the same checkout, engine,
  account and retained UID for an existing managed project. If stopped,
  resume it on the old revision with its original settings first. The example
  zero UUID resolves to that UID when present. If the state or UID is missing,
  recover the original deployment directory before running commands.
- **Schema 1** uses a new project with the suffix `-nc`, current Hermes and
  plugin pins, and the bundled OpenShell. The old daemon storage and sandbox
  stay separate. For a name exceeding 40 characters, shorten the project in a
  private copy of the old YAML before converting.
- Both paths require one supported OpenAI-compatible client. The converter
  stops on custom native file overrides or unsupported client fields. Review
  those files and port their intent explicitly using the two new examples.
  Never drop a custom access restriction just to make conversion pass.

Inspect `nemoclaw.yaml` for the gateway, provider, credential variable name,
agent and [policies](policies.md). Check `toolkit.yaml` for pins, model IDs,
routes, evaluation settings and rates. Keep the provider credential in
`.env` or the host environment. Fabric generates the Hermes API token.

```sh
uv run agent-stack configure
uv run agent-stack doctor
uv run agent-stack build
uv run agent-stack plan
```

The first build is required for the new image layout. A different agent
digest can require sandbox replacement. The wrapper blocks replacement.
If the plan is safe, [start and check readiness](first-run.md#start-and-check-readiness).
Otherwise keep the old deployment, create a separate project and [restore
selected files](operations.md#backup-and-recovery-limits) after verification.
Historical reports stay readable. Resume unfinished campaigns only with
their original matching deployment, code and evaluation evidence.

## Separate projects

Keep both alternative filenames in the checkout root. For example, convert
an old configuration to two ignored files with these names.

```sh
uv run agent-stack --config nemoclaw.local.yaml --toolkit toolkit.local.yaml migrate --from config.local.yaml
```

For a **new** project change `metadata.name` in `nemoclaw.local.yaml` to an
unused name such as `toolkit-next`. Keep the zero UID and zero image digest.
Choose free ports, for example 17672 in `spec.gateway.target.docker.port`
and 8643 in the sandbox's `harness.settings.interfaces.api.port`.

```sh
uv run agent-stack --config nemoclaw.local.yaml --toolkit toolkit.local.yaml configure
uv run agent-stack --config nemoclaw.local.yaml --toolkit toolkit.local.yaml build
uv run agent-stack --config nemoclaw.local.yaml --toolkit toolkit.local.yaml plan
```

Repeat both global options before every subcommand, including `up`, `status`
and `down`. Projects in one checkout share reports and viewer port 8090.
Use separate checkouts for isolated reports. Run one viewer at a time.
