# Evaluation and cost accounting

Evaluation compares independently executed work under a fixed baseline and a
routed condition. It does not establish savings without task results and complete
accounting. Start with [Agent Configs](agent-configs.md) and check
[current validation and blockers](status.md) before launching a long campaign.

![Gym submission, independent grading, accounting and pairing](assets/evaluation.svg)

Gym submits the task. An independent checker grades the answer or files.
The report processor separately reconciles usage, then pairs the same task
and repeat under both methods. [See the dashboard tour](dashboard.md).

## Choose an evaluation

| Mode | Command suffix after `uv run agent-stack` | Work / evidence |
| --- | --- | --- |
| Live smoke | `eval --smoke` | Two authenticated alias requests, tools, network denial, routing evidence, stable process; no Gym report |
| Small integration comparison | `eval` | Up to three supplied numeric tasks per condition by default; six agent runs |
| Coding/data pilot | `eval --suite coding-data --split pilot` | 20 separate fixtures, one per family, once per condition; 40 agent runs |
| Main campaign | `eval --suite coding-data --split main` | 100 cases × 3 repeats × 2 conditions; 600 agent runs |
| Shorter main campaign | `eval --suite coding-data --split main --repeats 1` | Same 100 cases once per condition; 200 agent runs |

All evaluation modes make live inference requests. Keep the dedicated Hermes
instance exclusive: interactive sessions and scheduled work can contaminate
workspace and trace boundaries. Configure evaluation in [toolkit.yaml](configuration.md), then build and start the deployment before using any mode. Saved reports include runtime versions and image identities. The viewer
compares pass rates and mean elapsed time on the same matched attempts as costs.
The recorded versions describe the saved evaluation, independent of live health.

## Live smoke

```sh
uv run agent-stack eval --smoke
```

Success verifies a file created by Hermes, both aliases, routing telemetry,
network enforcement, and stable launcher identity. Denied access must have a
failed request and a fresh matching OpenShell audit event for `curl` and
`example.com:443`. A connection error alone is not accepted as proof of enforcement.
Smoke checks routing events written during its own requests, so an older damaged
trace record does not interfere. A malformed record in the current request still
fails the smoke check.

## Small integration comparison

```sh
uv run agent-stack eval
```

The tasks in [evals/tasks.jsonl](../evals/tasks.jsonl) ask for a sum of squares,
a CSV total, and a triangular-number function. `evaluation.limit` selects the
first N available tasks. Each condition gets fresh conversations and a clean
`/sandbox/work/evaluation` directory; automatic memory learning is disabled.

Gym's upstream numeric-answer verifier scores the final answer against a saved
expected value. The report counts full reward (`>= 1`) as success. Partial
numeric matches do not count as passed. The verifier does **not** independently
execute the requested assertions, inspect the CSV, or prove the tool-use claims.
Use this mode for integration evidence and the campaign for artifact-based checks.

The API Hermes process stays running between cases; Gym services are launched
per small-comparison job. The HTTP bridge adds auth and response-envelope fields
required by pinned Gym, retains raw native responses and tool-call/output pairs,
and leaves detailed usage null when Hermes does not provide the required shape.
Accounting uses native events separately from that compatibility envelope.

## Coding/data campaigns

```sh
uv run agent-stack eval --suite coding-data --split pilot
```

After a clean pilot and sufficient endpoint capacity, choose the main comparison:

```sh
uv run agent-stack eval --suite coding-data --split main
# Optional smaller comparison, with recorded pacing:
uv run agent-stack eval --suite coding-data --split main --repeats 1 --case-delay 60
```

