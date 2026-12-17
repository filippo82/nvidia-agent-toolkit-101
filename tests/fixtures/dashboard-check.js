// Offline browser regression fixture. Network calls are replaced with saved data.
const nativeTimer = window.setTimeout.bind(window);
const scheduledPolls = new Map();
let pollId = 100000;
window.setTimeout = (fn, delay, ...args) => {
  if (delay === 5000) {const id = ++pollId; scheduledPolls.set(id, fn); return id;}
  return nativeTimer(fn, delay, ...args);
};
const nativeClear = window.clearTimeout.bind(window);
window.clearTimeout = id => scheduledPolls.delete(id) || nativeClear(id);
let hiddenFixture = false;
Object.defineProperty(document, "hidden", {get:() => hiddenFixture});
const cloneFixture = value => JSON.parse(JSON.stringify(value));
const partialFixture = cloneFixture(sampleFixture);
partialFixture.kind = "integration_demo";
partialFixture.run_id = "a";
partialFixture.generated_at = "2026-11-04T08:00:00Z";
partialFixture.cases = partialFixture.cases.filter(run => run.task_id === "sum" || (run.task_id === "csv" && run.condition === "baseline"));
partialFixture.progress = {status:"running",expected_attempts:6,evaluated_attempts:3,error_attempts:0,awaiting_result_attempts:3};
partialFixture.cost_comparison = {
  scope:"partial",planned_pairs:3,compared_pairs:1,
  excluded_pairs:{awaiting_result:2,evaluation_error:0,incomplete_cost:0,conflicting_records:0},
  baseline:{cost_usd:0.02,successes:1,attempts:1},routed:{cost_usd:0.007,successes:1,attempts:1},
  savings_usd:0.013,savings_percent:65
};
for (const condition of ["baseline", "routed"]) {
  const s = partialFixture.summary[condition];
  const rows = partialFixture.cases.filter(run => run.condition === condition);
  s.tasks = rows.length; s.successes = rows.length;
  s.known_cost_usd = rows.reduce((sum, run) => sum + run.accounting.known_cost_usd, 0);
  s.recorded_costs_complete = true; s.accounting_complete = false; s.cost_usd = null;
}
let reportFixture = partialFixture;
let responseFailure = null;
let heldResponse = null;
let indexFixture = [{id:"a",path:"a/report.json"},{id:"b",path:"b/report.json"}];
let fetchCount = 0;
const responseFixture = value => ({ok:true,status:200,text:async() => JSON.stringify(value)});
window.fetch = async (path, options = {}) => {
  fetchCount++;
  if (path === "reports/index.json") return responseFixture(indexFixture);
  if (path === "sample/report.json") return responseFixture(sampleFixture);
  if (heldResponse && path === "reports/a/report.json") {
    // Intentionally ignore abort here to verify stale-response protection too.
    return await new Promise(resolve => {heldResponse.resolve = resolve;});
  }
  if (responseFailure === "network") throw Error("offline");
  if (responseFailure === "json") return {ok:true,text:async() => "{broken"};
  if (responseFailure === "shape") return responseFixture({summary:{}});
  const report = cloneFixture(reportFixture);
  report.run_id = path === "reports/b/report.json" ? "b" : "a";
  return responseFixture(report);
};
const browserErrors = [];
window.addEventListener("error", event => browserErrors.push(event.message));
window.addEventListener("unhandledrejection", event => browserErrors.push(String(event.reason)));
