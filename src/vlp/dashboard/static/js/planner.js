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

const PROVIDER_LABEL = {manual: "I'll write it myself", template: "Build it from a template file"};
const ACTION_LABEL = {script: "lesson", "plan-only": "slide plan only", "use-plan": "lesson from the saved slide plan"};
const GENERATION_STATUS = {
  queued: "waiting", running: "working", completed: "done", failed: "failed", partial: "some failed",
  generated: "lesson created", draft: "draft created — press Finish lesson", plan_ready: "slide plan ready",
  skipped: "skipped, nothing overwritten",
};
const PROVIDER_HELP = {
  manual: "Creates an empty draft for each selected lesson. Then press Finish lesson on its row, "
    + "fill in the form and save. No JSON editing and no terminal.",
  template: "Builds the lesson from the subject's template file (templates/<lesson id>.json). A missing "
    + "template file or answer key is named on the row before anything runs.",
};
export const FORM_FIELDS = [
  ["title", "Title on screen", "input"],
  ["hook", "Opening (what the video says first)", "textarea"],
  ["heading", "Explanation heading", "input"],
  ["points", "Explanation points (one per line, up to 6)", "lines"],
  ["question", "Practice question", "textarea"],
  ["options", "Options", "options"],
  ["answer", "Correct option", "answer"],
  ["why", "Why this answer is right", "textarea"],
  ["recap_heading", "Recap heading", "input"],
  ["recap_points", "Recap points (one per line, up to 6)", "lines"],
];

export function generationHeading(job) {
  const how = PROVIDER_LABEL[job.provider] || job.provider;
  const what = ACTION_LABEL[job.action] || job.action;
  return `${how} · ${what} · ${GENERATION_STATUS[job.status] || job.status} · ${job.progress}%`;
}

export function retryableEpisodes(job) {
  return (job.results || []).filter(result => result.status === "failed" && !result.retry_note)
    .map(result => result.episode);
}

