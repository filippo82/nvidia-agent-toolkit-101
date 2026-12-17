# Shutdown, teardown and uninstall

Choose the outcome you want before running a command. **If you plan to
destroy a workload, leave it running and idle.** The readiness check needs
a live sandbox even if you skip the backup.

| Goal | Start here | What stays |
| --- | --- | --- |
| Continue later | [Pause](#pause) | Gateway, sandbox files, images and reports |
| Start a fresh experiment | [Reset](#reset) | Backups, local settings and retained gateway storage |
| Retire this project | [Uninstall](#uninstall) | Personal files and shared tools. Bundle removal is optional |
| Reclaim a dedicated machine | [Complete cleanup](#complete-cleanup) | Anything you choose to keep after manual review |

If you only ran `uv run agent-stack docs`, press Ctrl+C in that terminal.
For a sample dashboard without an agent, use [pause](#pause) to stop the viewer.
Neither case requires workload destruction.

## Identify the deployment

Use the **original checkout on the deployment host**, as the user who installed
and deployed it. Over SSH, [reattach to the server session](remote.md#keep-the-session-alive).
Save these instructions on GitHub or open the standalone guides before stopping
the dashboard. Leave other terminals, automation and scheduled tasks idle.

- **Mac with Colima** — start the original profile if stopped. For the guide's
  profile use `colima start --profile toolkit --activate=false`.
- **Docker Desktop** — open the application and wait for the engine to start.
- **Ubuntu Docker** — check `docker info` as your login user.
- **Ubuntu rootless Podman** — check the [user socket](podman.md#enable-the-user-socket)
  in the original user's session. This engine is experimental.

Keep the original Python environment, matching NemoClaw bundle and build
available. The [helper](../scripts/cleanup.sh) uses the checkout's
`.venv/bin/python` without synchronizing dependencies. If missing, restore the
original revision and follow [Python setup](install.md#set-up-the-projects-python-environment).
Run from the checkout root without sudo.

```sh
bash scripts/cleanup.sh --help
bash scripts/cleanup.sh
```

The default is a **read-only preview**. Match the project, UID, engine socket
and viewer to your deployment. The local applied and stopped markers describe
recorded state. With a local UID, `labeled_resources` lists containers, volumes
and networks carrying that UID on the selected socket. These are leads for
manual review. Check live work separately. If the selected configuration is
missing, inventory lists the local project directories and skips the engine.

For [alternate configuration files](configuration.md#separate-projects), add
both flags to **every** project cleanup command, as shown here.

```sh
bash scripts/cleanup.sh --config nemoclaw.local.yaml --toolkit toolkit.local.yaml --stop
```

For `agent-stack`, put both flags before the subcommand. The remaining
examples use the default files and project name. Replace `agent-toolkit-101`
in paths if you changed `metadata.name`.

## Pause

Exit interactive Hermes and wait for evaluations to finish. If a request timed
out, [check for unfinished work](operations.md#interrupted-runs) first.
Preview the operation, then run the second command to apply it.

```sh
bash scripts/cleanup.sh --stop
bash scripts/cleanup.sh --stop --apply
```

This uses `agent-stack down`. It stops the project's viewer and pauses the idle
sandbox. A stop failure can leave the viewer off while the sandbox is running.
Check `uv run agent-stack status` for a deployed agent. Expect a stopped
workload. Repeat the inventory to check that the viewer is gone.

Close the SSH tunnel with Ctrl+C on the laptop. If the Colima profile is
dedicated to this project, you can now run `colima stop --profile toolkit`.
A remote server continues running until you stop it through its provider.

To return, restart the same engine and run the following on the deployment host.

```sh
uv run agent-stack up --web
uv run agent-stack status
```

Reopen the [SSH tunnel](remote.md#open-the-private-viewer) if needed.

## Reset

For an independent experiment, the safest option is to [create a separate
project](configuration.md#separate-projects) with a new name and UID. You
can validate it before retiring the original. To retire the original, follow
the steps below from its checkout.

### Verify backups and plan removal

**Destruction deletes the sandbox's writable layer and live conversations.**
If already stopped, resume the unchanged project with `uv run agent-stack up`.
Check that the workload is idle and that nobody else uses the managed gateway.
If you need any data, finish the [manual export and backup checks](operations.md#backup-and-recovery-limits)
and store important data outside this checkout. Back up databases separately.
For a disposable sandbox, you can omit the manual export. Still check the
deployment UID and removal plan below.

```sh
uv run agent-stack status
bash scripts/cleanup.sh --destroy
cat .runtime/nemoclaw/agent-toolkit-101/uid
less .runtime/nemoclaw/agent-toolkit-101/deployment.yaml
```

Compare the UID with `metadata.uid` in the resolved file. Press Q to exit
`less`. The helper preview inspects local records and the viewer. For the
actual resource list, review the native removal plan before applying.

```sh
nemoclaw plan --destroy --state-dir .runtime/nemoclaw/agent-toolkit-101/state
```

Stop if any resource is unexpected or the plan cannot be verified. Never
delete a state directory or bypass a fingerprint check to clear a failure.

### Retire the workload

Replace `DEPLOYMENT_UID` manually with the exact UID you just verified.
**Choose one of the two options below.** Applying either is irreversible.
There is no further prompt.

**Keep a verified export (default).** Run this after reviewing the plan.

```sh
bash scripts/cleanup.sh --destroy --apply --confirm DEPLOYMENT_UID
```

The helper delegates to [agent-stack destroy](operations.md#explicit-removal).
It checks the applied deployment, plans removal, checks readiness and idle
status, and verifies a new private export of regular files by SHA-256.
A failed verification blocks destruction. On success, the helper stops the
identified auto-removing viewer and reports the backup path under
`artifacts/backups/`. Keep that export private.

**Skip the export for a disposable sandbox.** Only use this option if you can
lose all files and conversations in `/sandbox`. Preview it first.

```sh
bash scripts/cleanup.sh --destroy --skip-backup
```

Expect a warning about discarding sandbox data. To proceed without a new
backup, run the following command.

```sh
bash scripts/cleanup.sh --destroy --skip-backup --apply --confirm DEPLOYMENT_UID
```

This skips only the download and checksum verification. The deployment,
UID, removal plan and idle checks still run. Existing backups stay on disk.
Use the default if you need to recover any data after teardown.

### Verify removal

Rerun inventory and the native removal plan. Expect no applied workload, no
viewer and no further resource changes. **Retained resources can remain**.
If destruction succeeded but the viewer stop failed, retry `--stop --apply`.
If the native operation was interrupted, keep the bundle and state together.
Inspect the same native plan and follow [NVIDIA's teardown recovery instructions](https://docs.nvidia.com/nemoclaw/v1/usage)
before any reapply. Never assume a timeout means the operation ended.

To start over, use a [new project](configuration.md#separate-projects) and
follow [first deployment](first-run.md). Reusing the original identity and
state can reuse the gateway's retained data.

## Uninstall

Complete [workload removal](#retire-the-workload) first for an applied project.
For a build that was never deployed, start here. Keep the local state, engine
and bundle until you finish inspecting retained resources.

### Remove project images

Review the listed tags and IDs against the last build record in
`.runtime/nemoclaw/agent-toolkit-101/build.json`. Verify that no other
checkout depends on those tags. Use the UID from the same project's `uid` file.

```sh
bash scripts/cleanup.sh --remove-images
bash scripts/cleanup.sh --remove-images --apply --confirm DEPLOYMENT_UID
bash scripts/cleanup.sh --remove-images
```

Expect no matching tags on the final preview. The helper targets only the
recorded agent, Gym and verifier tags on the original socket. It refuses
changed IDs and containers using the images. It never forces removal or
prunes the engine. Other tags can keep the underlying layers. Earlier builds,
official images and shared caches remain. If interrupted, preview again.

### Review retained resources

NemoClaw can retain gateway data, keys, volumes and networks. If you want to
remove these, complete [the manual review](#complete-cleanup) **before**
uninstalling NemoClaw. Keep the CLI if you still need to inspect or recover
any project.

### Find installed NemoClaw versions

Run this before upgrading or removing a bundle. It needs Python 3 and works
without a running engine or an Agent Config.

```sh
bash scripts/cleanup.sh --list-nemoclaw
```

`pinned_version` is the release required by this checkout. `bundle_versions`
maps each local `vMAJOR.MINOR.PATCH` directory under
`~/.local/opt/nemoclaw/` to its full path. An empty map means no matching
directories were found. This inventory skips symlinks and does not verify
or run any of the binaries. Add `--json` for automation. To check which
installation your shell uses, run `command -v nemoclaw`.

### Optional NemoClaw removal

The bundle is shared by a login user across checkouts. Keep it by default.
This operation works independently of the selected Agent Config. It checks
all project directories under this checkout's `.runtime/nemoclaw/`.
It cannot discover users in other checkouts, terminals or automation.

```sh
bash scripts/cleanup.sh --uninstall-nemoclaw
```

Check `bundle` against the [version inventory](#find-installed-nemoclaw-versions).
The helper targets only this checkout's pinned version. Check `fish_path` for
the exact directory that will be removed from fish. Confirm no other project
needs this version and no lifecycle operation is running.
The installer records version, platform, directories, links and SHA-256 file
checksums in `.agent-toolkit-101.manifest` after release verification.
A missing or changed manifest or unexpected content blocks automatic removal.
If native state remains, applying also requires an empty removal plan for
each such project. Keep its original engine reachable.

Run these commands only when **all** checks are satisfied. Replace
`VERSION_TAG` with the exact `pinned_version` from the preview, including
the leading `v`.

```sh
bash scripts/cleanup.sh --uninstall-nemoclaw --apply --confirm VERSION_TAG --confirm-unshared
bash scripts/cleanup.sh --uninstall-nemoclaw
```

Expect the second command to report the bundle absent. This removes its
bundled OpenShell, OpenTofu and providers together. Other versions and
independent tools remain installed.

**Older or modified installation?** Never fabricate a manifest. Identify the
original installation with `command -v nemoclaw` and `nemoclaw --version`.
Use the original package manager if applicable. For an unmarked manual
bundle, review its entire version directory, verify its ownership and back
it up. Move just that directory to a private location outside PATH, verify
other projects still work, then discard the copy only when safe.

### Check PATH after uninstall

**Fish.** After successful bundle removal the helper uses fish to erase
only the exact `fish_path` entry added by `fish_add_path` in the universal
`fish_user_paths` variable. Other versions and the order of unrelated paths
are preserved. Previews, stops and workload destruction leave PATH alone.
Check the `fish_user_paths` result in the uninstall output.

- `removed` means fish removed the matching entry.
- `absent` means no matching persistent entry was found.
- `manual` means the bundle is gone but fish cleanup needs review. This can
  happen when fish is unavailable or a global variable hides the universal one.
  In fish, run `set --show fish_user_paths`. Find the exact `fish_path` in
  the **universal** list. If it is entry 3, for example, run
  `set -eU fish_user_paths[3]`. Check the list again.

**Startup files.** The helper leaves these untouched. If you added a line to
`~/.bashrc`, `~/.zshrc` or `~/.config/fish/config.fish`, remove only the line
for this bundle. Use `bash scripts/install_nemoclaw.sh --show-path` to identify
the pinned entry. Open a new terminal and run `command -v nemoclaw`. Expect
no output or the path of a different installation.

## Complete cleanup

These steps are manual and optional. On shared hosts stop at any uncertainty.

1. Before uninstalling the bundle, rerun the native removal plan. Require
   **no resource changes**. Save its list of retained resources. Confirm the
   UID is unique across all projects and the engine socket matches inventory.
2. Inspect objects on that socket. In Bash or zsh replace `SOCKET_URI` with
   the full `unix:///` address and `DEPLOYMENT_UID` with the verified UID.

   ```sh
   socket='SOCKET_URI'
   owner='label=nemoclaw.nvidia.com/uid=DEPLOYMENT_UID'
   docker --host "$socket" container ls -a --filter "$owner"
   docker --host "$socket" volume ls --filter "$owner"
   docker --host "$socket" network ls --filter "$owner"
   ```

   On rootless Linux use `podman --url "$socket"` instead of
   `docker --host "$socket"` for each command. Compare **every** result to
   the retained list. Stop if any container is running, the names differ or
   another project uses a resource. Follow [NVIDIA's platform-specific removal
   procedure](https://docs.nvidia.com/nemoclaw/v1/usage#removing-retained-resources)
   only after verifying backups. Repeat the inventory to confirm removal.
   Deleting gateway storage permanently loses its database and keys. Use
   a fresh identity and state directory for future deployments.
3. Finish [optional bundle removal](#optional-nemoclaw-removal) while the
   checkout and engine are available. Revoke dedicated provider keys at the
   issuer. Removing a local credential file does not revoke a key.
4. Stop the documentation server and close SSH tunnels. Review `git status
   --short --ignored` locally. Save any needed configuration, reports, backups,
   uncommitted work and recovery state securely outside the checkout. The
   generated `web/docs/` and `.venv/` can be recreated. If retiring the entire
   checkout, remove only that reviewed folder from its parent after verifying
   the saved copies. Keep secrets out of Git.
5. For a dedicated Mac VM, check `colima list` and inspect **all** containers,
   images and volumes in the profile first. Only for a disposable profile
   named `toolkit`, run `colima stop --profile toolkit`, then
   `colima delete toolkit --data`. This also deletes the profile's container
   data, including any unrelated images and volumes.
   Leave shared Docker Desktop, Docker Engine, Podman, uv and Git installations
   alone. For a dedicated remote VM, review the provider's disk and billing
   settings before releasing the instance.

## Automation and failures

Select one action per invocation. Omitting `--apply` always previews.
`--json` emits an object with `action`, `apply`, `changed`, `notes`,
`exit_code` and available resource identities. For `--destroy`, `skip_backup`
records your choice. A successful export reports its path in `backup`.
Exit 0 means success, including
nothing to do. Exit 1 blocks the operation or reports an execution failure.
Invalid arguments exit 2 with usage on stderr. Treat failed operations as
potentially partial, even when `changed` is false. Preserve the original
state, check the engine and run a new preview before retrying. Never pipe
a discovered UID directly into the confirmation flag.
