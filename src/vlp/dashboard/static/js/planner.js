import { save, saved } from "./navigation.js";
import { publishPanel } from "./publish.js";

const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};

const STAGE_LABEL = {
  reconcile: "Waiting to start", script: "Building the lesson", validate: "Checking the lesson",
  review: "Reviewing", render: "Rendering the video", qa: "Quality check", preview: "Preparing the preview",
  stop: "Stopped",
};
const LESSON_STATUS = {
  queued: "waiting", running: "working", retry_wait: "will retry shortly", paused: "paused",
  needs_input: "needs you", failed: "failed", ready_for_review: "Ready for your review",
  skipped: "left unchanged",
};
const RUN_STATUS = {
  queued: "waiting", running: "running", paused: "paused", completed: "ready for your review",
  partial: "some lessons need you", failed: "needs you",
};

export function startedMessage(result) {
  const skipped = result.skipped || [];
  const head = result.action === "continue"
    ? `Batch ${result.run_id} continued.`
    : `Batch ${result.run_id} started.`;
  if (!skipped.length) return head;
  return head + " Not started: " + skipped.map(item => item.reason).join(" ");
}

let requestId = 0;
let selectedSeries = "";
let activeJobsPoll = null;
let jobsPollListenersBound = false;

function watchJobs(load, isActive, onError) {
  activeJobsPoll?.stop();
  let timer = null;
  let delay = 30000;
  let stopped = false;
  const stop = () => {
    stopped = true;
    if (timer !== null) window.clearTimeout(timer);
    timer = null;
  };
  const schedule = () => {
    if (stopped || document.hidden || !isActive()) return;
    timer = window.setTimeout(run, delay);
  };
  const run = async () => {
    timer = null;
    if (stopped || document.hidden || !isActive()) return;
    try {
      const busy = await load();
      delay = busy ? 5000 : 30000;
    } catch (error) {
      onError(error);
      delay = Math.min(delay * 2, 300000);
    }
    schedule();
  };
  const visibilityChanged = () => {
    if (document.hidden) {
      if (timer !== null) window.clearTimeout(timer);
      timer = null;
    } else {
      delay = 30000;
      void run();
    }
  };
  activeJobsPoll = {stop, visibilityChanged};
  if (!jobsPollListenersBound) {
    document.addEventListener("visibilitychange", () => activeJobsPoll?.visibilityChanged());
    window.addEventListener("pagehide", () => activeJobsPoll?.stop());
    jobsPollListenersBound = true;
  }
  void run();
}

async function responseData(response) {
  const text = await response.text();
  let data;
  try { data = JSON.parse(text); }
  catch { data = {}; }
  if (!response.ok) throw new Error(data.error || text || "Planner request failed.");
  return data;
}

function sourceUpload(file, series, kind, onProgress) {
  return new Promise((resolve, reject) => {
    const csrf = document.querySelector('meta[name="csrf-token"]')?.content;
    if (!csrf || csrf === "__VLP_CSRF_TOKEN__") {
      reject(new Error("Reload the dashboard to refresh its security token."));
      return;
    }
    const query = new URLSearchParams({series, kind, filename: file.name});
    const request = new XMLHttpRequest();
    request.open("POST", "/api/sources/upload?" + query);
    request.setRequestHeader("Content-Type", "application/pdf");
    request.setRequestHeader("X-VLP-Token", csrf);
    request.upload.addEventListener("progress", event => {
      if (event.lengthComputable) onProgress(Math.round(event.loaded * 100 / event.total));
    });
    request.addEventListener("load", () => {
      let data = {};
      try { data = JSON.parse(request.responseText); } catch { /* use the stable message below */ }
      if (request.status >= 200 && request.status < 300) resolve(data);
      else reject(new Error(data.error || "PDF upload failed."));
    });
    request.addEventListener("error", () => reject(new Error("PDF upload failed. Check the connection and retry.")));
    request.send(file);
  });
}

