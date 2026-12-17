"use strict";
// The viewer reads saved snapshots only; polling never invokes the agent.
function viewKey(element) {
  if (element.id) return `id:${element.id}`;
  const parts = [];
  for (let current = element; current && current !== document.body; current = current.parentElement) {
    for (const key of ["taskId", "repeat", "condition"]) {
      if (current.dataset[key] != null) parts.push([key, current.dataset[key]]);
    }
    if (current.tagName === "DETAILS") parts.push(["detail", current.dataset.disclosure || current.querySelector(":scope > summary")?.textContent]);
  }
  if (element.tagName === "A") parts.push(["link", element.getAttribute("href")]);
  if (element.dataset.scrollKey) parts.push(["table", element.dataset.scrollKey]);
  parts.push(["tag", element.tagName]);
  return JSON.stringify(parts);
}
function saveView() {
  const active = document.activeElement;
  return {
    query:$("task-search").value, filter:$("task-filter").value,
    open:new Set([...document.querySelectorAll("details[open]")].map(viewKey)),
    scroll:new Map([...document.querySelectorAll(".table-wrap, pre")].map(el => [viewKey(el), [el.scrollLeft, el.scrollTop]])),
    focus:active ? viewKey(active) : null,
    caret:active?.selectionStart == null ? null : [active.selectionStart, active.selectionEnd, active.selectionDirection],
    x:window.scrollX, y:window.scrollY
  };
}
function restoreView(saved) {
  $("task-search").value = saved.query;
  $("task-filter").value = saved.filter;
  $("task-search").oninput();
  // Opening outer task disclosures builds their inner, lazy task details.
  for (let pass = 0; pass < 3; pass++) {
    for (const detail of document.querySelectorAll("details")) {
      if (saved.open.has(viewKey(detail)) && !detail.open) {
        detail.open = true;
        detail.dispatchEvent(new Event("toggle"));
      }
    }
  }
  for (const el of document.querySelectorAll(".table-wrap, pre")) {
    const position = saved.scroll.get(viewKey(el));
    if (position) [el.scrollLeft, el.scrollTop] = position;
  }
  const focused = [...document.querySelectorAll("[id], summary, .table-wrap, a, button")].find(el => viewKey(el) === saved.focus);
  if (focused) {
    focused.focus({preventScroll:true});
    if (saved.caret && focused.setSelectionRange) focused.setSelectionRange(...saved.caret);
  }
  window.scrollTo(saved.x, saved.y);
}
function validateReport(report) {
  if (!report || typeof report.run_id !== "string" || !report.summary?.baseline || !report.summary?.routed || !report.pricing || !Array.isArray(report.cases)) throw Error("Invalid report snapshot");
  for (const name of ["baseline", "routed"]) {
    const summary = report.summary[name];
    if (![summary.tasks, summary.successes, summary.latency_seconds, summary.known_cost_usd].every(Number.isFinite)) throw Error("Invalid report summary");
  }
  for (const run of report.cases) {
    if (!run.accounting || !Array.isArray(run.accounting.calls) || !Array.isArray(run.accounting.gaps) || !Number.isFinite(run.latency_seconds)) throw Error("Invalid task attempt");
  }
  if (report.cost_comparison) {
    const c = report.cost_comparison;
    if (!c.baseline || !c.routed || !c.excluded_pairs || !Number.isInteger(c.compared_pairs) || !Number.isInteger(c.planned_pairs)) throw Error("Invalid cost comparison");
  }
  return report;
}
let selectedPath = null;
let selectionVersion = 0;
let refreshTimer = null;
let activeFetch = null;
let lastSnapshot = null;
let renderedPath = null;
let indexText = null;
let latestReport = null;
function statusText(message = "") {
  const published = latestReport?.generated_at;
  $("update-status").textContent = message || (latestReport?.kind === "sample"
    ? "Illustrative sample. Select a saved evaluation for measured results."
    : `${published ? `Report published: ${new Date(published).toLocaleString()}.` : "Publication time is unavailable in this older report."} Checks for saved updates every 5 seconds while this tab is visible.`);
}
async function loadIndex(signal, initial = false) {
  const response = await fetch("reports/index.json", {cache:"no-cache", signal});
  // A fresh checkout has no index until the first report is published.
  if (response.status === 404 && indexText === null) return;
  if (!response.ok) throw Error("Evaluation list unavailable");
  const raw = await response.text();
  if (raw === indexText) return;
  const entries = JSON.parse(raw);
  if (!Array.isArray(entries)) throw Error("Invalid evaluation list");
  const options = [];
  for (const entry of entries) {
    if (!/^[A-Za-z0-9_-]+\/report\.json$/.test(entry.path) || typeof entry.id !== "string") continue;
    const match = entry.id.match(/^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})\d{2}Z-([a-f0-9]+)$/);
    const when = match ? `${match[1]}-${match[2]}-${match[3]} ${match[4]}:${match[5]} UTC` : entry.id;
    const suite = entry.kind === "integration_demo" ? "Demo" : entry.split;
    const option = node("option", [when, suite, entry.status, match?.[6]].filter(Boolean).join(" · "));
    option.title = entry.id;
    option.value = `reports/${entry.path}`;
    options.push(option);
  }
  const current = selectedPath || $("runs").value;
  const sample = node("option", "Sample · illustrative data");
  sample.value = "sample/report.json";
  if (current !== sample.value && !options.some(option => option.value === current)) {
    const retained = node("option", current.replace(/^reports\//, "").replace(/\/report.json$/, ""));
    retained.value = current;
    options.push(retained);
  }
  $("runs").replaceChildren(sample, ...options);
  $("runs").value = initial && options.length ? options[0].value : current;
  indexText = raw;
}
async function refresh(version = selectionVersion) {
  if (document.hidden || activeFetch || version !== selectionVersion) return;
  const controller = new AbortController();
  activeFetch = controller;
  try {
    let listError = "";
    try {await loadIndex(controller.signal);} catch (error) {
      if (error.name === "AbortError") throw error;
      listError = " Could not update the evaluation list; keeping the current selection.";
    }
    if (version !== selectionVersion || document.hidden) return;
    if (selectedPath === "sample/report.json" && renderedPath === selectedPath) {
      statusText(listError ? listError.trim() : "");
      return;
    }
    const response = await fetch(selectedPath, {cache:"no-cache", signal:controller.signal});
    if (!response.ok) throw Error(`Report request failed (${response.status})`);
    const raw = await response.text();
    if (version !== selectionVersion || document.hidden) return;
    if (raw !== lastSnapshot || renderedPath !== selectedPath) {
      const report = validateReport(JSON.parse(raw));
      const saved = renderedPath === selectedPath ? saveView() : null;
      renderReport(report, selectedPath);
      if (saved) restoreView(saved);
      latestReport = report;
      lastSnapshot = raw;
      renderedPath = selectedPath;
    }
    statusText();
    if (listError) $("update-status").textContent += listError;
  } catch (error) {
    if (version !== selectionVersion || error.name === "AbortError") return;
    statusText(`${renderedPath ? "Keeping the last displayed report." : "No report loaded yet."} Could not load the selected evaluation: ${error.message}. Retrying in 5 seconds. Serve the viewer over HTTP.`);
  } finally {
    if (activeFetch === controller) activeFetch = null;
    if (version === selectionVersion && !document.hidden) refreshTimer = setTimeout(() => refresh(version), 5000);
  }
}
function show(path) {
  selectionVersion++;
  clearTimeout(refreshTimer);
  activeFetch?.abort();
  activeFetch = null;
  selectedPath = path;
  $("runs").value = path;
  statusText("Loading selected evaluation…");
  return refresh();
}
document.addEventListener("visibilitychange", () => {
  clearTimeout(refreshTimer);
  selectionVersion++;
  activeFetch?.abort();
  activeFetch = null;
  if (!document.hidden) refresh();
});
async function init() {
  try {await loadIndex(undefined, true);} catch { /* The sample works without saved reports. */ }
  $("runs").addEventListener("change", () => show($("runs").value));
  await show($("runs").value);
}
init();
