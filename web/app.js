"use strict";
const $ = id => document.getElementById(id);
const money = n => n == null ? "Unavailable" : new Intl.NumberFormat("en-US", {style:"currency",currency:"USD",minimumFractionDigits:4,maximumFractionDigits:6}).format(n);
const node = (tag, text, cls) => {const el=document.createElement(tag); if(text!=null)el.textContent=text; if(cls)el.className=cls; return el;};
const percent = n => n == null ? "Unavailable" : `${(100*n).toFixed(1)}%`;
const setupLabel = condition => ({baseline:"Fixed model",routed:"Automatic model selection"}[condition] || condition);
const attemptState = run => run.evaluation_state || (run.healthy ? "evaluated" : "error");
const activities = {
  answer: {label:"Solving tasks", description:"Model calls used to work on the tasks."},
  "auxiliary:approval": {label:"Checking terminal commands", description:"Extra model calls that check whether terminal commands should be allowed."},
  iteration_summary: {label:"Wrapping up after the step limit", description:"A final summary after the agent reaches its allowed number of steps, not a dollar limit."},
  routing: {label:"Choosing a model", description:"Extra model calls used to decide which model should do the work."},
  other: {label:"Other model activity", description:"Additional recorded model calls; original activity identifiers are available in model details."}
};
const activityKey = role => role === "primary" ? "answer" : Object.hasOwn(activities, role) ? role : "other";
const roleLabel = role => activities[activityKey(role)].label;
const seconds = n => Number.isFinite(n) ? `${n.toFixed(1)} seconds` : "Unavailable";
const categoryLabel = category => ({python:"Python functions",data:"Data processing",repair:"Bug repair",workflow:"File workflows"}[category] || category);
function disclosure(label, cls = "") {
  const detail = node("details", null, cls);
  detail.dataset.disclosure = label;
  detail.append(node("summary", label));
  return detail;
}
function campaignTable(caption, summaries, groupLabel = null) {
  const {wrap, body} = tableView(caption, [...(groupLabel ? [groupLabel] : []), "Model selection method", "Passed / evaluated", "Pass rate", "Average time per attempt"]);
  for (const {group, condition, stats} of summaries) {
    const row = node("tr");
    if (groupLabel) row.append(node("td", group));
    for (const value of [setupLabel(condition), `${stats.successes} / ${stats.graded}`, percent(stats.pass_rate), seconds(stats.latency_mean_seconds)]) row.append(node("td", value));
    body.append(row);
  }
  return wrap;
}
function renderCampaign(report) {
  const c = report.campaign;
  $("campaign").hidden = !c;
  $("campaign-summary").replaceChildren();
  $("campaign-groups").replaceChildren();
  if (!c) return;
  const panel = $("campaign-summary");
  const evaluated = Object.values(c.summary).reduce((sum, s) => sum + s.graded, 0);
  const problems = report.cases.filter(run => !run.healthy).length;
  const missing = Math.max(0, c.expected_agent_runs - report.cases.length);
  const partial = evaluated < c.expected_agent_runs || !c.expected_agent_runs;
  if (partial) panel.append(node("span", "Incomplete results", "partial-label"));
  if (!report.progress) panel.append(node("p", `${evaluated} of ${c.expected_agent_runs} planned task attempts evaluated. ${problems} recorded ${problems === 1 ? "run could" : "runs could"} not be evaluated. ${missing} ${missing === 1 ? "run has" : "runs have"} no recorded result.`, "campaign-coverage"));
  panel.append(node("p", `${c.distinct_tasks} distinct ${c.distinct_tasks === 1 ? "task" : "tasks"}; each is attempted ${c.repeats} ${c.repeats === 1 ? "time" : "times"} under each method. Every attempt counts; the best attempt is not selected.`));
  panel.append(node("p", "Pass rate is the share of evaluated attempts that passed. Evaluation errors and attempts awaiting results are excluded. Average time includes all recorded attempts and waits, and excludes grading."));
  panel.append(node("p", "Scroll horizontally to see all results and times.", "table-hint"));
  panel.append(campaignTable("Automated task checks by method", Object.entries(c.summary).map(([condition, stats]) => ({condition, stats}))));
  const difference = partial ? null : c.accuracy_difference_pp;
  const comparison = difference == null
    ? "Results for every planned attempt under both methods are not available. Both methods need results for every planned task attempt."
    : difference === 0 ? "The pass rates were equal."
    : `Automatic model selection passed ${Math.abs(difference).toFixed(1)} percentage points ${difference > 0 ? "more" : "fewer"} tasks than the fixed model.`;
  panel.append(node("p", comparison, "campaign-comparison"));
  panel.append(node("p", "This is an exploratory test suite, not an official benchmark. Incomplete results may cover different tasks under each model selection method and should not be used to rank the methods."));
  const uncertainty = disclosure("How certain is this comparison?");
  const ci = !partial && c.intervals?.accuracy_difference_pp;
  uncertainty.append(node("p", "The 95% interval estimates uncertainty by repeatedly resampling related task groups, keeping repeated attempts together."));
  if (ci) {
    uncertainty.append(node("p", `Estimated pass-rate difference, automatic selection minus fixed model: ${ci.low.toFixed(1)} to ${ci.high.toFixed(1)} percentage points.`));
    uncertainty.append(node("p", ci.low <= 0 && ci.high >= 0
      ? "The interval includes zero, so this comparison does not establish which method has the higher pass rate."
      : "Positive differences favor automatic model selection; negative differences favor the fixed model. This estimate applies to this test suite."));
  } else uncertainty.append(node("p", "The uncertainty interval is unavailable because a complete matched comparison is not available."));
  const savings = !partial && report.summary.baseline.accounting_complete && report.summary.routed.accounting_complete && c.intervals?.savings_percent;
  if (savings) uncertainty.append(node("p", `Estimated cost reduction, 95% interval: ${savings.low.toFixed(1)}% to ${savings.high.toFixed(1)}%. Read this alongside the task results.`));
  panel.append(uncertainty);
  for (const [field, label] of [["category", "Task type"], ["difficulty", "Task difficulty"], ["repeat", "Attempt number"]]) {
    const detail = disclosure(`Results by ${label.toLowerCase()}`);
    if (field === "difficulty") detail.append(node("p", "Easy, medium, and hard describe the test inputs and checks, not a calibrated measure of model difficulty."));
    if (field === "repeat") detail.append(node("p", "Each attempt number is a fresh execution at the same tasks. All attempt numbers contribute to the overall result."));
    const rows = [];
    for (const [group, conditions] of Object.entries(c.groups?.[field] || {})) {
      const name = field === "category" ? categoryLabel(group) : field === "repeat" ? `Attempt ${Number(group) + 1}` : group.charAt(0).toUpperCase() + group.slice(1);
      for (const [condition, stats] of Object.entries(conditions)) rows.push({group:name, condition, stats});
    }
    detail.append(node("p", "Scroll horizontally to see all results and times.", "table-hint"));
    if (rows.length) detail.append(campaignTable(`Results by ${label.toLowerCase()}`, rows, label));
    else detail.append(node("p", "No breakdown is recorded for this report."));
    $("campaign-groups").append(detail);
  }
  const metrics = disclosure("More metrics");
  metrics.append(node("p", "Cost per successful task divides all task spending, including failed attempts, by the number of passes. It is unavailable when there are no passes or cost information is incomplete."));
  metrics.append(node("p", "Slow-run time is the 95th percentile: about 95% of recorded attempt times are at or below it. Step/output limits count attempts stopped at their allowed steps or output length, not a dollar budget. Command-check spending covers extra model checks before terminal commands. Grading time is the time spent checking results."));
  metrics.append(node("p", "Scroll horizontally to see all metrics.", "table-hint"));
  const {wrap, body} = tableView("Additional evaluation metrics", ["Model selection method", "Cost per successful task", "Slow-run time (95th percentile)", "Step/output limits reached", "Recorded command-check spending", "Total grading time"]);
  for (const [condition, stats] of Object.entries(c.summary)) {
    const calls = report.cases.filter(run => run.condition === condition).flatMap(run => run.accounting.calls).filter(call => call.role === "auxiliary:approval");
    const complete = report.summary[condition].accounting_complete;
    const approval = costView(stats.known_approval_cost_usd, stats.known_approval_cost_usd, complete, calls);
    const row = node("tr");
    for (const value of [setupLabel(condition), money(complete ? stats.cost_per_success_usd : null), seconds(stats.latency_p95_seconds), stats.budget_exhaustions, approval.value, seconds(stats.grading_seconds)]) row.append(node("td", value));
    if (!complete) row.children[4].append(node("small", approval.note));
    body.append(row);
  }
  metrics.append(wrap);
  $("campaign-groups").append(metrics);
  const technical = disclosure("Technical evaluation details", "diagnostics");
  technical.append(node("pre", JSON.stringify({suite:c.suite, split:c.split, status:c.status, related_task_groups:c.families, dataset_sha256:c.dataset_sha256, method:c.intervals?.method, resamples:c.intervals?.samples, seed:c.intervals?.seed}, null, 2)));
  $("campaign-groups").append(technical);
}
function costView(total, known, complete, calls) {
  const priced = calls.filter(call => Number.isFinite(call.cost_usd)).length;
  const coverage = calls.length && priced === calls.length
    ? `All ${calls.length} recorded calls have cost estimates`
    : `${priced} of ${calls.length} recorded calls have cost estimates`;
  if (complete && total != null) return {value:money(total), note:coverage};
  return {
    value:priced ? money(known) : "Unavailable",
    note:`Incomplete cost estimate · ${coverage}${priced ? "" : ". No calls with cost estimates available"}`
  };
}
function recordedCost(calls) {
  const known = calls.reduce((sum, call) => sum + (Number.isFinite(call.cost_usd) ? call.cost_usd : 0), 0);
  return costView(known, known, calls.length > 0 && calls.every(call => Number.isFinite(call.cost_usd)), calls);
}
function tableView(caption, headers) {
  const wrap = node("div", null, "table-wrap");
  wrap.dataset.scrollKey = caption;
  wrap.tabIndex = 0;
  wrap.setAttribute("role", "region");
  wrap.setAttribute("aria-label", caption);
  const table = node("table");
  table.append(node("caption", caption, "sr-only"));
  const head = node("tr"), thead = node("thead"), body = node("tbody");
  for (const label of headers) {
    const cell = node("th", label);
    cell.scope = "col";
    head.append(cell);
  }
  thead.append(head);
  table.append(thead, body);
  wrap.append(table);
  return {wrap, body};
}
function renderSpending(report) {
  $("models").replaceChildren();
  for (const condition of ["baseline", "routed"]) {
    const summary = report.summary[condition];
    const calls = report.cases.filter(c => c.condition === condition).flatMap(c => c.accounting.calls);
    const complete = summary.recorded_costs_complete ?? (calls.length > 0 && report.cases.filter(c => c.condition === condition).every(c => c.accounting.complete));
    const cost = costView(complete ? summary.known_cost_usd : null, summary.known_cost_usd, complete, calls);
    const group = node("section", null, "spending-group");
    group.dataset.condition = condition;
    group.append(node("h3", setupLabel(condition)));
    group.append(node("p", condition === "baseline"
      ? "Uses one fixed model for task work."
      : "Chooses between models while working on tasks."));
    const subtotal = node("div", null, "spending-subtotal");
    subtotal.append(node("span", "Estimated cost"), node("strong", cost.value));
    group.append(subtotal);
    if (!complete) group.append(node("span", "Incomplete cost estimate", "partial-label"));
    group.append(node("small", cost.note));
    const list = node("ul", null, "activity-list");
    for (const [key, activity] of Object.entries(activities)) {
      const selected = calls.filter(call => activityKey(call.role) === key);
      if (!selected.length) continue;
      const entry = node("li"), heading = node("div", null, "activity-heading");
      const activityCost = recordedCost(selected);
      heading.append(node("strong", activity.label), node("span", activityCost.value));
      entry.append(heading, node("p", activity.description));
      if (selected.some(call => !Number.isFinite(call.cost_usd))) entry.append(node("small", activityCost.note));
      list.append(entry);
    }
    group.append(list);
    if (!calls.length) group.append(node("p", "No model calls were recorded for this method."));
    const details = disclosure("View model details", "model-details");
    const {wrap, body} = tableView(`${setupLabel(condition)}: recorded model costs`, ["Model", "Activity", "Estimated cost", "Calls with cost estimates"]);
    const models = [];
    for (const call of calls) {
      let model = models.find(row => row.model === call.model && row.role === call.role);
      if (!model) {
        model = {model:call.model, role:call.role, calls:[]};
        models.push(model);
      }
      model.calls.push(call);
    }
    for (const model of models) {
      const modelCost = recordedCost(model.calls), row = node("tr");
      const activity = node("td", roleLabel(model.role));
      activity.append(node("small", `Recorded activity: ${model.role || "unspecified"}`));
      row.append(node("td", model.model || "Model not recorded"), activity, node("td", modelCost.value), node("td", modelCost.note));
      body.append(row);
    }
    if (calls.length) details.append(node("p", "Scroll horizontally to see all model details.", "table-hint"), wrap);
    else details.append(node("p", "No model details available."));
    group.append(details);
    $("models").append(group);
  }
  const pricing = report.pricing;
  $("pricing").textContent = report.kind === "sample"
    ? "Illustrative prices and spending only; these are not measured results or current model prices."
    : `Pricing source: ${pricing.source === "user-configured" ? "User-configured prices" : pricing.source}. Pricing date: ${pricing.as_of}. Costs use the report's saved pricing information and are estimates, not invoices.`;
}
function renderResults(report) {
  const {wrap, body} = tableView("Task results and total time by method", ["Model selection method", "Recorded attempts", "Passed", "Did not pass", "Evaluation errors", "Awaiting result", "Total recorded time"]);
  for (const condition of ["baseline", "routed"]) {
    const s = report.summary[condition], row = node("tr");
    const setup = node("th", setupLabel(condition));
    setup.scope = "row";
    row.append(setup);
    const runs = report.cases.filter(run => run.condition === condition);
    const count = state => runs.filter(run => attemptState(run) === state).length;
    for (const value of [runs.length, s.successes, count("evaluated") - s.successes, count("error"), count("pending"), seconds(s.latency_seconds)]) row.append(node("td", value));
    body.append(row);
  }
  $("quality").replaceChildren(node("p", "Scroll horizontally to see all results and times.", "table-hint"), wrap);
}
function gapExplanation(gap) {
  const [reason, ...rest] = gap.split(":");
  const model = rest.join(":");
  switch (reason) {
    case "missing_price": return `Input/output prices are missing for ${model}.`;
    case "missing_cache_price": return `A cached-token price is missing for ${model}; input/output prices alone cannot price these calls.`;
    case "missing_usage": return `Token usage is missing for ${model}.`;
    case "unreconciled_approval_usage": return "Some model usage for checking terminal commands could not be matched to the recorded costs.";
    case "auxiliary_capture_not_ready": return "Background model-usage recording was not ready when this attempt started.";
    case "auxiliary_capture_not_settled": return "The report was saved before background model-usage recording was confirmed finished.";
    case "auxiliary_completion_missing": return "The run is missing confirmation that background model-usage recording finished.";
    case "unfinished_auxiliary_call": return "A background model call is missing its start or finish record.";
    case "auxiliary_capture_write_error": return "Some background model-usage records could not be saved.";
    case "auxiliary_capture_count_mismatch": return "The recorded number of background model calls does not match the final count.";
    case "auxiliary_session_identity_missing": return "Background model usage could not be linked to this task attempt.";
    case "auxiliary_turn_identity_missing": return "Background model usage could not be linked to the step that produced it.";
    case "auxiliary_attempt_identity_missing": return "A background model call is missing the information needed to identify it.";
    case "auxiliary_capture_identity_mismatch": return "Some background model-usage records came from a different agent process.";
    case "invalid_auxiliary_capture": return "The report's background model-usage recording information could not be read.";
    case "invalid_auxiliary_event": return "A background model-usage record could not be read.";
    case "missing_auxiliary_ledger": return "The file containing background model-usage records is missing or unreadable.";
    case "conflicting_auxiliary_event": return "Background model-usage records contain conflicting information about the same call or run.";
    case "conflicting_auxiliary_attempt": return "Two usage records disagree about which background model call they describe.";
    case "conflicting_auxiliary_usage": return "Two usage records disagree about the cost of the same background model call.";
    case "failed_upstream_calls_may_have_unreported_usage": return "Some failed provider calls may have unreported usage.";
    case "unfinished_llm_calls": return "Some model calls were unfinished when the traces were captured.";
    case "incomplete_campaign": return "Some planned task attempts have no evaluated result.";
    case "requested_route_not_observed": return "The requested route was not found in the captured trace.";
    default: return "Additional model-usage or pricing information is needed to verify the full cost. See technical details for the recorded reason.";
  }
}
function outcomeLabel(run) {
  if (attemptState(run) === "pending") return "Awaiting result";
  if (attemptState(run) === "error") return "Evaluation error";
  if (run.task_failure === "agent_budget_exhausted") return "Did not pass: step or output limit reached";
  return run.success ? "Passed" : "Did not pass";
}
function checkLabel(name) {
  const labels = {tool_use:"Used the required tools",required_files:"Created all required output files",input_unchanged:"Left the function input unchanged"};
  if (Object.hasOwn(labels, name)) return labels[name];
  const match = /^hidden_test_(\d+)$/.exec(name);
  return match ? `Function check ${Number(match[1]) + 1}` : `Output file: ${name}`;
}
function expectedAttempts(report, runs) {
  const planned = report.task_repeats ?? report.campaign?.repeats;
  return Number.isInteger(planned) && planned > 0 ? planned : Math.max(1, ...runs.map(run => (run.repeat ?? 0) + 1));
}
function taskRunSummary(runs, expected) {
  const evaluated = runs.filter(run => attemptState(run) === "evaluated");
  const passed = evaluated.filter(run => run.success).length;
  const problems = runs.filter(run => attemptState(run) === "error").length;
  const recorded = new Set(runs.map(run => run.repeat ?? 0));
  const missing = Array.from({length:expected}, (_, i) => i).filter(i => !recorded.has(i)).length + runs.filter(run => attemptState(run) === "pending").length;
  const complete = runs.length > 0 && runs.every(run => run.accounting.complete);
  const calls = runs.flatMap(run => run.accounting.calls);
  const known = runs.reduce((sum, run) => sum + run.accounting.known_cost_usd, 0);
  return {
    evaluated:evaluated.length, passed, problems, missing,
    cost:costView(complete ? known : null, known, complete, calls),
    mean:runs.length ? runs.reduce((sum, run) => sum + run.latency_seconds, 0) / runs.length : null
  };
}
function taskSetupSummary(condition, runs, expected) {
  const s = taskRunSummary(runs, expected);
  const panel = node("section", null, "task-setup");
  panel.append(node("h4", setupLabel(condition)));
  panel.append(node("p", !runs.length ? "No recorded result" : s.evaluated ? `${s.passed} / ${s.evaluated} evaluated attempts passed` : "No evaluated attempts", "task-pass-count"));
  if (s.problems) panel.append(node("p", `${s.problems} ${s.problems === 1 ? "attempt could" : "attempts could"} not be evaluated.`, "result-problem"));
  if (s.missing) panel.append(node("p", `${s.missing} ${s.missing === 1 ? "attempt has" : "attempts have"} no recorded result.`, "result-problem"));
  const values = node("dl", null, "task-metrics");
  for (const [label, value] of [["Estimated cost",s.cost.value],["Average time per attempt",seconds(s.mean)]]) values.append(node("dt", label), node("dd", value));
  panel.append(values, node("small", s.cost.note));
  return panel;
}
function renderAttempt(run, report, path) {
  const panel = node("section", null, "attempt-result");
  panel.append(node("p", outcomeLabel(run), "attempt-outcome"));
  if (attemptState(run) === "pending") {
    panel.append(node("p", "This attempt is still awaiting a valid result."));
  } else if (attemptState(run) === "error") {
    const reasons = {
      timeout:"The request timed out. This does not confirm that the remote agent stopped working.",
      http:"The service returned an HTTP error.",
      transport:"The evaluation could not connect to the agent service.",
      invalid_response:"The agent service returned a response that could not be read.",
      execution:"The agent service did not complete the task normally.",
      request_failed:"A request to the agent service failed.",
      evaluation_failed:"An execution or evaluation problem prevented a valid result.",
      missing_result:"The saved evaluation result is missing.",
      evaluation_incomplete:"The evaluation did not produce a valid completed result."
    };
    panel.append(node("p", reasons[run.execution_problem] || "The report does not include a specific explanation for this execution or evaluation problem."));
  } else if (run.task_failure === "agent_budget_exhausted") {
    panel.append(node("p", "The agent reached its step or output limit. This makes the attempt unsuccessful even if some recorded checks passed."));
  }
  const cost = costView(run.accounting.cost_usd, run.accounting.known_cost_usd, run.accounting.complete, run.accounting.calls);
  panel.append(node("p", `Estimated cost: ${cost.value}. Recorded time: ${seconds(run.latency_seconds)}.`));
  if (!run.accounting.complete) panel.append(node("small", cost.note));
  if (Array.isArray(run.checks) && run.checks.length) {
    panel.append(node("h6", "Automated check results"));
    const list = node("ul", null, "check-results");
    for (const check of run.checks) list.append(node("li", `${check.passed ? "Passed" : "Did not pass"} · ${checkLabel(check.name)}`));
    panel.append(list, node("p", "Recorded checks do not override the overall outcome shown above."));
  } else panel.append(node("p", "Individual check results are unavailable in this saved report."));
  const gaps = [...new Set(run.accounting.gaps.map(gapExplanation))];
  if (gaps.length) {
    panel.append(node("h6", "Why this cost estimate is incomplete"));
    const list = node("ul");
    for (const gap of gaps) list.append(node("li", gap));
    panel.append(list);
  }
  const logs = disclosure("Technical logs", "technical-logs diagnostics");
  logs.append(node("p", "Model-call and routing records help inspect model choices and spending. They are not the task's grading results."));
  logs.append(node("pre", JSON.stringify({calls:run.accounting.calls, decisions:run.accounting.decisions, gaps:run.accounting.gaps, execution_problem:run.execution_problem, task_failure:run.task_failure}, null, 2)));
  if (report.kind !== "sample") {
    for (const [field, label, explanation] of [["atif","Download agent trace archive (TAR.GZ)","Saved conversation and tool traces in ATIF format; the archive may include other sessions."],["events","Download model and tool event log (JSONL)","Detailed ATOF events used to inspect usage, tools, and model calls."]]) {
      if (!run[field]) continue;
      const link = node("a", label);
      link.href = new URL(run[field], new URL(path, location.href)).href;
      logs.append(node("p", explanation), link);
    }
  }
  panel.append(logs);
  return panel;
}
function renderTasks(report, path) {
  $("task-search").value = "";
  $("task-filter").value = "all";
  const ids = [...new Set([...Object.keys(report.task_details || {}), ...report.cases.map(run => run.task_id)])];
  const tasks = ids.map(id => {
    const runs = report.cases.filter(run => run.task_id === id);
    const metadata = report.task_details?.[id] || {};
    const expected = expectedAttempts(report, runs);
    const title = metadata.title || id;
    const card = node("article", null, "task-card");
    card.dataset.taskId = id;
    card.append(node("h3", title), node("p", `Task ID: ${id}`, "task-id"));
    const tags = [metadata.category && categoryLabel(metadata.category), metadata.difficulty && `Difficulty: ${metadata.difficulty}`].filter(Boolean);
    if (tags.length) card.append(node("p", tags.join(" · "), "task-tags"));
    const pair = node("div", null, "task-pair");
    for (const condition of ["baseline", "routed"]) pair.append(taskSetupSummary(condition, runs.filter(run => run.condition === condition), expected));
    card.append(pair);
    const detail = disclosure("View task and results", "task-details");
    // Build longer instructions and logs on first expansion, keeping large campaigns responsive.
    detail.addEventListener("toggle", () => {
      if (!detail.open || detail.dataset.loaded) return;
      detail.dataset.loaded = "true";
      detail.append(node("h4", "What the agent was asked to do"));
      detail.append(node("p", metadata.instructions || "Task instructions are unavailable in this saved report.", "task-instructions"));
      detail.append(node("h4", "Required outputs"));
      if (Array.isArray(metadata.outputs) && metadata.outputs.length) {
        const outputs = node("ul");
        for (const output of metadata.outputs) outputs.append(node("li", output));
        detail.append(outputs);
      } else detail.append(node("p", "A list of required output files is unavailable in this saved report. Some integration tasks are checked by their final answer instead."));
      const rounds = [...new Set([...Array.from({length:expected}, (_, i) => i), ...runs.map(run => run.repeat ?? 0)])].sort((a,b) => a-b);
      for (const repeat of rounds) {
        const attempt = node("section", null, "task-attempt");
        attempt.dataset.repeat = repeat;
        attempt.append(node("h4", `Attempt ${repeat + 1}`));
        const attemptPair = node("div", null, "task-pair");
        for (const condition of ["baseline", "routed"]) {
          const setup = node("section", null, "attempt-setup");
          setup.dataset.condition = condition;
          setup.append(node("h5", setupLabel(condition)));
          const records = runs.filter(run => run.condition === condition && (run.repeat ?? 0) === repeat);
          if (!records.length) setup.append(node("p", "No recorded result"));
          for (const run of records) setup.append(renderAttempt(run, report, path));
          attemptPair.append(setup);
        }
        attempt.append(attemptPair);
        detail.append(attempt);
      }
    });
    card.append(detail);
    const hasIssues = ["baseline", "routed"].some(condition => {
      const selected = runs.filter(run => run.condition === condition);
      const s = taskRunSummary(selected, expected);
      return s.missing > 0 || selected.some(run => !run.healthy || !run.success);
    });
    return {card, hasIssues, search:[id,title,metadata.category,metadata.family,metadata.instructions].filter(Boolean).join(" ").toLowerCase()};
  });
  $("tasks").replaceChildren(...tasks.map(task => task.card));
  const empty = node("p", "No tasks match your search and filter.", "task-empty");
  $("tasks").append(empty);
  function filterTasks() {
    const query = $("task-search").value.trim().toLowerCase();
    const issuesOnly = $("task-filter").value === "issues";
    let visible = 0;
    for (const task of tasks) {
      task.card.hidden = !(task.search.includes(query) && (!issuesOnly || task.hasIssues));
      if (!task.card.hidden) visible++;
    }
    empty.hidden = visible > 0;
    $("task-count").textContent = `${visible} of ${tasks.length} tasks shown. Filters apply only to this task list.`;
  }
  $("task-search").oninput = filterTasks;
  $("task-filter").onchange = filterTasks;
  filterTasks();
}
function renderProgress(report) {
  const panel = $("evaluation-progress"), p = report.progress;
  panel.replaceChildren();
  panel.hidden = !p;
  if (!p) return;
  const state = {running:"Running",completed:"Finished",interrupted:"Stopped",failed:"Stopped",unknown:"State not recorded"}[p.status] || "State not recorded";
  panel.append(node("strong", `${p.evaluated_attempts} of ${p.expected_attempts} task attempts evaluated`));
  panel.append(node("p", `${p.error_attempts} evaluation errors · ${p.awaiting_result_attempts} awaiting results`));
  panel.append(node("small", `Recorded evaluation state: ${state}. This describes the saved report, not a live service health check.`));
}
function renderComparison(report) {
  const c = report.cost_comparison;
  const full = report.summary.baseline.accounting_complete && report.summary.routed.accounting_complete;
  const b = c ? c.baseline.cost_usd : full ? report.summary.baseline.cost_usd : null;
  const r = c ? c.routed.cost_usd : full ? report.summary.routed.cost_usd : null;
  const savings = c ? c.savings_usd : full ? report.savings_usd : null;
  const reduction = c ? c.savings_percent : full ? report.savings_percent : null;
  const extra = savings != null && savings < 0;
  const note = c ? `${c.compared_pairs} matching task comparison${c.compared_pairs === 1 ? "" : "s"}` : "Full saved evaluation";
  $("comparison-title").textContent = c?.scope === "partial" ? "Cost comparison so far" : "Cost comparison";
  $("cards").replaceChildren();
  for (const [title, value, detail] of [
    [setupLabel("baseline"), money(b), note],
    [setupLabel("routed"), money(r), note],
    [extra ? "Estimated extra cost" : "Estimated savings", money(savings == null ? null : Math.abs(savings)), note],
    [extra ? "Cost increase" : "Cost reduction", reduction == null ? "Unavailable" : `${Math.abs(reduction).toFixed(1)}%`, "Compared with the fixed model"]
  ]) {
    const card = node("div", null, "card");
    card.append(node("h2", title), node("div", value, "value"), node("small", detail));
    $("cards").append(card);
  }
  const panel = $("comparison-summary");
  panel.replaceChildren();
  if (!c) {
    panel.append(node("p", report.kind === "sample" ? "Illustrative comparison of both methods across the sample tasks. These are not measured results." : "This older report has no interim comparison data. Regenerate it from saved artifacts to show matching task counts. Savings require complete saved costs."));
    return;
  }
  panel.append(node("strong", `${c.compared_pairs} of ${c.planned_pairs} task comparison${c.planned_pairs === 1 ? "" : "s"} included (${c.compared_pairs * 2} task attempts).`));
  const scope = node("p", "Only matching attempts with evaluated results and complete costs are compared. Costs include unsuccessful attempts, approvals and model selection.");
  if (c.compared_pairs) {
    const deltas = node("div", null, "deltas");
    const points = 100 * (c.routed.successes - c.baseline.successes) / c.compared_pairs;
    const change = (value, unit) => Math.abs(value) < 0.05 ? `0.0 ${unit}` : `${value > 0 ? "+" : ""}${value.toFixed(1)} ${unit}`;
    deltas.append(node("strong", `Pass rate ${change(points, "percentage points")}`));
    if (Number.isFinite(c.mean_latency_delta_seconds)) {
      const seconds = c.mean_latency_delta_seconds;
      const elapsed = seconds && Math.abs(seconds) < 0.1
        ? change(seconds * 1000, "ms per attempt") : change(seconds, "s per attempt");
      deltas.append(node("strong", `Mean time ${elapsed}`));
    }
    deltas.append(node("span", "Automatic selection compared with the fixed model"));
    panel.append(deltas);
    panel.append(node("p", `Passed in this comparison: fixed model ${c.baseline.successes} / ${c.baseline.attempts}; automatic model selection ${c.routed.successes} / ${c.routed.attempts}. Read savings alongside these task results.`, "comparison-passes"));
    if (b === 0) panel.append(node("p", "Percentage change is unavailable because the fixed-model cost is zero."));
  } else panel.append(node("p", "Savings are unavailable until at least one matching task comparison has evaluated results and complete costs."));
  const excluded = disclosure("Why task comparisons are excluded");
  const list = node("ul");
  for (const [key, label] of [["awaiting_result","Awaiting a result under one or both methods"],["evaluation_error","Evaluation error"],["incomplete_cost","Incomplete cost estimate"],["conflicting_records","Conflicting duplicate records"]]) list.append(node("li", `${c.excluded_pairs[key]} · ${label}`));
  excluded.append(scope, node("p", "Each excluded comparison is counted once. Conflicting records take priority, then evaluation errors, awaiting results, and incomplete costs."), list);
  panel.append(excluded);
}
function renderReport(report, path) {
  $("notice").textContent = report.kind === "sample"
    ? "Illustrative sample only. These values are not measured results or current model prices."
    : "Costs are estimates using this evaluation's saved prices. Compare task results alongside savings.";
  $("run-id").textContent = report.run_id;
  const runtime = $("runtime");
  runtime.replaceChildren();
  if (report.runtime) {
    const detail = disclosure("Runtime and configuration");
    const list = node("dl");
    const {images, ...versions} = report.runtime;
    for (const [label, value] of Object.entries({...versions, ...Object.fromEntries(
      Object.entries(images || {}).map(([name, id]) => [name + " image", id])
    ), fingerprint: report.config_sha256})) {
      list.append(node("dt", label.replaceAll("_", " ")), node("dd", value));
    }
    detail.append(list);
    runtime.append(detail);
  }
  renderProgress(report);
  renderComparison(report);
  const gaps = [...new Set(report.cases.flatMap(c => c.accounting.gaps))];
  const incomplete = report.cases.some(c => !c.accounting.complete);
  $("accounting").hidden = !incomplete;
  const reasons = gaps.length ? gaps : ["incomplete_accounting"];
  $("gaps").replaceChildren(...[...new Set(reasons.map(gapExplanation))].map(explanation => node("li", explanation)));
  $("gap-details").textContent = JSON.stringify({reasons,cases:report.cases.filter(c => c.accounting.gaps.length).map(c => ({task:c.task_id,method:setupLabel(c.condition),repeat:c.repeat,gaps:c.accounting.gaps}))}, null, 2);
  renderSpending(report);
  renderResults(report);
  renderCampaign(report);
  renderTasks(report, path);
}