function sourceForm(series, id, action, useOcr, ocrLanguage) {
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content;
  if (!csrf || csrf === "__VLP_CSRF_TOKEN__") {
    throw new Error("Reload the dashboard to refresh its security token.");
  }
  const payload = new URLSearchParams({
    token: csrf, series, id, ocr: useOcr ? "1" : "0", ocr_lang: ocrLanguage,
  });
  return fetch(action, {
    method: "POST",
    headers: {"Content-Type": "application/x-www-form-urlencoded"},
    body: payload,
  }).then(responseData);
}

function sourceManager(series) {
  const section = el("section", null, "planner-sources");
  section.append(el("h2", "PDF sources"));
  section.append(el("p", "Add PDF sources for this series. Scanned pages can be indexed with terminal OCR options."));
  const rights = el("p", "Textbook reuse terms are your responsibility. Attribution is not permission.", "source-rights");
  section.append(rights);
  const kindLabel = el("label", "Source kind");
  kindLabel.htmlFor = "planner-source-kind";
  const kind = document.createElement("select");
  kind.id = "planner-source-kind";
  kind.className = "select";
  kind.name = "kind";
  for (const value of ["previous-papers", "practice-papers", "syllabus", "books", "answer-keys", "notes"]) {
    const option = el("option", value);
    option.value = value;
    kind.append(option);
  }
  kindLabel.append(kind);
  const fileLabel = el("label", "Choose PDF files");
  fileLabel.htmlFor = "planner-source-files";
  const files = document.createElement("input");
  files.id = "planner-source-files";
  files.type = "file";
  files.accept = ".pdf,application/pdf";
  files.multiple = true;
  files.className = "source-file-input";
  fileLabel.append(files);
  const drop = el("div", "Drop PDF files here, or use Choose PDF files.", "source-drop");
  drop.addEventListener("dragover", event => {
    event.preventDefault();
    drop.classList.add("dragging");
  });
  drop.addEventListener("dragleave", () => drop.classList.remove("dragging"));
  drop.addEventListener("drop", event => {
    event.preventDefault();
    drop.classList.remove("dragging");
    if (event.dataTransfer?.files?.length) void uploadSelected(event.dataTransfer.files);
  });
  const ocrLabel = el("label", "Use OCR for scanned pages (optional)");
  const ocr = document.createElement("input");
  ocr.type = "checkbox";
  ocr.id = "planner-source-ocr";
  const ocrControl = el("label", "OCR language");
  ocrControl.htmlFor = "planner-source-ocr-lang";
  const ocrLanguage = document.createElement("input");
  ocrLanguage.id = "planner-source-ocr-lang";
  ocrLanguage.value = "eng";
  ocrLanguage.maxLength = 32;
  ocrLanguage.pattern = "[A-Za-z+_-]{1,32}";
  ocrControl.append(ocrLanguage);
  ocrLabel.append(ocr);
  const status = el("p", "Choose one or more PDFs to upload.", "planner-source-message");
  status.setAttribute("role", "status");
  const list = el("div", null, "planner-source-list");
  section.append(kindLabel, fileLabel, drop, ocrLabel, ocrControl, status, list);
  section.append(el(
    "p", "Figure preparation and human verification remain terminal-only: `vlp sources crop`, "
      + "`vlp sources figures list`, and `vlp sources figures preview`.",
  ));

  async function refresh() {
    try {
      const response = await fetch("/api/sources?series=" + encodeURIComponent(series));
      const data = await responseData(response);
      if (!section.isConnected) return;
      rights.textContent = "Textbook reuse terms are your responsibility. Attribution is not permission."
        + (data.rights_licence_no ? ` Rights licence: ${data.rights_licence_no}.` : "");
      list.replaceChildren();
      if (!data.sources.length) {
        list.append(el("p", "No PDFs added for this series yet.", "planner-empty"));
        return;
      }
      for (const source of data.sources) {
        const row = el("div", null, "planner-source-row");
        const detail = el("div", null, "planner-source-detail");
        detail.append(el("strong", source.name), el("small", `${source.kind} · ${source.size} bytes · ${source.pages ?? "page count unavailable"}`));
        row.append(detail, el("span", source.status, `pill pill-${source.status === "ready" ? "success" :
          source.status === "failed" ? "danger" : "warning"}`));
        if (source.status === "uploaded" || source.status === "failed") {
          const retry = source.status === "failed";
          const button = el("button", retry ? "Retry processing" : "Process PDF", "btn");
          button.type = "button";
          button.addEventListener("click", async () => {
            button.disabled = true;
            status.textContent = retry ? "Retrying PDF processing…" : "Processing PDF…";
            try {
              await sourceForm(series, source.id, retry
                ? `/api/sources/process/${encodeURIComponent(source.id)}/retry`
                : "/api/sources/process", ocr.checked, ocrLanguage.value);
              status.textContent = "PDF processing started.";
              await refresh();
            } catch (error) {
              status.textContent = error.message || "PDF processing could not start.";
              status.setAttribute("role", "alert");
              button.disabled = false;
            }
          });
          row.append(button);
        }
        if (source.error_code) row.append(el("small", `Action needed: ${source.error_code}`, "planner-source-error"));
        list.append(row);
      }
    } catch (error) {
      if (section.isConnected) {
        status.textContent = error.message || "PDF sources unavailable.";
        status.setAttribute("role", "alert");
      }
    }
  }

  async function uploadSelected(fileList) {
    const selected = Array.from(fileList);
    for (const file of selected) {
      if (!file.name.toLowerCase().endsWith(".pdf")) {
        status.textContent = `${file.name}: select a PDF file.`;
        status.setAttribute("role", "alert");
        continue;
      }
      status.textContent = `Uploading ${file.name}: 0%`;
      status.setAttribute("role", "status");
      try {
        const result = await sourceUpload(file, series, kind.value, percent => {
          status.textContent = `Uploading ${file.name}: ${percent}%`;
        });
        status.textContent = `${result.name}: ${result.status}.`;
      } catch (error) {
        status.textContent = `${file.name}: ${error.message || "upload failed."}`;
        status.setAttribute("role", "alert");
      }
      await refresh();
    }
    files.value = "";
  }

  files.addEventListener("change", () => { void uploadSelected(files.files); });
  void refresh();
  return section;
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
  view.append(toolbar, sourceManager(data.series));

  const start = document.createElement("form");
  start.className = "planner-start";
  start.id = "planner-start";
  start.append(el("h2", "Make videos"));
  const voiceLabel = el("label", "Voice");
  voiceLabel.htmlFor = "planner-voice";
  const voice = document.createElement("select");
  voice.id = "planner-voice";
  voice.name = "voice";
  voice.className = "select";
  for (const [value, label] of [
    ["edge", "Real voice (needs internet; can be approved)"],
    ["silent", "Silent preview (cannot be approved)"],
  ]) {
    const option = el("option", label);
    option.value = value;
    voice.append(option);
  }
  voiceLabel.append(voice);
  const startButton = el("button", "Make videos for selected lessons", "btn btn-primary");
  startButton.type = "submit";
  startButton.disabled = true;
  const voiceNote = el(
    "small",
    "Select lessons in the table. Each one is checked first. Ready lessons are reviewed, rendered, "
      + "quality-checked and previewed, then stop at “Ready for your review”. "
      + "Nothing is approved or uploaded.",
    "planner-voice-note",
  );
  start.append(voiceLabel, startButton, voiceNote);

  const add = document.createElement("form");
  add.className = "planner-add";
  add.id = "planner-add";
  const modeLabel = el("label", "Entry mode");
  modeLabel.htmlFor = "planner-mode";
  const mode = document.createElement("select");
  mode.id = "planner-mode";
  mode.className = "select";
  for (const [value, label] of [["bulk", "Bulk"], ["single", "Single"]]) {
    const option = el("option", label);
    option.value = value;
    mode.append(option);
  }
  modeLabel.append(mode);
  const prefixLabel = el("label", "Episode ID prefix");
  prefixLabel.htmlFor = "planner-prefix";
  const prefix = document.createElement("input");
  prefix.id = "planner-prefix";
  prefix.value = data.suggested_prefix || "ep";
  prefix.maxLength = 120;
  prefixLabel.append(prefix);
  const topicsLabel = el("label", "Topics (one per line)");
  topicsLabel.htmlFor = "planner-topics";
  const topics = document.createElement("textarea");
  topics.id = "planner-topics";
  topics.rows = 4;
  topics.maxLength = 7000;
  topics.placeholder = "One topic per line";
  topicsLabel.append(topics);
  const preview = el("div", null, "planner-id-preview");
  const addButton = el("button", "Add lesson", "btn");
  addButton.type = "submit";
  add.append(modeLabel, prefixLabel, topicsLabel, preview, addButton);

  function refreshIdPreview() {
    const topicList = topics.value.split(/\r?\n/).map(value => value.trim()).filter(Boolean);
    const used = new Set((data.reserved_ids || []).map(value => value.toLowerCase()));
    const prefixValue = prefix.value.trim();
    const matches = [...used].filter(value => value.startsWith(prefixValue.toLowerCase()))
      .map(value => value.slice(prefixValue.length)).filter(value => /^\d+$/.test(value));
    const width = Math.max(2, ...matches.map(value => value.length));
    let number = matches.reduce((max, value) => Math.max(max, Number(value)), 0) + 1;
    preview.replaceChildren();
    topicList.slice(0, 32).forEach((topic, index) => {
      let episodeId = prefixValue === data.suggested_prefix && data.suggested_ids?.[index]
        ? data.suggested_ids[index]
        : `${prefixValue}${String(number).padStart(width, "0")}`;
      if (prefixValue !== data.suggested_prefix) {
        while (used.has(episodeId.toLowerCase())) {
          number += 1;
          episodeId = `${prefixValue}${String(number).padStart(width, "0")}`;
        }
      }
      number += 1;
      used.add(episodeId.toLowerCase());
      const row = el("div", null, "planner-preview-row");
      const input = document.createElement("input");
      input.type = "text";
      input.maxLength = 128;
      input.value = episodeId;
      input.setAttribute("aria-label", `Episode ID for ${topic}`);
      const title = el("span", topic);
      row.append(input, title);
      preview.append(row);
    });
    preview.dataset.topicCount = String(topicList.length);
  }
  mode.addEventListener("change", () => {
    topicsLabel.firstChild.textContent = mode.value === "single" ? "Topic" : "Topics (one per line)";
    topics.rows = mode.value === "single" ? 2 : 4;
    refreshIdPreview();
  });
  prefix.addEventListener("input", refreshIdPreview);
  topics.addEventListener("input", refreshIdPreview);
  refreshIdPreview();

  const message = el("p", "Changes affect future planner batches only.", "planner-message");
  message.setAttribute("role", "status");

  const generationForm = document.createElement("form");
  generationForm.className = "planner-generation";
  generationForm.id = "planner-generation";
  const providerLabel = el("label", "Offline provider");
  const provider = document.createElement("select");
  provider.className = "select";
  provider.id = "planner-generation-provider";
  for (const [value, label] of [["manual", "Manual draft"], ["template", "Local template"]]) {
    const option = el("option", label);
    option.value = value;
    provider.append(option);
  }
  providerLabel.append(provider);
  const actionLabel = el("label", "Script action");
  const generationAction = document.createElement("select");
  generationAction.className = "select";
  generationAction.id = "planner-generation-action";
  for (const [value, label] of [
    ["script", "Create lesson"],
    ["plan-only", "Create slide plan only"],
    ["use-plan", "Generate from saved plan"],
  ]) {
    const option = el("option", label);
    option.value = value;
    generationAction.append(option);
  }
  actionLabel.append(generationAction);
  const generationButton = el("button", "Generate selected", "btn btn-primary");
  generationButton.type = "submit";
  generationButton.disabled = true;
  generationForm.append(providerLabel, actionLabel, generationButton);
  const generationStatus = el("p", "Offline lesson generation and local workflow progress.", "planner-generation-status");
  generationStatus.setAttribute("role", "status");
  const generationJobs = el("div", null, "planner-generation-jobs");

  const queueHeading = el("h2", "Production order");
  const table = document.createElement("table");
  table.className = "dense-table planner-table";
  const head = document.createElement("thead");
  const header = document.createElement("tr");
  for (const label of ["Select", "#", "Lesson", "Status", "Move"]) header.append(el("th", label));
  head.append(header);
  const body = document.createElement("tbody");
  for (const row of data.rows) {
    const tr = document.createElement("tr");
    const selectCell = document.createElement("td");
    const selectEpisode = document.createElement("input");
    selectEpisode.type = "checkbox";
    selectEpisode.dataset.episode = row.episode;
    selectEpisode.setAttribute("aria-label", `Select ${row.topic} (${row.episode})`);
    selectEpisode.disabled = row.display_status === "Uploaded" || row.status === "uploaded";
    selectEpisode.addEventListener("change", updateGenerateButton);
    selectCell.append(selectEpisode);
    tr.append(selectCell);
    tr.append(el("td", String(row.position)));
    const lesson = document.createElement("td");
    lesson.append(el("strong", row.topic), el("code", row.episode, "planner-episode"));
    if (row.next_action) lesson.append(el("small", row.next_action, "planner-next-action"));
    if (row.reason) lesson.append(el("small", row.reason, "planner-reason"));
    const state = el("td", row.display_status || row.status, "planner-state");
    if (row.continue_run) {
      state.append(document.createElement("br"));
      const resume = el("button", "Continue", "btn planner-continue");
      resume.type = "button";
      resume.setAttribute("aria-label", "Continue the batch for " + row.episode);
      resume.addEventListener("click", () => change({action: "continue", run: row.continue_run}));
      state.append(resume);
    }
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
  view.append(start, add, generationForm, generationStatus, generationJobs, message, queue, recent,
    publishPanel(data.series, selectedEpisodeIds));
  container.replaceChildren(view);

  function selectedEpisodeIds() {
    return Array.from(container.querySelectorAll(".planner-table input[data-episode]:checked"))
      .map(input => input.dataset.episode).filter(Boolean);
  }

  function updateGenerateButton() {
    const count = selectedEpisodeIds().length;
    generationButton.disabled = count === 0;
    startButton.disabled = count === 0;
  }

  function renderGenerationJobs(jobs) {
    generationJobs.replaceChildren();
    for (const job of jobs) {
      const card = el("section", null, "planner-generation-job");
      const heading = job.type === "workflow"
        ? `Video run · ${RUN_STATUS[job.status] || job.status} · ${job.progress}% done`
        : `${job.provider} · ${job.action} · ${job.status} · ${job.progress}%`;
      card.append(el("strong", heading));
      if (job.preview_only) card.append(el("small", "Silent preview only; not eligible for approval or upload."));
      for (const result of job.type === "workflow" ? [] : job.results || []) {
        const detail = `${result.episode}: ${result.stage ? `${result.stage} · ` : ""}${result.status}`
          + (result.error_code && !result.message ? ` · ${result.error_code}` : "")
          + (result.path ? ` · ${result.path}` : "");
        card.append(el("small", detail));
        if (result.message) card.append(el("small", result.message, "planner-reason"));
      }
      if (job.type === "workflow") {
        for (const result of job.results || []) {
          const where = STAGE_LABEL[result.stage] || result.stage;
          const what = LESSON_STATUS[result.status] || result.status;
          const detail = ["ready_for_review", "skipped"].includes(result.status)
            ? `${result.episode}: ${what}` : `${result.episode}: ${where} · ${what}`;
          card.append(el("small", detail, "planner-run-lesson"));
          if (result.message) card.append(el("small", result.message, "planner-reason"));
        }
        const statuses = (job.results || []).map(result => result.status);
        if (statuses.some(status => ["needs_input", "paused", "retry_wait"].includes(status))) {
          const resume = el("button", "Continue", "btn planner-continue");
          resume.type = "button";
          resume.addEventListener("click", () => change({action: "continue", run: job.id}));
          card.append(resume);
        }
        if (statuses.some(status => ["queued", "running", "retry_wait"].includes(status))) {
          const pause = el("button", "Pause", "btn planner-pause");
          pause.type = "button";
          pause.addEventListener("click", () => change({action: "pause", run: job.id}));
          card.append(pause);
        }
        const link = el("a", "Open workflow details");
        link.href = "/?run=" + encodeURIComponent(job.id);
        card.append(link);
      } else if (["failed", "partial"].includes(job.status)) {
        const retry = el("button", "Retry failed episodes", "btn");
        retry.type = "button";
        retry.addEventListener("click", () => {
          const failed = (job.results || []).filter(result => result.status === "failed").map(result => result.episode);
          for (const input of container.querySelectorAll(".planner-table input[data-episode]")) {
            if (failed.includes(input.dataset.episode)) input.checked = true;
          }
          updateGenerateButton();
          void startGeneration(failed, job.provider, job.action);
        });
        card.append(retry);
      }
      generationJobs.append(card);
    }
  }

  async function loadJobs() {
    if (viewId !== requestId || !container.isConnected || !isCurrent()) return;
    const response = await fetch("/api/jobs?series=" + encodeURIComponent(data.series));
    const result = await responseData(response);
    const jobs = result.jobs || [];
    renderGenerationJobs(jobs);
    return jobs.some(job => ["queued", "running"].includes(job.status));
  }

  function reportJobsError(error) {
    generationStatus.textContent = error.message || "Job progress unavailable; polling will back off.";
    generationStatus.setAttribute("role", "alert");
  }

  async function startGeneration(episodes, selectedProvider, selectedAction) {
    if (!episodes.length) return;
    const csrf = document.querySelector('meta[name="csrf-token"]')?.content;
    if (!csrf || csrf === "__VLP_CSRF_TOKEN__") {
      generationStatus.textContent = "Reload the dashboard to refresh its security token.";
      generationStatus.setAttribute("role", "alert");
      return;
    }
    generationButton.disabled = true;
    generationStatus.textContent = `Starting offline generation for ${episodes.length} episode(s)…`;
    generationStatus.setAttribute("role", "status");
    try {
      const payload = new URLSearchParams({
        token: csrf, series: data.series, episodes: JSON.stringify(episodes),
        provider: selectedProvider, action: selectedAction,
      });
      const result = await responseData(await fetch("/api/generation", {
        method: "POST",
        headers: {"Content-Type": "application/x-www-form-urlencoded"},
        body: payload,
      }));
      const skipped = result.skipped || [];
      generationStatus.textContent = `Generation job ${result.id} queued.`
        + (skipped.length ? ` Skipped (already exists, not overwritten): ${skipped.join(", ")}.` : "");
      try {
        await loadJobs();
      } catch (error) {
        reportJobsError(error);
      }
    } catch (error) {
      generationStatus.textContent = error.message || "Generation could not start.";
      generationStatus.setAttribute("role", "alert");
    } finally {
      updateGenerateButton();
    }
  }

  generationForm.addEventListener("submit", event => {
    event.preventDefault();
    void startGeneration(selectedEpisodeIds(), provider.value, generationAction.value);
  });
  watchJobs(
    loadJobs,
    () => viewId === requestId && container.isConnected && isCurrent(),
    reportJobsError,
  );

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
        if (status) status.textContent = startedMessage(result);
      }
    } catch (error) {
      if (viewId !== requestId || !container.isConnected || !isCurrent()) return;
      message.textContent = error.message || "Planner change failed.";
      message.setAttribute("role", "alert");
    }
  }

  add.addEventListener("submit", event => {
    event.preventDefault();
    const topicList = topics.value.split(/\r?\n/).map(value => value.trim()).filter(Boolean);
    const idInputs = Array.from(preview.querySelectorAll("input"));
    if (!topicList.length || topicList.length > 32
        || (mode.value === "single" && topicList.length !== 1)
        || idInputs.length !== topicList.length) {
      message.textContent = mode.value === "single"
        ? "Single mode needs exactly one topic."
        : "Bulk mode needs 1 to 32 topics.";
      message.setAttribute("role", "alert");
      return;
    }
    void change({
      action: "add_many", mode: mode.value, prefix: prefix.value.trim(),
      topics: topicList.join("\n"), ids: JSON.stringify(idInputs.map(input => input.value.trim())),
    });
  });
  start.addEventListener("submit", event => {
    event.preventDefault();
    const episodes = selectedEpisodeIds();
    if (!episodes.length) {
      message.textContent = "Select lessons in the table first.";
      message.setAttribute("role", "alert");
      return;
    }
    void change({action: "run_selected", episodes: JSON.stringify(episodes), voice: voice.value});
  });
}
