# Use case · Model routing and cost optimization

Can NeMo Switchyard reduce inference spend while Hermes still completes the
same tasks? Compare a fixed model with a routed policy under the same sandbox
rules, then inspect the quality, cost and latency of each result.

## Open the sample

For a tour without inference, complete [host setup](getting-started.md),
[the Python environment](install.md#set-up-the-projects-python-environment)
and [configuration](first-run.md#initialize-configuration). Skip the NemoClaw
bundle, API key and agent build. If your dashboard is already running, open it
directly.

```sh
uv run agent-stack web
```

The engine may pull the official nginx image the first time. Open
[the viewer](http://127.0.0.1:8090/) or [start the SSH tunnel](remote.md#open-the-private-viewer).
Choose **Sample · illustrative data**. Look for the sample notice, the
illustrative 65% cost reduction and the **Documentation** link.
[Walk through the results](dashboard.md). No agent is running on a fresh
installation and no model has been called.

If this is your stopping point, run `uv run agent-stack down`. On an existing
deployment this also stops its idle workload. Otherwise leave the viewer running.

## Prepare a real comparison

Review the [routes and model IDs](configuration.md#inference-and-routing)
in `toolkit.yaml`. The fixed baseline always uses the capable target. The
routed alias uses `stage_router` with `efficient_first` and a confidence
threshold of 0.5. Inspect the actual targets chosen on each call. Keep the tasks, grading and
sandbox policy identical across conditions.

Before your **first build**, enter [per-model prices](configuration.md#prices)
for both actual model IDs if you have reliable rates. Leave `models: {}`
when rates are unavailable. Missing cost is unknown, never zero. A later
change to rates or routes changes the agent image. Preserve existing work
and use a [separate deployment](configuration.md#separate-projects) for that change.

Complete [deployment](first-run.md#configure-hosted-inference), exit interactive
Hermes, and ensure the evaluation workspace is idle. Review [evaluation
safety and accounting](evaluation.md) before proceeding. Live runs consume
provider quota and reset the evaluation workspace.

## Run the comparison

```sh
uv run agent-stack eval
```

The defaults submit three numeric tasks under each of two conditions, for
six attempts. A single attempt can include several billable calls. The fixed
method uses the capable model. The routed method lets Switchyard select a
target. The independent verifier checks each answer.

Open the dashboard and select the evaluation whose ID matches the final
`Artifacts:` directory. If you started with the sample, change the selection
yourself. A successful process exit means the evaluation ran. Check the
pass counts, evaluation errors and accounting gaps before interpreting costs.

The report is already published. To rebuild it offline, use the exact directory
printed by the command in place of `artifacts/RUN_ID`.

```sh
uv run agent-stack report artifacts/RUN_ID
```

This writes `report.json`, `report.md` and the shared index using saved prices.
See the [dashboard tour](dashboard.md) and [evaluation guide](evaluation.md)
for details. The larger campaign defaults to 600 attempts. Leave it for later.

## Interpret the result

Check pass counts and verification errors before comparing spend. Compare
like-for-like attempts with complete usage and pricing. Include failed attempts
in total spend. Inspect response times and actual model choices in the
dashboard. A cheaper run with fewer correct answers or missing usage does
not establish a saving. Three tasks demonstrate the workflow. Use a larger, representative evaluation
to estimate performance. [Stop the stack](first-run.md#stop-and-come-back)
when finished.
