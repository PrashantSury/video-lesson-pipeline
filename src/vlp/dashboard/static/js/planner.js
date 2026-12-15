import { save, saved } from "./navigation.js";

const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};

let requestId = 0;
let selectedSeries = "";

async function responseData(response) {
  const text = await response.text();
  let data;
  try { data = JSON.parse(text); }
  catch { data = {}; }
  if (!response.ok) throw new Error(data.error || text || "Planner request failed.");
  return data;
}

export async function showPlanner(container, preferredSeries = "", isCurrent = () => true) {
  const loadId = ++requestId;
  const query = new URLSearchParams(location.search);
  const series = preferredSeries || selectedSeries || query.get("series") || saved("planner-series");
  container.textContent = "Loading planner…";
  try {
    const response = await fetch("/api/planner?series=" + encodeURIComponent(series));
    const data = await responseData(response);
    if (loadId !== requestId || !container.isConnected || !isCurrent()) return;
    selectedSeries = data.series;
    save("planner-series", data.series);
    renderPlanner(container, data, loadId, isCurrent);
  } catch (error) {
    if (loadId !== requestId || !container.isConnected || !isCurrent()) return;
    const message = el("p", error.message || "Planner unavailable.", "planner-error");
    message.setAttribute("role", "alert");
    container.replaceChildren(message);
  }
}

function renderPlanner(container, data, viewId, isCurrent) {
  const view = el("div", null, "planner-view");
  const toolbar = el("section", null, "planner-toolbar");
  const seriesLabel = el("label", "Series");
  seriesLabel.htmlFor = "planner-series";
  const series = document.createElement("select");
  series.id = "planner-series";
  series.className = "select";
  for (const key of data.series_options) {
    const option = el("option", key);
    option.value = key;
    option.selected = key === data.series;
    series.append(option);
  }
  seriesLabel.append(series);
  series.addEventListener("change", () => {
    save("planner-series", series.value);
    showPlanner(container, series.value);
  });
  toolbar.append(seriesLabel, el(
    "p", `${data.available_count} available · ${data.total_count} lessons`, "planner-summary",
  ));

  const start = document.createElement("form");
  start.className = "planner-start";
  start.id = "planner-start";
  const limitLabel = el("label", "Batch size");
  limitLabel.htmlFor = "planner-limit";
  const limit = document.createElement("input");
  limit.id = "planner-limit";
  limit.type = "number";
  limit.name = "limit";
  limit.min = "1";
  limit.max = "100";
  limit.value = String(Math.max(1, Math.min(5, data.available_count)));
  limit.disabled = data.available_count === 0;
  const startButton = el("button", "Start silent batch", "btn btn-primary");
  startButton.type = "submit";
  startButton.disabled = data.available_count === 0;
  start.append(limitLabel, limit, startButton);

  const add = document.createElement("form");
  add.className = "planner-add";
  add.id = "planner-add";
  const episodeLabel = el("label", "Episode ID");
  episodeLabel.htmlFor = "planner-episode";
  const episode = document.createElement("input");
  episode.id = "planner-episode";
  episode.name = "episode";
  episode.required = true;
  episode.maxLength = 128;
  episode.placeholder = "lesson-02";
  const topicLabel = el("label", "Topic");
  topicLabel.htmlFor = "planner-topic";
  const topic = document.createElement("input");
  topic.id = "planner-topic";
  topic.name = "topic";
  topic.required = true;
  topic.maxLength = 200;
  topic.placeholder = "Lesson topic";
  const addButton = el("button", "Add lesson", "btn");
  addButton.type = "submit";
  add.append(episodeLabel, episode, topicLabel, topic, addButton);

  const message = el("p", "Changes affect future planner batches only.", "planner-message");
  message.setAttribute("role", "status");

  const queueHeading = el("h2", "Production order");
  const table = document.createElement("table");
  table.className = "dense-table planner-table";
  const head = document.createElement("thead");
  const header = document.createElement("tr");
  for (const label of ["#", "Lesson", "Status", "Move"]) header.append(el("th", label));
  head.append(header);
  const body = document.createElement("tbody");
  for (const row of data.rows) {
    const tr = document.createElement("tr");
    tr.append(el("td", String(row.position)));
    const lesson = document.createElement("td");
    lesson.append(el("strong", row.topic), el("code", row.episode, "planner-episode"));
    const state = el("td", row.status, "planner-state");
    if (row.run_id) {
      state.append(document.createElement("br"));
      const batch = el("a", "Open batch");
      batch.href = "/?run=" + encodeURIComponent(row.run_id);
      state.append(batch);
    }
    tr.append(lesson, state);
    const actions = document.createElement("td");
    for (const [action, label, disabled] of [
      ["up", "↑ Up", !row.can_move_up],
      ["down", "↓ Down", !row.can_move_down],
    ]) {
      const button = el("button", label, "btn");
      button.type = "button";
      button.disabled = disabled;
      button.setAttribute("aria-label", `${label.replace(/[↑↓]/g, "").trim()} ${row.episode}`);
      button.addEventListener("click", () => change({action, episode: row.episode}));
      actions.append(button);
    }
    tr.append(actions);
    body.append(tr);
  }
  table.append(head, body);
  const tableWrapper = el("div", null, "table-wrapper");
  tableWrapper.append(table);
  const queue = el("section", null, "planner-queue");
  queue.append(queueHeading, tableWrapper);
  const recent = el("p", null, "planner-recent");
  if (data.recent_runs.length) {
    recent.append(document.createTextNode("Recent batches: "));
    data.recent_runs.forEach((run, index) => {
      if (index) recent.append(document.createTextNode(", "));
      const batch = el("a", run.slice(0, 10));
      batch.href = "/?run=" + encodeURIComponent(run);
      recent.append(batch);
    });
  } else recent.textContent = "No batches started yet.";
  view.append(toolbar, start, add, message, queue, recent);
  container.replaceChildren(view);

  async function change(fields) {
    message.textContent = "Saving planner changes…";
    message.removeAttribute("role");
    try {
      const csrf = document.querySelector('meta[name="csrf-token"]')?.content;
      if (!csrf || csrf === "__VLP_CSRF_TOKEN__") throw new Error("Reload the dashboard to refresh its security token.");
      const payload = new URLSearchParams({
        token: csrf,
        series: data.series,
        rev: data.revision,
        ...fields,
      });
      const response = await fetch("/api/planner", {
        method: "POST",
        headers: {"Content-Type": "application/x-www-form-urlencoded"},
        body: payload,
      });
      const result = await responseData(response);
      if (viewId !== requestId || !container.isConnected || !isCurrent()) return;
      if (result.plan) {
        const nextViewId = ++requestId;
        renderPlanner(container, result.plan, nextViewId, isCurrent);
        container.querySelector(".planner-message").textContent = "Queue updated.";
      } else if (result.run_id) {
        await showPlanner(container, data.series, isCurrent);
        const status = container.querySelector(".planner-message");
        if (status) status.textContent = `Batch ${result.run_id} started.`;
      }
    } catch (error) {
      if (viewId !== requestId || !container.isConnected || !isCurrent()) return;
      message.textContent = error.message || "Planner change failed.";
      message.setAttribute("role", "alert");
    }
  }

  add.addEventListener("submit", event => {
    event.preventDefault();
    void change({action: "add", episode: episode.value, topic: topic.value});
  });
  start.addEventListener("submit", event => {
    event.preventDefault();
    void change({action: "start", limit: limit.value});
  });
}
