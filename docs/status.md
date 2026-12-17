# Validation and limits

The most thoroughly tested setup for [version 0.1.0](changelog.md) is
**Apple Silicon with Colima and Docker Engine 29.5.2**. The agent ran in
OpenShell with a local HTTP server supplying scripted model replies.
This checks how the components work together. Hosted inference, model
quality and provider charges still need separate verification.

## Choose a deployment host

| Environment | Verified | Still to verify |
| --- | --- | --- |
| [Apple Silicon with Colima](mac.md) | Preflight, installer, locked Python setup, local image builds, deployment, policy checks, tool use, a small Gym comparison, dashboard and shutdown | Hosted model calls, approvals during a real turn and a full evaluation campaign |
| [Docker Desktop on macOS](mac.md) | Setup instructions reviewed | End-to-end deployment |
| [Ubuntu with Docker](ubuntu.md) and [remote access over SSH](remote.md) | An Ubuntu 24.04 ARM64 VM with Docker already installed passed engine checks, Python setup, configuration and site build. The viewer served the sample and guides over an SSH tunnel | Fresh server setup, Linux bundle installation and the full agent deployment |
| [Ubuntu with rootless Podman](podman.md) | Simulated engine detection and configuration validation against the release schema | Native build, networking, deployment, evaluation and shutdown on Linux |

## What the checks cover

- **Installation.** The [installer](install.md#run-the-installer) verified
  release attestations and the archive checksum on Apple Silicon. The
  anonymous download and verification steps also passed against the real
  Apple Silicon release with a signed-out GitHub CLI. This check stopped
  before extraction. Offline tests cover invalid checksums, failed
  attestations, rate limits and preserving existing installations.
- **Agent and sandbox.** NemoClaw 0.1.0 managed OpenShell 0.1.10 and
  Hermes 1.0.4 with Relay 0.11.0 and Switchyard 0.4.0. The Colima check
  exercised both routes, terminal tools and a denied network request.
  Adding and removing an [HTTPS grant](policies.md#allow-one-https-destination)
  kept the same sandbox. A filesystem change proposed a replacement and
  the wrapper stopped before applying it. Destructive replacement remains
  untested.
- **Evaluation.** With scripted responses, one numeric task passed on both
  routes. Missing prices stayed unknown. The [dashboard sample](routing.md#open-the-sample)
  uses illustrative data. To collect your own evidence, follow the
  [comparison guide](routing.md#run-the-comparison).
- **Cleanup.** [Teardown and uninstall](cleanup.md) tests use temporary
  bundles and simulated engines. An isolated fish session verified that
  removing one bundle preserves another version and unrelated PATH entries.
  Live destruction, image removal and
  uninstallation of the release bundle remain untested.
- **Offline checks.** The [development checks](development.md#checks-and-review)
  cover configuration, grading, accounting and reports. Browser checks exercise
  search and navigation in the standalone guides and under the dashboard's
  `/docs/` path. CI scans Git history with Betterleaks. See the
  [contributor guide](../CONTRIBUTING.md) to repeat the scan locally. Review files and logs manually before sharing them.

## Known limitations

| Situation | What to do |
| --- | --- |
| Provider rate limits or an unanswered approval | Check endpoint capacity and both model IDs. Pacing alone may be insufficient. Inspect the pending approval and native fallback behavior before retrying. Keep approval safeguards enabled. |
| A request times out | The agent may still be working. Follow [interrupted run recovery](operations.md#interrupted-runs) before issuing another request. |
| Usage or traces are incomplete | Trace export is asynchronous. A stable file size cannot guarantee that all calls were written. [Reconcile usage](evaluation.md#cost-accounting) and treat missing usage as unknown. Rebuilding a report cannot recover missing events. |
| A trajectory is unavailable | Native ATIF output can be absent even when ATOF accounting is available. The dashboard omits empty trajectory downloads. |
| Comparing models | Tasks include related variants and approximate difficulty labels. Fixed seeds reproduce fixtures and task order, while provider replies can vary. Compare quality and failures alongside cost. |
| Reproducing or restoring a deployment | Base image tags can change. Retain the images or digests you need. Review [backup and recovery limits](operations.md#backup-and-recovery-limits) before replacing a sandbox. |

To check your own deployment, follow [first deployment](first-run.md) and
[inspect the effective policies](policies.md#review-apply-and-verify).