The main run can take hours and consume provider quota. Confirm endpoint
capacity before starting. Case pacing alone may be insufficient. See
[known limitations](status.md#known-limitations).

### Fixtures and scoring

Suite `coding-data-1.0.2` has 20 families, five variants per family in main, and
separate pilot fixtures. Each main category has 25 cases:

| Category | What independently determines a pass |
| --- | --- |
| Python functions | Required `solution.py`, hidden function inputs, exact expected results and declared mutation constraints |
| Data processing | Required CSV/JSON outputs parsed and compared with reference results |
| Bug repair | Corrected functions pass independent regression inputs |
| File workflows | Required files and consistency of their contents across outputs |

All required checks must pass, including recorded tool-use evidence. Completion
text does not earn a pass. A confirmed native turn-budget exhaustion is a task
failure, even if output files happen to be correct. Unknown incomplete responses,
runtime interruptions and transport errors stop the campaign as infrastructure
failures rather than being scored as functional failures.

Each main family has one easy, three medium, and one hard variant; these describe
fixture/test complexity, not calibrated model difficulty. Pilot cases are medium.
String IDs remain strings and requested sorting is lexicographic. Seed 42 controls
fixtures, balanced paired ordering and statistical resampling, not provider
sampling. Related variants are not 100 unrelated programming problems.

### Execution and isolation

Gym services persist throughout a campaign. Requests are serial, each using a
fresh conversation and reset workspace. Before resetting, detailed native health
must show an idle gateway with no active agents or API runs. This also protects a
new campaign from work left running after an earlier timeout.

The host stages only inputs; expected answers and hidden tests stay outside
Hermes. It exports declared outputs, checks data files, and runs submitted Python
in a separate verifier container using the recorded immutable image ID. That
container has no credentials or network, a read-only filesystem and candidate
mount, dropped capabilities, a non-root user, one CPU, 512 MiB, and 64 processes.
It has a 25-second internal timeout and a 30-second host deadline, plus a bounded
writable temporary directory. Exported artifacts are bounded and reject unsafe paths.

The host writes case-specific verification; the custom Gym resources server
returns that actual pass/fail reward to Gym. Grading time is separate from agent
latency. The default 30-second pause before each new request is also excluded from
agent latency. `--case-delay` accepts 0–60 seconds; it is not a per-model-call
rate limiter and cannot prevent bursts within one turn.

### Resume

```sh
uv run agent-stack eval --resume artifacts/RUN_ID
```

Resume uses recorded campaign settings, skips completed cases, and may replay a
saved settled response to Gym without another inference call. It refuses an
unresolved dispatched attempt. Cleaning up the native workload does not make
that uncertain attempt automatically replayable. Use a new run after diagnosis.

The saved configuration/prices, dataset hash, suite version, and grader source
must match. A grader or task-contract correction requires a new suite version
and run; do not silently pool old calibration results with corrected fixtures.
See [CLI reference](development.md#cli-reference) for option applicability.

## Artifacts

The run directory is `artifacts/RUN_ID/`. The main files are:

| File | Purpose |
| --- | --- |
| `manifest.json` | Saved config/pricing, task identities, image identities, and campaign status/order/hashes where applicable |
| `tasks.json` | Frozen campaign fixtures and trusted expected results; not uploaded to Hermes |
| `requests.jsonl` | HTTP outcome, elapsed request time, returned native session identity and timeout category |
| `hermes-response.json` | Original buffered native response when received |
| `events.jsonl` | Case ATOF slice for model/tool/routing evidence |
| `auxiliary-usage.jsonl`, `capture.json` | Helper-call usage, capture readiness and matching completion evidence |
| `atif.tar.gz` | Native trajectory archive, which can be empty |
| `rollouts.jsonl` | Per-case Gym verification result used by the report |
| `workspace.tar.gz`, `verification.json`, `gym-result.json` | Campaign output export, independent checks, and typed Gym reward |
| `gym.log` or `campaign-SEGMENT.log` | Small-job or persistent-campaign service logs |

Small comparisons use `CONDITION/TASK/`; campaigns use
`CONDITION/TASK-rREPEAT/` with zero-based repeats. Not every artifact exists after
an early failure. Campaigns also save segment inputs/configuration and fleet rollout
files. Treat raw traces and exported conversations as potentially private data.

## Read the report

```sh
uv run agent-stack report artifacts/RUN_ID
```

This offline step requires no Docker connection or API credentials. It writes
JSON, Markdown, and the report-list index. The viewer checks the selected
evaluation and list for saved updates every five seconds while visible, and
refreshes immediately when the tab becomes visible. It keeps your selection,
search/filter settings, expanded details, focus, cursor and scroll position.
Unchanged reports do not rebuild the page; network or parse errors retain the
last displayed report and retry. It performs no independent billing calculation.

An **evaluation** is the whole comparison, a **task** is an assignment, and a
**task attempt** is one execution under one model selection method. Each repeat
adds one attempt per method. The progress banner shows evaluated / planned
attempts, evaluation errors, and attempts awaiting results. Recorded running,
finished, or stopped state is separate from result/cost completeness; the report
publication time describes the saved snapshot, not current sandbox health.

New evaluations publish at start, after each completed attempt, and on completion
or interruption. JSON and the shared report index are replaced atomically, with
locks serializing report writers. An orchestrator already running when code is
updated keeps its old publication cadence until it finishes or is safely resumed;
do not restart uncertain native work merely to refresh the display. Regenerate
older saved reports after their writer has stopped.

### Interim cost comparisons

The four headline cards use the same matching subset: identical task ID and
repeat number, one valid evaluated result under each method, and complete
reconciled costs under both. Failed evaluated tasks retain their costs, including
command checks and model selection. Pending/unmatched results, evaluation errors,
incomplete costs and duplicate records are excluded, with counts and reasons.
Each excluded task comparison is counted once, in that priority: duplicate
records, evaluation errors, awaiting results, incomplete costs.

The cards show the two costs and their dollar/percentage difference, plus pass
counts for that same subset. Partial comparisons say **Cost comparison so far**.
These estimates describe completed matching attempts and do not forecast the
whole evaluation. Negative savings appear as extra cost / cost increase; a zero
fixed-model cost makes the percentage unavailable. No eligible pair means savings
are unavailable. The spending breakdown separately includes all recorded
attempts, including excluded attempts, and marks incomplete cost estimates.

| Metric | Interpretation |
| --- | --- |
| Pass rate | Successful independently graded attempts / graded attempts; infrastructure failures are listed separately |
| Repeats | Averaged single-attempt outcomes, not the best of three |
| Cost per success | All included attempt spend, including failed tasks, divided by successes; unavailable with unknown costs or zero successes |
| Mean / p95 agent time | Request latency excluding grading and inter-case pacing; includes provider/tool waiting within the request |
| Approval checks | Native command guardian usage, included in accounted costs; neither accuracy grader nor routing judge |
| Routed − baseline quality | Pass-rate difference in percentage points for complete healthy matched coverage |
| 95% intervals | 10,000 seeded paired bootstrap resamples, stratified by category and clustered by family, preserving variants/repeats together |

Reports include category, difficulty and repeat breakdowns. Incomplete matched
coverage suppresses paired differences and intervals. Missing accounting suppresses
full-evaluation cost comparisons and cost intervals; eligible pairs can still
provide an explicitly partial interim comparison. Quality can still be evaluated when
matched functional evidence is complete but costs are unknown. This is exploratory
evaluation without a noninferiority gate or official benchmark score.

The dashboard's **Results from automated task checks** panel separates evaluated
runs, execution/evaluation problems, and runs with no recorded result. Pass rates
use evaluated runs only; average times include every recorded attempt and exclude
grading. Partial comparisons are labelled, and uncertainty, breakdowns, and extra
metrics are available in expandable sections.

**Compare individual tasks** pairs the two model selection methods for each
task. Expand a task to read its saved assignment, required outputs, individual
attempts, and check outcomes. Search and filters affect this list only. Technical logs contain the
original model-call records and downloadable trace files, not grading results.
Missing counterparts are shown as having no recorded result, rather than as
failed tasks.

New reports retain schema version 1 and add optional `generated_at`, `progress`,
`cost_comparison`, per-case `evaluation_state`, and summary
`recorded_costs_complete`. The original top-level savings and full-coverage
summary fields retain their semantics. Legacy reports and the sample still
render; regenerate saved reports to add interim comparison counts.

Optional `task_details` (keyed by task ID), `task_repeats`, per-case `checks`,
and `execution_problem` categories supply task context. These fields use the
saved campaign dataset, task inputs, and verification/request records; they do not expose reference solutions, hidden inputs, expected answers,
or raw error bodies. Reports generated before these additions still load, with
explicit messages when instructions or individual checks are unavailable.

## Cost accounting

The processor first uses a supported recorded USD cost; otherwise it uses the
saved rates for the actual serving model. For supported OpenAI-compatible token
counts, uncached input, cached reads, cached writes, and output are priced
separately. Reasoning tokens are already part of output and are not added again.
See the [full pricing example](configuration.md#prices).

ATOF supplies outer model calls and routing evidence. The native observer ledger
supplements it with auxiliary calls, including approval checks that deliberately
bypass Relay inside tool callbacks. Reconciliation uses native session IDs,
request IDs and retry indices to avoid counting the same attempt twice. ATIF is
a trajectory projection for inspection and is never another cost total.

Complete accounting requires captured calls, ready/settled auxiliary capture,
consistent attempt counts and prices. Missing usage, unresolved retries, capture
errors or unmatched completions remain gaps. Failed attempts with usage retain
spend; a failed HTTP call without usage is unknown, not free. Internal provider
attempts under one ATOF scope must reconcile before complete costs can be claimed.

When evidence is incomplete, the viewer labels available priced calls as
incomplete cost estimates. It excludes affected task pairs from interim savings
and withholds full savings rather than treating missing calls as zero. Regenerating an old report uses its saved prices and cannot recover missing
usage. Absent native ATIF files do not create a second bill or, by themselves,
an accounting gap; the viewer offers ATOF evidence independently.

Trace export is asynchronous. File-size quiescence is not a flush barrier. The
extractor supports the pinned native shapes and buffered requests; streaming and
interrupted calls may omit usage. Verify reconciliation before claiming capture
completeness. Hermes's interactive usage display can help diagnose calls, but the
reconciled report is the comparison source.

For errors, see [operations](operations.md#troubleshooting); for recorded live
results and open work, see [status](status.md).
