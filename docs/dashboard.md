# Read the dashboard

From a [configured checkout](routing.md#open-the-sample) run
`uv run agent-stack web`. Open [the viewer](http://127.0.0.1:8090/)
through the [SSH tunnel](remote.md#open-the-private-viewer) for a remote server.
The top-right **Documentation** link opens these guides on the same port.

## Select a comparison

![Numbered dashboard sample showing the selector, data source and cost cards](assets/overview.png)

1. **Evaluation** selects a saved report. On initial load the newest available
   run wins. Choose **Sample · illustrative data** to follow this tour.
2. **Data source** distinguishes the sample from results at your saved prices.
   The viewer reads published files every five seconds while visible and keeps
   your selection. A finished report can still have errors or missing costs.
3. **Cost comparison** shows the estimated dollars for the fixed model,
   automatic selection, the difference and the percentage change. In the
   sample, $0.0600 minus $0.0210 gives $0.0390. Dividing by $0.0600 gives
   65%. These numbers illustrate the calculation only.

For a real run, match the ID with the directory printed by `eval`. Check the
publication time and counts for evaluated, errored and outstanding attempts.
Open **Runtime and configuration** for recorded component and image identities
when available. For current agent health use `uv run agent-stack status`.

## Decide whether the comparison is fair

In new reports the cards use pairs with the same task and repeat, an evaluated
result on both sides and complete cost evidence. Read the included count and
expand **Why task comparisons are excluded**. An early comparison can cover
only the easiest or fastest tasks. Partial savings cannot predict the final run.

The pass-rate and mean-time changes use automatic selection minus fixed on these
same pairs. A decrease of 10 percentage points could mean 90% passing fell to
80%. A negative time difference means faster responses. Savings use fixed minus
automatic, so a negative saving means higher cost. Zero baseline spend leaves
the percentage undefined. Missing prices leave the comparison unavailable.

| Panel | What to inspect |
| --- | --- |
| Estimated spending breakdown | All recorded attempts, including failures and attempts excluded from the cards. Expand details for activity and model contributions. Approval calls check commands. Routing calls select models. |
| Incomplete estimates | Read the reasons and technical details. A known subtotal omits unknown usage. Adding prices later cannot reconstruct missing calls. |
| Task results and time | Compare passes, evaluated failures, infrastructure errors and waiting attempts. Total elapsed request time includes waits and excludes grading. |
| Results from automated task checks | Coding campaigns only. Compare category, difficulty and attempt number. Review uncertainty, cost per pass, slow-run time, limits and grading time before drawing conclusions. |

## Inspect one attempt

![Task filters and expanded task instructions on the sample report](assets/attempts.png)

1. **Find a task** matches a name or ID. Type `sum`. **Show** can restrict
   the list to tasks with failures or missing results. The sample has no such
   failures. Return to **All tasks**. These filters leave the totals unchanged.
2. Expand **View task and results**. Compare the required outputs with the
   recorded checks for the same attempt. In the sample both methods pass the
   sum-of-squares task. Notice that their costs and elapsed times differ.

Real cases can include command checks, model-call details and download links for
events or trajectories. A missing or empty archive has no trajectory link.
Keep downloads private. Older reports and the sample can omit newer panels.
See [accounting rules](evaluation.md#cost-accounting) for reconciliation and
[operations](operations.md#troubleshooting) for recovery.