export function approvalSteps(series, rows) {
  const waiting = rows.filter(row => ["Needs approval", "Needs review"].includes(row.display_status));
  return waiting.map(row => ({
    episode: row.episode,
    status: row.display_status,
    commands: row.display_status === "Needs approval"
      ? [`vlp signoff --series ${series} ${row.episode} --by "Your name" --all`,
         `vlp approve --series ${series} ${row.episode} --by "Your name"`]
      : [`vlp signoff --series ${series} ${row.episode} --by "Your name" --all`],
  }));
}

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
  const providerLabel = el("label", "How do you want to make the lesson?");
  const provider = document.createElement("select");
  provider.className = "select";
  provider.id = "planner-generation-provider";
  for (const [value, label] of [["manual", PROVIDER_LABEL.manual], ["template", PROVIDER_LABEL.template]]) {
    const option = el("option", label);
    option.value = value;
    provider.append(option);
  }
  providerLabel.append(provider);
  const actionLabel = el("label", "What to create");
  const generationAction = document.createElement("select");
  generationAction.className = "select";
  generationAction.id = "planner-generation-action";
  for (const [value, label] of [
    ["script", "The lesson"],
    ["plan-only", "Slide plan only (template file)"],
    ["use-plan", "The lesson from its saved slide plan (template file)"],
  ]) {
    const option = el("option", label);
    option.value = value;
    generationAction.append(option);
  }
  actionLabel.append(generationAction);
  const generationButton = el("button", "Create lesson for selected", "btn btn-primary");
  generationButton.type = "submit";
  generationButton.disabled = true;
  const providerHelp = el("small", PROVIDER_HELP.manual, "planner-provider-help");
  function syncProvider() {
    providerHelp.textContent = PROVIDER_HELP[provider.value];
    for (const option of generationAction.options) {
      option.disabled = provider.value !== "template" && option.value !== "script";
    }
    if (generationAction.selectedOptions[0]?.disabled) generationAction.value = "script";
  }
  provider.addEventListener("change", syncProvider);
  generationForm.append(providerLabel, actionLabel, generationButton, providerHelp);
  syncProvider();
  const generationStatus = el("p", "Lessons you create and videos you make show their progress here.", "planner-generation-status");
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
    const rowActions = el("div", null, "planner-row-actions");
    let formRow = null;
    if (row.form) {
      const finish = el("button", "Finish lesson", "btn planner-finish");
      finish.type = "button";
      finish.setAttribute("aria-label", "Finish lesson " + row.episode);
      finish.setAttribute("aria-expanded", "false");
      finish.addEventListener("click", () => {
        if (formRow) {
          formRow.remove();
          formRow = null;
          finish.setAttribute("aria-expanded", "false");
          return;
        }
        formRow = document.createElement("tr");
        formRow.className = "planner-form-row";
        const cell = document.createElement("td");
        cell.colSpan = 5;
        cell.append(lessonForm(row, values => change({
          action: "save_lesson", episode: row.episode, lesson: JSON.stringify(values),
        }), () => finish.click()));
        formRow.append(cell);
        tr.after(formRow);
        finish.setAttribute("aria-expanded", "true");
        cell.querySelector("input, textarea")?.focus();
      });
      rowActions.append(finish);
    }
    const check = el("button", "Check lesson", "btn planner-check");
    check.type = "button";
    check.setAttribute("aria-label", "Check lesson " + row.episode);
    check.addEventListener("click", () => change({action: "check_lesson", episode: row.episode}));
    rowActions.append(check);
    if (row.can_move_draft) {
      const move = el("button", "Move draft aside", "btn planner-move-draft");
      move.type = "button";
      move.setAttribute("aria-label", "Move the empty draft of " + row.episode + " aside");
      move.addEventListener("click", () => {
        if (window.confirm(`Move the empty draft of ${row.episode} aside? A backup copy is kept. `
          + "Edited or finished lessons are never moved.")) {
          void change({action: "move_draft", episode: row.episode});
        }
      });
      rowActions.append(move);
    }
    lesson.append(rowActions);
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
  const checkResult = el("section", null, "planner-check-result");
  checkResult.setAttribute("aria-live", "polite");
  checkResult.hidden = true;
  view.append(start, add, generationForm, generationStatus, generationJobs, message, checkResult, queue, recent,
    approvalGuide(data.series, data.rows), publishPanel(data.series, selectedEpisodeIds));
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
        : generationHeading(job);
      card.append(el("strong", heading));
      if (job.preview_only) card.append(el("small", "Silent preview only; not eligible for approval or upload."));
      for (const result of job.type === "workflow" ? [] : job.results || []) {
        const detail = `${result.episode}: ${GENERATION_STATUS[result.status] || result.status}`
          + (result.error_code && !result.message ? ` · ${result.error_code}` : "")
          + (result.path ? ` · ${result.path}` : "");
        card.append(el("small", detail));
        if (result.message) card.append(el("small", result.message, "planner-reason"));
        if (result.retry_note) card.append(el("small", result.retry_note, "planner-retry-note"));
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
        const failed = retryableEpisodes(job);
        const retry = el("button", failed.length ? "Retry failed lessons" : "Retry can't help yet", "btn");
        retry.type = "button";
        retry.disabled = !failed.length;
        if (!failed.length) retry.title = "Fix the cause shown above first.";
        retry.addEventListener("click", () => {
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
      const skipped = result.skipped_reasons || (result.skipped || []).map(episode => ({
        episode, reason: `${episode} already exists, so it was skipped. Nothing was overwritten.`,
      }));
      generationStatus.textContent = `Started: ${PROVIDER_LABEL[selectedProvider] || selectedProvider}.`
        + (skipped.length ? " " + skipped.map(item => item.reason).join(" ") : "");
      try {
        await loadJobs();
      } catch (error) {
        reportJobsError(error);
      }
    } catch (error) {
      generationStatus.textContent = error.message || "The lesson could not be created.";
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
        const status = container.querySelector(".planner-message");
        status.textContent = result.result?.message || (result.result ? "Checked." : "Queue updated.");
        showResult(container.querySelector(".planner-check-result"), result.result);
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

export function showResult(box, result) {
  if (!box) return;
  box.replaceChildren();
  box.hidden = !result || (!result.problems && !result.missing && !result.warnings);
  if (box.hidden) return;
  if (result.problems) {
    box.append(el("h3", result.ok
      ? `Check lesson ${result.episode}: no problems found`
      : `Check lesson ${result.episode}: ${result.problems.length} to fix`));
  } else {
    box.append(el("h3", result.finished ? `${result.episode} saved and finished` : `${result.episode} saved as a draft`));
  }
  const items = [
    ...(result.problems || []),
    ...(result.missing || []).map(part => `Still empty: ${part}.`),
    ...(result.warnings || []),
  ];
  if (items.length) {
    const list = el("ul");
    for (const item of items) list.append(el("li", item));
    box.append(list);
  }
  for (const note of result.notes || []) box.append(el("p", note));
}

export function lessonForm(row, onSave, onCancel) {
  const values = row.form || {};
  const form = el("form", null, "planner-lesson-form");
  form.append(el("h3", `Finish lesson: ${row.topic} (${row.episode})`));
  form.append(el("p", "Write everything in your own words. What you write is shown and spoken in the video. "
    + "Write numbers as words in what is spoken, because Marathi speech cannot read digits. "
    + "You can save part of it now; the lesson stays a draft until every part is filled in.", "planner-form-help"));
  const inputs = {};
  for (const [key, label, kind] of FORM_FIELDS) {
    const id = `lesson-${row.episode}-${key}`;
    const wrap = el("label", label);
    wrap.htmlFor = id;
    if (kind === "options") {
      const group = el("fieldset", null, "planner-form-options");
      group.append(el("legend", label));
      inputs.options = [];
      for (let i = 0; i < 4; i += 1) {
        const option = document.createElement("input");
        option.id = `${id}-${i + 1}`;
        option.maxLength = 600;
        option.value = (values.options || [])[i] || "";
        option.setAttribute("aria-label", `Option ${i + 1}`);
        option.placeholder = i < 2 ? `Option ${i + 1}` : `Option ${i + 1} (optional)`;
        inputs.options.push(option);
        group.append(option);
      }
      form.append(group);
      continue;
    }
    let input;
    if (kind === "answer") {
      input = document.createElement("select");
      input.className = "select";
      input.append(el("option", "Choose…"));
      input.firstChild.value = "";
      for (let i = 1; i <= 4; i += 1) {
        const option = el("option", `Option ${i}`);
        option.value = String(i);
        input.append(option);
      }
      input.value = values.answer ? String(values.answer) : "";
    } else {
      input = document.createElement(kind === "input" ? "input" : "textarea");
      input.maxLength = kind === "lines" ? 3700 : 600;
      if (kind !== "input") input.rows = kind === "lines" ? 4 : 2;
      input.value = Array.isArray(values[key]) ? values[key].join("\n") : (values[key] || "");
    }
    input.id = id;
    input.name = key;
    wrap.append(input);
    form.append(wrap);
    inputs[key] = input;
  }
  const save = el("button", "Save", "btn btn-primary");
  save.type = "submit";
  const cancel = el("button", "Close", "btn");
  cancel.type = "button";
  cancel.addEventListener("click", onCancel);
  form.append(save, cancel);
  form.addEventListener("submit", event => {
    event.preventDefault();
    const collected = {};
    for (const [key, , kind] of FORM_FIELDS) {
      if (kind === "options") collected.options = inputs.options.map(input => input.value.trim()).filter(Boolean);
      else if (kind === "lines") collected[key] = inputs[key].value.split(/\r?\n/).map(v => v.trim()).filter(Boolean);
      else collected[key] = inputs[key].value.trim();
    }
    void onSave(collected);
  });
  return form;
}

export function approvalGuide(series, rows) {
  const box = el("details", null, "planner-approval");
  box.append(el("summary", "How to approve"));
  box.append(el("p", "Approval stays with you. Nothing is signed off, approved or uploaded automatically. "
    + "When a lesson says “Needs approval”: watch its video, then run these in a terminal with your name. "
    + "Only approved videos can be uploaded, and only as private or unlisted."));
  const steps = approvalSteps(series, rows);
  if (!steps.length) {
    box.append(el("p", "No lesson is waiting for sign-off or approval right now."));
    return box;
  }
  box.open = true;
  const list = el("ul");
  for (const step of steps) {
    const item = el("li");
    item.append(el("strong", `${step.episode} · ${step.status}`));
    for (const command of step.commands) item.append(el("code", command, "planner-command"));
    list.append(item);
  }
  box.append(list);
  return box;
}
