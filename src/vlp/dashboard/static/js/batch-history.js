import {listControls} from "./list-controls.js";
import {saved} from "./navigation.js";
import {batchPanel, istTime} from "./planner.js";
import {bulkPrepPanel} from "./prep.js";

const storageKey = "batch-history";
const pageSizes = [10, 25, 50];

function node(tag, text, cls) {
  const element = document.createElement(tag);
  if (text != null) element.textContent = text;
  if (cls) element.className = cls;
  return element;
}

export function batchWorkspace(key, isCurrent) {
  const workspace = node("div", null, "batch-workspace");
  const tabs = node("nav", null, "batch-tabs");
  tabs.setAttribute("aria-label", "Batch workspace");
  const history = key === "history" || key.startsWith("history/");
  const bulkPrep = key === "prep";
  for (const [label, href, active] of [
    ["Active Batch", "#batch", !history && !bulkPrep],
    ["Bulk Prep", "#batch/prep", bulkPrep],
    ["Batch History", "#batch/history", history],
  ]) {
    const link = node("a", label);
    link.href = href;
    if (active) link.setAttribute("aria-current", "page");
    tabs.append(link);
  }
  workspace.append(tabs);
  if (key === "history") workspace.append(historyList(isCurrent));
  else if (bulkPrep) workspace.append(bulkPrepTab(isCurrent));
  else workspace.append(batchPanel(history ? key.slice(8) : key, {historical: history}));
  return workspace;
}

function historyList(isCurrent) {
  const section = node("section", null, "batch-history");
  const message = node("p", "Loading batch history…");
  message.setAttribute("role", "status");
  const controls = node("div");
  const results = node("div", null, "batch-results");
  section.append(node("h2", "Batch History"),
    node("p", "Newest first · Start dates in IST · Exam, paper and subject use current series settings. "
      + "Completion time, duration and theme were not recorded.", "planner-batch-note"),
    controls, message, results);
  let request = 0;

  async function load(state) {
    const id = ++request;
    const params = new URLSearchParams(state);
    message.textContent = "Loading batch history…";
    try {
      const response = await fetch("/api/batches?" + params);
      const data = await response.json();
      if (id !== request || !isCurrent()) return;
      if (!response.ok) throw new Error(data.error || "History unavailable.");
      controls.replaceChildren(listControls({
        key: storageKey, state: {...state, size: data.size}, result: data, statuses: data.statuses,
        pageSizes, placeholder: "Series or run ID", onChange: load,
        filters: [
          {label: "Exam", name: "exam", values: data.options.exam},
          {label: "Series", name: "series", values: data.options.series},
          {label: "Paper", name: "paper", values: data.options.paper},
          {label: "From", name: "from"}, {label: "Through", name: "to"},
        ],
      }));
      results.replaceChildren(...data.rows.map(runCard));
      message.textContent = data.rows.length ? "" :
        Object.keys(state).some(k => !["page", "size"].includes(k) && state[k])
          ? "No matching batches. Try resetting the filters." : "No batches yet. Start a batch in Planner.";
    } catch (error) {
      if (id !== request || !isCurrent()) return;
      message.textContent = error.message || "Could not load history.";
      const reset = node("button", "Reset and reload", "btn");
      reset.onclick = () => load({page:0, size:10});
      message.append(" ", reset);
    }
  }
  let state;
  try { state = JSON.parse(saved(storageKey)); } catch { /* No saved filters. */ }
  void load(state && pageSizes.includes(state.size) ? state : {page:0, size:10});
  return section;
}

function runCard(row) {
  const card = node("article", null, "batch-record");
  const link = node("a", "View Batch", "btn");
  link.href = "#batch/history/" + encodeURIComponent(row.run_id);
  link.setAttribute("aria-label", "View Batch " + row.run_id);
  const heading = node("header");
  heading.append(node("h3", row.title), node("strong", row.status), link);
  const counts = row.counts;
  card.append(heading, node("code", row.run_id),
    node("p", [row.series, row.exam, row.paper, row.subject].filter(Boolean).join(" · ")),
    node("p", [row.created_utc && "Started " + istTime(row.created_utc, true),
      counts.total + (counts.total === 1 ? " lesson in run" : " lessons in run"), row.voice && "Voice · " + row.voice].filter(Boolean).join(" · ")),
    node("p", ["Waiting " + counts.waiting, "Working " + counts.working, "Needs you " + counts.needs_you,
      "Ready " + counts.ready, "Failed " + counts.failed, "Done " + counts.done].join(" · ")));
  return card;
}

function bulkPrepTab(isCurrent) {
  const host = node("div", null, "batch-bulk-prep");
  const msg = node("p", "Loading series for bulk preparation…");
  msg.setAttribute("role", "status");
  host.append(msg);
  fetch("/api/v2/prep/catalog").then(r => r.json()).then(data => {
    if (!isCurrent()) return;
    const series = Array.isArray(data?.series) ? data.series : [];
    host.replaceChildren(bulkPrepPanel(series, series[0]?.series || ""));
  }).catch(() => {
    if (isCurrent()) msg.textContent = "Could not load series catalog.";
  });
  return host;
}
