# Contributing to NVIDIA Agent Toolkit 101

We welcome fixes, clearer walkthroughs, tests and examples that help people
deploy and understand the stack. You can contribute without a GPU, a running
agent or an inference account.

## Choose where to report

- **Security issue or exposed credential** — follow [SECURITY.md](SECURITY.md)
  before sharing details.
- **Bug** — search the [issue tracker](https://github.com/filippo82/nvidia-agent-toolkit-101/issues)
  first. Include the revision, OS, engine, commands, expected behavior and a
  sanitized description of what happened. For timeouts, mention whether the
  agent may still be working.
- **Feature request** — describe the user problem and an example of the desired
  behavior. For a change to deployment, sandbox access or evaluation, explain
  which existing workflows it affects.

## Set up a branch

Install Git and [uv](https://docs.astral.sh/uv/getting-started/installation/).
Fork the [repository](https://github.com/filippo82/nvidia-agent-toolkit-101)
on GitHub. Replace `YOUR-USERNAME` with the owner of your fork. If you already
have a checkout, start at `git switch` from an up-to-date `main`.

```sh
git clone https://github.com/YOUR-USERNAME/nvidia-agent-toolkit-101.git
cd nvidia-agent-toolkit-101
git switch -c docs/clarify-preflight
uv sync --locked
uv run pre-commit install
```

Choose a descriptive branch name for your change. The example above is for
a documentation fix. The locked environment includes the development tools.

## Keep changes reproducible

- Keep deployment settings, gateway access and sandbox policies in the native
  [NemoClaw Agent Config](docs/agent-configs.md). Preserve smart approvals and
  deployment fingerprint checks. Edit source examples instead of generated files.
- Keep Hermes and NeMo Gym pinned to full commits and other components to
  exact versions. Respect the Hermes lockfile. Follow the
  [upgrade guide](docs/development.md#upgrade-a-dependency) for pin changes.
- Preserve historical artifacts, independent grading and failed-attempt spend.
  Missing usage stays unknown. Add a focused regression test for behavior changes.
- Use synthetic fixtures. Keep credentials, local configuration, private pricing,
  runtime state, logs, traces and backups out of commits and pull requests.
  Stage specific files and inspect the staged diff locally.

## Run the checks

From the checkout, run the checks relevant to your change.

```sh
uv run python scripts/check_docs.py
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run pre-commit run --all-files
```

For documentation or dashboard changes, also run the browser checks with
Chrome or Chromium installed.

```sh
uv run agent-stack docs --build-only
uv run python scripts/check_site.py
uv run python scripts/check_dashboard.py
```

These checks use local fixtures. Tests may open loopback ports. Live smoke
tests and evaluations can spend provider quota and change sandbox state.
Use a dedicated environment only when authorized. See the
[development guide](docs/development.md#checks-and-review) for details.

## Check for secrets

CI runs [Betterleaks v2.0.3](https://github.com/betterleaks/betterleaks/releases/tag/v2.0.3)
on each push and pull request. The existing pre-commit private-key check
covers a narrower set of files. Scan locally before pushing.

Download the release archive for your system. Use `darwin_arm64` for Apple
Silicon, `linux_x64` for x86_64 Linux or `linux_arm64` for ARM64 Linux.
Check the archive's SHA-256 digest against the release before extracting it.
On macOS run `shasum -a 256 ARCHIVE`, or on Linux run `sha256sum ARCHIVE`,
substituting the downloaded filename. Extract the `betterleaks` executable
to a directory on PATH and confirm `betterleaks version` prints `2.0.3`.

After staging your intended changes, run these commands in Bash or zsh.
The first scan checks staged additions. The second checks fetched Git history,
including merge patches, commit messages and annotated tag messages. Use a
full clone to reproduce CI coverage.

```sh
set -o pipefail
git diff --cached --no-ext-diff --no-textconv | betterleaks stdin --git-diff --redact=100 --validate=false --analyze=false --no-allow-signatures
betterleaks git . --include=merges,commit-messages,tag-messages --redact=100 --validate=false --analyze=false --no-allow-signatures
```

Both commands disable provider validation and redact matched values. Inspect
the output privately. The `secret-scan` job hides individual findings and
publishes no reports. If CI fails, run the same checks on the affected
revision. A scanner error also fails CI.

For a real exposure, follow [the credential response steps](SECURITY.md#if-a-credential-was-exposed).
For a false positive, prefer a clearly synthetic fixture. Avoid broad exclusions
and keep sensitive output out of discussions.

## Submit a pull request

Review `git status --short` and `git diff --cached`. Commit the intended files,
push with `git push -u origin HEAD` and open a pull request against `main`.
Describe the problem, what changed and how to verify it. Link related issues
and update affected guides. List offline checks separately from native or
live tests, including any untested platforms or risks to existing deployments.

By submitting a contribution, you agree to provide it under this project's
[Apache License 2.0](LICENSE).
