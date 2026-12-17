# Sandbox policies

Edit [nemoclaw.yaml](../nemoclaw.yaml.example) on the deployment host. The
example selects `spec.policies.restricted` using the sandbox's
`network.policyRef`. NemoClaw places filesystem, process, Landlock and
outbound network settings in the **same policy**. OpenShell enforces it.
Changes to a generated file under `.runtime` disappear on the next render.

## What the example permits

The empty `network_policies: {}` allows no general outbound destinations.
NemoClaw adds the selected inference provider’s endpoint for harness executables.
With the example this is NVIDIA’s hosted API at `integrate.api.nvidia.com`.
A provider grant does not give arbitrary tools unrestricted internet access.
Hermes command approvals and OpenShell policy are independent checks.

The agent runs as user and group `10001`. Landlock is a hard requirement.
These are paths **inside the sandbox**. A grant does not mount a host directory,
create a path, bypass Unix permissions or retain a file after sandbox deletion.

| Access | Path | Why the example includes it |
| --- | --- | --- |
| Read | `/bin`, `/sbin`, `/usr` | Executables, utilities and installed files |
| Read | `/lib`, `/lib64` | Dynamic loader and shared libraries |
| Read | `/etc` | Runtime configuration, certificates, generated pricing and Switchyard files |
| Read | `/opt`, `/app` | Fabric, Hermes, plugins and application files |
| Read | `/proc` | Process information available to the sandbox |
| Read | `/dev/urandom` | Randomness for runtime libraries |
| Read and write | `/sandbox` | Agent state, workspace, conversations and traces |
| Read and write | `/tmp`, `/home/node` | Temporary files and user-level runtime state |
| Read and write | `/dev/null` | Discarded command output |
| Read and write | `/dev/pts`, `/dev/ptmx` | Interactive terminal devices |

`include_workdir: true` also includes the working directory. OpenShell may
add runtime paths of its own. The host viewer stays on loopback and Gym and
the grader run separately with container networking disabled.

## Allow one HTTPS destination

This is an optional example. Review whether the tool needs access before
enabling it. In `spec.policies.restricted`, replace only the empty
`network_policies` line with this mapping at the same indentation.

```yaml
      network_policies:
        documentation:
          name: documentation
          binaries:
            - path: /usr/bin/curl
          endpoints:
            - host: docs.nvidia.com
              port: 443
              protocol: rest
              access: read-only
              enforcement: enforce
```

This grants the specified executable read access to the named destination.
It does not add other hosts used by redirected pages. Remove the rule and
restore `network_policies: {}` to revoke it. Keep `example.com` blocked.
The existing smoke check requires a fresh supervisor denial for that host.

## Change disk access or select another policy

To keep two configurations, copy the entire `restricted` mapping below it,
name the copy `with-cache`, and edit only the copy. For an image with an
existing, user-writable `/var/cache/toolkit` directory, append
`- /var/cache/toolkit` to its `filesystem_policy.read_write` list. Keep the
existing entries. To use a directory beneath `/sandbox`, the example already
allows writes there. Avoid widening access to a parent such as `/var`.

Select the new definition by editing the existing sandbox network section.

```yaml
      network:
        policyRef: with-cache
```

An unused definition grants nothing. A native inline `network.policy.explicit`
or isolated tier with grants is also supported. Choose one selection style.
A preset can change filesystem and process defaults. Review the full
[NemoClaw policy guide](https://docs.nvidia.com/nemoclaw/v1/sandbox-network)
before switching. Keep the directories needed by the harness readable.

## Review, apply and verify

Finish any interactive or evaluation work first. For an existing stopped
sandbox, resume it with the original settings first. After a policy-only edit,
reuse the built images. Replace the example project and sandbox names below
if you changed them.

```sh
uv run agent-stack configure
less .runtime/nemoclaw/agent-toolkit-101/deployment.preview.yaml
uv run agent-stack plan
```

Check the selected policy name, every grant and the proposed actions.
Network-only updates can close existing connections. Filesystem, process
or Landlock changes require replacement. If the plan reports replacement
or deletion, stop. [Back up](operations.md#backup-and-recovery-limits)
and [create a separate project](configuration.md#separate-projects). The CLI
does not authorize a destructive replacement during normal startup.

For an accepted in-place update, apply and inspect the loaded revision.

```sh
uv run agent-stack up
uv run agent-stack status
STATE=.runtime/nemoclaw/agent-toolkit-101/state
nemoclaw osh --state-dir "$STATE" -- policy get toolkit-hermes --base
nemoclaw osh --state-dir "$STATE" -- policy get toolkit-hermes --full
```

Compare the base rules with the full policy including provider entries.
If the update fails, keep the state directory, restore the previous YAML
and review a fresh plan. Avoid direct OpenShell policy edits because they
can drift from managed state. The optional [smoke test](evaluation.md#live-smoke)
also exercises routing and consumes provider quota.
