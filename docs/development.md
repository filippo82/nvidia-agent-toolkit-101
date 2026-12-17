# Development with Codex and Claude Code

Use a coding agent as a collaborator: give it a concrete outcome and evidence,
let it inspect the relevant implementation, and review what it changed and tested.
This guide covers issue fixes, dependency upgrades and scoped extensions. You do
not need to understand every source file before starting.

## Prepare the workspace

From the repository root:

```sh
uv sync --locked
uv run pre-commit install
git status --short
```

Start Codex or Claude Code in this checkout using your installed app, editor or
CLI. Their installation and account authentication are separate from this
project's NVIDIA inference and Hermes API credentials. You do not need to give
a coding agent the real keys to inspect source or run offline tests.

The repository's [AGENTS.md](../AGENTS.md) supplies concise project context and
links to the relevant guides. Confirm the tool loaded it, for example by asking
which repository instructions apply. Do not assume all clients/settings behave
the same. Codex discovers project instruction files as described in its
[official guide](https://learn.chatgpt.com/docs/agent-configuration/agents-md).
Claude Code supports reading `AGENTS.md`, but loading depends on version and
instruction settings; inspect its context/memory view and consult the
[official instructions guide](https://code.claude.com/docs/en/memory#agentsmd)
if it is missing. This repository intentionally maintains no duplicate `CLAUDE.md`.
When automatic loading is unavailable, explicitly ask the agent to read `AGENTS.md`.

For a substantial issue or dependency upgrade, begin with inspection and a plan.
For a small well-understood fix, request implementation directly. State whether
you want live inference, runtime recreation, or publication included; those
activities have different effects from an offline code change. Previously granted
authorization still applies, and ordinary fixes do not need a new approval ritual.

## Find the relevant code

| Change | Main implementation / checks |
| --- | --- |
| Host preflight, setup and verification | [Setup helpers](reference.md#setup-scripts), [isolated tool fixtures](../tests/test_setup_scripts.py) |
| CLI behavior and rendered configuration | [cli.py](../src/agent_stack/cli.py), [config.py](../src/agent_stack/config.py), configuration tests |
| Managed deployment and Gym transport | [NemoClaw](../src/agent_stack/nemoclaw.py), [transport](../src/agent_stack/transport.py), [agent image](../docker/fabric.Dockerfile) |
| Sandbox checks and snapshots | [access.py](../src/agent_stack/access.py), [Fabric integration](../docker/fabric_runtime/__init__.py), readiness and capture tests |
| Numeric comparison and HTTP compatibility | [evaluation.py](../src/agent_stack/evaluation.py), bridge tests and native fixture |
| Coding/data tasks and independent grading | [suite.py](../src/agent_stack/suite.py), [campaign.py](../src/agent_stack/campaign.py), [grading.py](../src/agent_stack/grading.py), suite/campaign tests |
| Auxiliary usage | [native observer](../docker/stack_accounting/__init__.py), [reconciliation](../src/agent_stack/auxiliary.py), auxiliary tests |
| Reports and uncertainty | [report.py](../src/agent_stack/report.py), [statistics.py](../src/agent_stack/statistics.py), report/campaign tests |
| Viewer | [web/app.js](../web/app.js), [refresh controller](../web/live.js), [markup](../web/index.html), [styles](../web/style.css), illustrative sample |
| Builds and CI | [Agent Config](../nemoclaw.yaml.example), [Docker files](../docker), [workflow](../.github/workflows/checks.yaml) |

Use [architecture](architecture.md) for component boundaries and the
[changelog](changelog.md) for changes that affect users.

## Investigate and fix an issue

For a suspected vulnerability or exposed credential, follow the
[security policy](../SECURITY.md) before sharing any details.

Provide the exact command, expected result, observed error, environment/server
versions, and relevant run ID. Prefer sanitized excerpts to complete private
artifacts. For a timeout, state whether Hermes is known to be idle.

Copy and fill in this prompt:

```text
Read AGENTS.md and the guides relevant to this issue. Inspect the implementation
before proposing a fix.

Command/reproduction: [exact steps]
Expected behavior: [observable result]
Actual behavior: [error and sanitized log excerpt]
Environment and run ID: [details; whether remote work may still be running]

Find the cause and distinguish repository defects from provider/infrastructure
failures. Propose a focused fix with meaningful regression coverage. Preserve
existing work and historical artifacts. Do not run live inference or change the
running sandbox as part of this request. Explain any such follow-up needed.
Implement the fix, run relevant offline checks, and update the affected docs.
Report what changed, what passed, and what remains untested.
```

Adjust the execution scope when you do want live recovery included. If the issue
cannot be reproduced without a provider or runtime change, ask for the diagnosis
and a concrete validation plan rather than a claim that passing unit tests fixed
the deployment. Use [troubleshooting](operations.md#troubleshooting) to collect
useful evidence without printing keys.

## Upgrade a dependency

Treat an upgrade as a compatibility change, not a version-string replacement.
Name the requested target release/commit. If requesting “latest,” have the agent
first resolve it from official upstream releases, state the resolved target, and
keep the final source pins immutable.

| Component | Compatibility to inspect |
| --- | --- |
| NemoClaw | [Release pin](../src/agent_stack/nemoclaw.version), included OpenShell and provider versions, CLI output, schema, archive layout and attestations |
| Hermes | Full source commit, committed `uv.lock`, native API/response shapes, auxiliary hooks and callback guard |
| Relay | Exact resolution in the chosen Hermes lockfile, plugin config/attestation, pricing and ATOF/ATIF shapes |
| Switchyard plugin | Exact artifact release, supported library/platform, native algorithm schema and routing events |
| OpenShell | Matching gateway, supervisor, runtime and helper CLI; provider, policy, lifecycle and forwarding behavior |
| Gym | Full source commit, RemoteAgent response contract, resource-server verification and persistent-fleet API |
| Host Python dependencies | [pyproject.toml](../pyproject.toml) constraints and [uv.lock](../uv.lock), without overriding Hermes's separate lockfile |

For NemoClaw, run `bash scripts/cleanup.sh --list-nemoclaw --json` first.
Keep any version needed by an existing deployment. Set the exact release
number without the leading `v` in [nemoclaw.version](../src/agent_stack/nemoclaw.version).
The installer, CLI, build fingerprint and cleanup helper read that same pin.
Update the installation examples and component table with the release,
then test installation and removal in an isolated home directory.

Start with a planning prompt:

```text
Read AGENTS.md, configuration, operations, development and current status.
Plan an upgrade of [component] from its current pin to [release/full commit].
Inspect official upstream release notes, source and lockfiles for the exact
versions involved. Identify only the dependent pins and integration contracts
that must change. Do not force an incompatible Relay override into Hermes.
List affected configuration, build, API, telemetry and grading contracts, relevant
tests, native compatibility checks, and any backed-up sandbox recreation needed.
Explain rollback limits and separate offline evidence from live validation.
Do not edit files or start inference in this planning pass.
```

Then request the agreed implementation and state its runtime scope. The agent
should preserve smart approvals and the tool-callback bypass, retain unknown-cost
gaps, and prefer supported configuration or an upstream fix over patching pinned
dependency source. If a source patch is necessary, make that an explicit design
decision rather than silently changing the meaning of the source pin.

Validate in increasing order of cost:

1. Review compatible pins and update affected source examples, lockfiles and docs.
2. Run focused regressions, then the applicable offline repository checks.
3. Build affected images and run native configuration/API/trace compatibility
   checks. Record actual versions and image identities.
4. When live rollout is included, export and verify state before explicit
   recreation. Run smoke, the small comparison, and inspect raw usage/routing.
5. Complete a pilot before a main campaign. Record provider failures and untested
   platforms; do not turn partial calibration into a complete quality claim.

Reverting a commit does not restore a deleted sandbox, gateway database or image.
Preserve the previous revision/config/images and use the
[operational backup/recreation procedure](operations.md#backup-and-recovery-limits).

## Request a scoped extension

Describe the user-visible behavior and how you will recognize success. For example:

```text
Read AGENTS.md and inspect the report/viewer contracts. Add [specific behavior]
so that [user] can [outcome]. Preserve existing reports and sample behavior.
Inspect current fields before adding a new schema. Propose any material contract
change first, then implement the agreed scope with appropriate checks and docs.
Use offline fixtures; report any live validation still needed.
```

For task or grader changes, preserve frozen historical runs, version the suite
when contracts change, and check both correct and incorrect submissions. For
accounting changes, retain failed-task spend and unknown usage. For viewer changes,
check complete, partial and sample reports in a browser. Expand only the relevant
subsystem; the code map above is a starting point, not a mandatory reading list.

## Checks and review

The independent `secret-scan` CI job checks Git history on pushes and pull
requests. Follow [the contributor guide](../CONTRIBUTING.md)
to scan staged changes before pushing and to investigate a failing check.

Run the remaining offline checks from the repository root.

```sh
uv run python scripts/check_docs.py
uv run agent-stack docs --build-only
uv run python scripts/check_site.py
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run pre-commit run --all-files
```

Tests use local fixtures and some loopback HTTP servers; they do not require
inference credentials or Docker. A tool sandbox may need loopback permission for
HTTP tests. Dependency or hook installation can require network access. The docs
checker validates links and CLI syntax without executing the examples.

Viewer changes also have an offline headless Chrome regression harness:

```sh
uv run python scripts/check_dashboard.py
# For another Chrome/Chromium installation:
uv run python scripts/check_dashboard.py --browser /path/to/chrome
```

It runs desktop/mobile fixtures covering interim/legacy/sample reports, saved
report polling, stale-response races, error recovery, tab visibility and
preserved controls/details/scroll. It uses no inference or external service.
Chrome must be installed; sandboxed tools may require permission to launch it.
Use `--screenshot-dir /tmp/dashboard-qa` to save layout screenshots.

For documentation changes, check Markdown, build the site, run
`uv run pytest tests/test_docs.py tests/test_documentation.py` and run the
repository formatting and pre-commit checks. Exercise the browser checks
when changing navigation, theme, search or the viewer. For
runtime integration changes, test the affected behavior and complete the relevant
offline/native checks. Live smoke/campaign commands are separate and consume quota.

Review the diff, not just the agent's summary. Check scope, evidence, compatibility
and unknown-cost handling. A useful handoff names the problem, resulting behavior,
checks actually run, remaining limitations, and any runtime action still needed.
Provide this same context in a pull request or [repository issue](https://github.com/filippo82/nvidia-agent-toolkit-101/issues),
with secrets removed. Documentation and tests are contributions under the
[repository license](../LICENSE).

## Public release checklist

- Review the files, Git history and existing Actions logs for private material.
  Confirm the [Betterleaks check](../.github/workflows/checks.yaml) passed
  for the revision being released.
- Verify that [private vulnerability reporting](https://docs.github.com/en/code-security/security-advisories/working-with-repository-security-advisories/configuring-private-vulnerability-reporting-for-a-repository)
  is enabled. Check that the repository's **Security → Advisories** page offers
  **Report a vulnerability** to contributors. Keep the fallback in
  [SECURITY.md](../SECURITY.md) current.

## CLI reference

See [Agent Configs](agent-configs.md) for deployment commands and
local image builds. The host integration is in `nemoclaw.py` and `transport.py`.
Keep the bundle and catalog aligned. Update the Hermes archive checksum with
its source pin. Check Fabric readiness and Relay activation independently.
Use the [command and port reference](reference.md) for CLI syntax.

Use the native Agent Config for supported deployment features. Add toolkit
fields only for local build inputs, routing, evaluation and pricing. Keep
older report fixtures readable.

`--smoke`, `--suite` and `--resume` are mutually exclusive. Split, repeats and
pacing are campaign settings; they do not change the small numeric comparison.
On resume the saved settings take precedence, so omit new tuning flags.
`evaluation.limit` only selects numeric tasks, not campaign size. The smoke check
does not produce a Gym report. Full option syntax comes from `--help`.

## Keep documentation current

See [the site build guide](documentation.md) for navigation, screenshots and browser checks.

Update the relevant guide when behavior or commands change. Record the
environment, checks and remaining gaps in [validation and limits](status.md).
Summarize user-visible changes in the [changelog](changelog.md). Link to
recovery instructions when existing deployments need attention.
Keep private run IDs, logs, credentials and local rates out of release notes.

The offline checker covers README, root agent guidance, docs, and fixture
documentation. It checks internal links and heading anchors, plus fenced shell
examples starting with `uv run agent-stack`. Use simple standalone CLI commands;
shell pipelines/conditionals for those examples are outside the checker contract.
It validates parsing, not availability of a provider, runtime health, or the
success of Docker/OpenShell commands. External links are reviewed against official
sources when edited rather than fetched during CI.
