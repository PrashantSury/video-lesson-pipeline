import { istTime, batchRun } from "./navigation.js";
export { istTime, batchRun };
import {createCoveragePanel, openSlideEditorDrawer} from "./slide-editor.js";
import { distinctMessages, listControls, listState, selectionMap } from "./list-controls.js";
import { ident, mediaKey, save, saved } from "./navigation.js";
import { publishPanel } from "./publish.js";
import { startHere } from "./setup.js";

const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};

function statusPill(text) {
  const label = String(text || "Planned");
  const low = label.toLowerCase();
  const tone = /ready|approved|uploaded|complete|verified|rendered/.test(low) && !/needs|missing|not/.test(low)
    ? "success"
    : /fail|block|conflict|error/.test(low)
      ? "danger"
      : /needs|draft|missing|review|pending|paused|wait/.test(low)
        ? "warning"
        : /running|working|queued/.test(low)
          ? "info"
          : "muted";
  return el("span", label, "pill pill-" + tone);
}

function openInPrepBtn(series, episode, label = "Open in Lesson Prep") {
  const btn = el("button", label, "btn btn-compact planner-open-prep");
  btn.type = "button";
  btn.setAttribute("aria-label", `${label} for ${episode}`);
  btn.addEventListener("click", () => {
    if (series && episode) {
      location.hash = "#prep/" + encodeURIComponent(series) + "/" + encodeURIComponent(episode);
    }
  });
  return btn;
}

const STAGE_LABEL = {
  reconcile: "Checking lesson content", script: "Preparing exam-focused lesson", validate: "Checking lesson content",
  review: "Preparing narration", render: "Making video", qa: "Checking video quality", preview: "Ready for review",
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

const PROVIDER_LABEL = {
  textbook: "From textbook (automatic)", manual: "I'll write it myself", template: "Build it from a template file",
};
const ACTION_LABEL = {script: "lesson", rebuild: "rebuilt lesson", "plan-only": "slide plan only", "use-plan": "lesson from the saved slide plan"};
const GENERATION_STATUS = {
  queued: "waiting", running: "working", completed: "done", failed: "failed", partial: "some failed",
  generated: "lesson created", draft: "draft created — press Finish lesson", plan_ready: "slide plan ready",
  skipped: "skipped, nothing overwritten",
};
const PROVIDER_HELP = {
  textbook: "Reads the chapter from the textbook PDF and builds the lesson by fixed rules: the story or poem, "
    + "and the new words. Nothing is made up. You can view the text it read on each row.",
  manual: "Creates an empty draft for each selected lesson. Then press Finish lesson on its row, "
    + "fill in the form and save. No JSON editing and no terminal.",
  template: "Builds the lesson from the subject's template file (templates/<lesson id>.json). A missing "
    + "template file or answer key is named on the row before anything runs.",
};
function formatDurationLabel(seconds) {
  const total = Math.max(0, Math.round(Number(seconds) || 0));
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  if (!mins) return `${secs} sec`;
  return secs ? `${mins} min ${secs} sec` : `${mins} min`;
}

function imagePanel(series, row) {
  const panel = el("details", null, "lesson-images");
  panel.append(el("summary", "Lesson images (" + row.images.length + ")"));
  panel.addEventListener("toggle", function loadImages() {
    if (!panel.open) return;
    panel.removeEventListener("toggle", loadImages);
    populateImages(panel, series, row);
  });
  return panel;
}

function populateImages(panel, series, row) {
  for (const item of row.images) {
    const box = el("div", null, "card");
    const args = {series, episode: row.episode, crop: item.key};
    const img = el("img");
    const source = item.page ? "PDF page " + item.page : "Image source";
    img.alt = "Crop from " + source;
    img.loading = "lazy";
    img.width = 160;
    img.addEventListener("error", () => img.replaceWith(el("p",
      "Crop unavailable. Check the image file and its source page.", "planner-reason")));
    img.src = "/api/lesson-image?" + new URLSearchParams(args);
    const current = row.image_slides.find(s => s.value === item.target);
    box.append(img, el("p", source + (item.printed ? " / printed page " + item.printed : "")),
      el("strong", item.status), el("p", current?.label || "Unassigned"), el("p", item.reason));
    if (item.warning && item.warning !== item.reason) box.append(el("p", item.warning, "planner-reason"));
    if (item.can_preview) {
      const preview = el("details");
      const frame = el("img");
      frame.alt = "Draft slide with image";
      frame.width = 320;
      frame.loading = "lazy";
      frame.addEventListener("error", () => frame.replaceWith(el("p",
        "Could not preview this placement. Check the crop and make sure the text fits.", "planner-reason")));
      preview.addEventListener("toggle", () => {
        if (preview.open && !frame.src) {
          frame.src = "/api/lesson-image?" + new URLSearchParams({...args, placement: "1"});
        }
      });
      preview.append(el("summary", "Preview placement"), frame);
      box.append(preview);
    }
    const error = el("p", "", "planner-reason");
    error.setAttribute("role", "alert");
    async function saveImage(mode, target = "") {
      const token = document.querySelector('meta[name="csrf-token"]')?.content;
      try {
        const result = await fetch("/api/lesson-image", {method: "POST",
          body: new URLSearchParams({...args, token, mode, target, version: row.image_version})});
        await responseData(result);
        location.reload();
      } catch (e) {
        error.textContent = e.message || "Could not save this change. Refresh and try again.";
      }
    }
    const move = el("details");
    move.append(el("summary", current ? "Move to another slide" : "Assign to a slide"));
    const select = el("select");
    select.setAttribute("aria-label", "Choose a slide");
    select.append(new Option("Choose a slide", ""));
    for (const slide of row.image_slides) {
      const option = new Option(slide.label + (slide.disabled ? " (no image space)" : ""), slide.value);
      option.disabled = slide.disabled;
      select.append(option);
    }
    const action = (label, fn) => {
      const button = el("button", label);
      button.type = "button";
      button.addEventListener("click", fn);
      return button;
    };
    move.append(select, action("Save assignment", () => {
      if (select.value) saveImage("manual", select.value);
      else error.textContent = "Choose a slide first.";
    }));
    box.append(move, action("Remove assignment", () => saveImage("removed")),
      action("Return to automatic matching", () => saveImage("auto")), error);
    panel.append(box);
  }
}

function examPrepMeta(row) {
  const hasMeta = row.exam_profile || row.quality_status || row.slide_count != null
    || row.estimated_seconds != null || row.actual_seconds != null || row.duration_note;
  if (!hasMeta) return null;
  const wrap = el("div", null, "planner-exam-meta");
  const badges = [];
  if (row.exam_profile) badges.push(`Profile: ${row.exam_profile}`);
  if (row.quality_status) badges.push(`Content: ${row.quality_status}`);
  if (row.slide_count != null) {
    const mcqs = row.mcq_count != null ? `${row.mcq_count} practice MCQ${row.mcq_count === 1 ? "" : "s"}` : null;
    badges.push([`${row.slide_count} slides`, mcqs].filter(Boolean).join(" · "));
  }
  if (row.actual_seconds != null) {
    badges.push(`Actual: ${formatDurationLabel(row.actual_seconds)}`);
  } else if (row.estimated_seconds != null) {
    badges.push(`Estimated: ${formatDurationLabel(row.estimated_seconds)}`);
  }
  if (badges.length) wrap.append(el("small", badges.join(" · "), "planner-exam-summary"));
  if (row.duration_note && (row.actual_seconds == null || row.actual_seconds < 180 || row.actual_seconds > 420)) {
    wrap.append(el("small", row.duration_note, "planner-duration-note"));
  }
  return wrap;
}

function textbookLine(series, row) {
  const info = row.textbook;
  const where = [info.chapter, info.pages ? "pages " + info.pages : ""].filter(Boolean).join(", ");
  const line = el("small", null, "planner-textbook");
  line.append(el("span", ["Textbook: " + (info.label || ""), where].filter(Boolean).join(" — ")));
  if (info.message) line.append(el("span", " " + info.message));
  if (info.has_text) {
    const link = document.createElement("a");
    link.textContent = "View the text it read";
    link.href = "/api/textbook-text?" + new URLSearchParams({series, episode: row.episode}).toString();
    link.target = "_blank";
    link.rel = "noopener";
    line.append(" ", link);
  }
  return line;
}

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

export function batchHref(run) {
  return "#batch/" + encodeURIComponent(run);
}

export const PROGRESS_FILTERS = [
  ["all", "All"], ["working", "Working"], ["needs_you", "Needs you"], ["ready", "Ready for review"],
  ["failed", "Failed"], ["done", "Done"],
];
const WORKFLOW_GROUP = {
  queued: "working", running: "working", retry_wait: "working", paused: "needs_you", needs_input: "needs_you",
  failed: "failed", ready_for_review: "ready", skipped: "done",
};
const GENERATION_GROUP = {
  queued: "working", running: "working", failed: "failed", draft: "needs_you", generated: "done",
  plan_ready: "done", skipped: "done", completed: "done",
};

function progressEntry(job, result) {
  const workflow = job.type === "workflow";
  const label = workflow
    ? (["ready_for_review", "skipped"].includes(result.status)
      ? LESSON_STATUS[result.status] || result.status
      : `${STAGE_LABEL[result.stage] || result.stage} · ${LESSON_STATUS[result.status] || result.status}`)
    : GENERATION_STATUS[result.status] || result.status;
  return {
    episode: result.episode, kind: workflow ? "video" : "lesson", job, result, label,
    group: (workflow ? WORKFLOW_GROUP : GENERATION_GROUP)[result.status] || "working",
    what: workflow ? (job.preview_only ? "Silent preview video" : "Video")
      : `${PROVIDER_LABEL[job.provider] || job.provider} · ${ACTION_LABEL[job.action] || job.action}`,
    message: result.message || null, retryNote: result.retry_note || null,
    updated: workflow ? (result.updated_utc ?? job.updated_utc) : job.updated_utc,
    path: result.path || null,
  };
}

// One row per lesson: its newest result. Older attempts of that lesson go under History.
export function lessonProgress(jobs) {
  const rows = new Map();
  for (const job of jobs || []) {
    for (const result of job.results || []) {
      if (!result?.episode) continue;
      const entry = progressEntry(job, result);
      const row = rows.get(result.episode);
      if (row) row.history.push(entry);
      else rows.set(result.episode, {...entry, history: []});
    }
  }
  const list = [...rows.values()];
  const counts = {all: list.length, working: 0, needs_you: 0, ready: 0, failed: 0, done: 0};
  for (const row of list) counts[row.group] += 1;
  return {rows: list, counts};
}

// Retry only lessons whose newest attempt failed and whose cause may now be fixed.
export function retryGroups(rows) {
  const groups = new Map();
  for (const row of rows) {
    if (row.kind !== "lesson" || row.result.status !== "failed" || row.retryNote) continue;
    const key = row.job.provider + "|" + row.job.action;
    if (!groups.has(key)) groups.set(key, {provider: row.job.provider, action: row.job.action, episodes: []});
    groups.get(key).episodes.push(row.episode);
  }
  return [...groups.values()];
}

function filterBar(counts, current, onPick, labels = PROGRESS_FILTERS) {
  const bar = el("div", null, "progress-filters");
  bar.setAttribute("role", "group");
  bar.setAttribute("aria-label", "Show lessons");
  for (const [value, label] of labels) {
    const button = el("button", `${label} (${counts[value] ?? 0})`, "btn progress-filter");
    button.type = "button";
    button.dataset.filter = value;
    button.setAttribute("aria-pressed", String(value === current));
    button.addEventListener("click", () => onPick(value));
    bar.append(button);
  }
  return bar;
}

function historyBox(items, otherRuns = false) {
  const box = el("details", null, "progress-history");
  box.append(el("summary", otherRuns ? `History (${items.length} other run${items.length === 1 ? "" : "s"})` : `History (${items.length} older)`));
  const list = el("ul");
  for (const item of items) {
    const when = istTime(item.updated, otherRuns);
    list.append(el("li", [item.what, item.label, when].filter(Boolean).join(" · ")
      + (item.message ? " — " + item.message : "")));
  }
  box.append(list);
  return box;
}

export function generationHeading(job) {
  const how = PROVIDER_LABEL[job.provider] || job.provider;
  const what = ACTION_LABEL[job.action] || job.action;
  return `${how} · ${what} · ${GENERATION_STATUS[job.status] || job.status} · ${job.progress}%`;
}

export function retryableEpisodes(job) {
  return (job.results || []).filter(result => result.status === "failed" && !result.retry_note)
    .map(result => result.episode);
}

export function approvalSteps(rows) {
  const waiting = rows.filter(row => ["Needs approval", "Needs review"].includes(row.display_status));
  return waiting.map(row => ({
    episode: row.episode,
    topic: row.topic,
    status: row.display_status,
    preview: Boolean(row.preview),
    steps: row.display_status === "Needs approval"
      ? [row.preview ? "Open Watch video and watch the whole video." : "Watch the whole video.",
         "If something is wrong, fix the lesson, then select it and press Make videos again.",
         "If it is right, it is ready for your approval. Approving is a separate step that this page never "
           + "takes for you, so nothing is approved or uploaded by accident."]
      : ["Read each review note for this lesson and check it against the book or the official answer key.",
         "If something is wrong, fix the lesson, then select it and press Make videos again.",
         "When every note is checked, the lesson moves on to “Needs approval”."],
  }));
}

export function startedMessage(result) {
  const skipped = result.skipped || [];
  const head = result.action === "continue"
    ? `Batch ${result.run_id} continued.`
    : `Batch ${result.run_id} started.`;
  if (!skipped.length) return head;
  return head + (result.action === "continue" ? " Still waiting: " : " Not started: ")
    + skipped.map(item => item.reason).join(" ");
}

let requestId = 0;
let selectedSeries = "";
// After "Create series", open "Lessons from the textbook" for that series once.
let openLessonsFor = "";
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

function csrfToken() {
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content;
  if (!csrf || csrf === "__VLP_CSRF_TOKEN__") {
    throw new Error("Reload the dashboard to refresh its security token.");
  }
  return csrf;
}

export function sourceJson(action, payload) {
  const csrf = csrfToken();
  return fetch(action, {
    method: "POST",
    headers: {"Content-Type": "application/json", "X-VLP-Token": csrf},
    body: JSON.stringify(payload),
  }).then(responseData);
}

function sourceUpload(file, series, kind, onProgress, batchId = "") {
  return new Promise((resolve, reject) => {
    let csrf;
    try { csrf = csrfToken(); }
    catch (error) { reject(error); return; }
    const params = {series, kind, filename: file.name};
    if (batchId) params.batch = batchId;
    const query = new URLSearchParams(params);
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

export function sourceForm(series, id, action, useOcr, ocrLanguage) {
  const csrf = csrfToken();
  const payload = new URLSearchParams({
    token: csrf, series, id, ocr: useOcr ? "1" : "0", ocr_lang: ocrLanguage,
  });
  return fetch(action, {
    method: "POST",
    headers: {"Content-Type": "application/x-www-form-urlencoded"},
    body: payload,
  }).then(responseData);
}

function newBatchId() {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
}

const PDF_KINDS = [
  ["auto", "Auto-detect from PDF"],
  ["textbook", "Textbook"], ["syllabus", "Syllabus"], ["previous-papers", "Question paper"],
  ["answer-keys", "Answer key"], ["practice-papers", "Practice paper"], ["notes", "Notes"],
];
const KIND_LABEL = Object.fromEntries([...PDF_KINDS, ["books", "Textbook"]]);
const SOURCE_STATUS = {
  uploaded: "staged for review", queued: "queued", processing: "being filed", ready: "ready",
  duplicate: "already added", failed: "could not be filed", cancelled: "cancelled",
};

// Stage & preview PDFs first, allowing manual corrections before confirming batch filing.
export function sourceManager(series, onChange = () => {}) {
  const box = el("details", null, "planner-sources-box");
  box.append(el("summary", "Add PDF"));
  const section = el("section", null, "planner-sources");
  box.append(section);
  section.append(el("p", "Choose auto-detect or pick the document type, then drop one or more PDFs. "
    + "Destinations are previewed from the PDF and exam config before filing."));
  const rights = el("p", "Textbook reuse terms are your responsibility. Attribution is not permission.", "source-rights");
  section.append(rights);
  const kindLabel = el("label", "Default type (or auto-detect)");
  kindLabel.htmlFor = "planner-source-kind";
  const kind = document.createElement("select");
  kind.id = "planner-source-kind";
  kind.className = "select";
  kind.name = "kind";
  for (const [value, label] of PDF_KINDS) {
    const option = el("option", label);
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
  const drop = el("div", "Drop one or more PDF files here, or use Choose PDF files.", "source-drop");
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
  const status = el("p", "Choose one or more PDFs to stage and preview.", "planner-source-message");
  status.setAttribute("role", "status");
  const previewBox = el("div", null, "planner-source-preview");
  const list = el("div", null, "planner-source-list");
  const used = el("div", null, "planner-series-files");
  section.append(kindLabel, fileLabel, drop, status, previewBox, list, used);

  let currentBatchId = "";
  const stagedBatch = new Map();

  function renderPreview() {
    previewBox.replaceChildren();
    if (!stagedBatch.size) return;
    previewBox.append(el("h3", "Staged upload preview"));
    for (const [id, entry] of stagedBatch) {
      const row = el("div", null, "planner-source-row");
      const detail = el("div", null, "planner-source-detail");
      const prev = entry.preview || {};
      const cls = prev.classification || entry.classification || {};
      const destText = prev.duplicate_of
        ? `Duplicate of ${prev.duplicate_of}`
        : (prev.proposed_path || entry.proposed_path || "Needs classification before filing");
      detail.append(
        el("strong", entry.name),
        el("small", `${cls.exam || "?"}/${cls.class || "?"} · ${cls.paper || "?"} · ${(cls.subjects && cls.subjects.join("+")) || cls.subject || "?"} · ${KIND_LABEL[cls.kind] || cls.kind || "?"}`),
        el("small", `Destination: ${destText}`),
      );
      if ((prev.missing && prev.missing.length) || (prev.config_errors && prev.config_errors.length)) {
        const warn = [...(prev.missing || []).map(m => `missing ${m}`), ...(prev.config_errors || [])].join("; ");
        detail.append(el("small", warn, "planner-source-error"));
      }
      row.append(detail);
      if (entry.status === "uploaded" || entry.status === "failed") {
        const controls = el("div", null, "planner-source-controls");
        const kindSel = document.createElement("select");
        kindSel.className = "select";
        for (const [val, lbl] of PDF_KINDS.filter(([v]) => v !== "auto")) {
          const opt = el("option", val === "textbook" ? "books" : lbl);
          opt.value = val === "textbook" ? "books" : val;
          if ((cls.kind || entry.kind) === opt.value) opt.selected = true;
          kindSel.append(opt);
        }
        const subjInput = document.createElement("input");
        subjInput.type = "text";
        subjInput.placeholder = "subject (e.g. maths)";
        subjInput.value = cls.subject || "";
        const paperInput = document.createElement("input");
        paperInput.type = "text";
        paperInput.placeholder = "paper (e.g. paper-1)";
        paperInput.value = cls.paper || "";
        const updateBtn = el("button", "Update preview", "btn");
        updateBtn.type = "button";
        updateBtn.addEventListener("click", async () => {
          updateBtn.disabled = true;
          try {
            const updated = await sourceJson("/api/sources/preview", {
              id,
              overrides: {
                kind: kindSel.value,
                subject: subjInput.value.trim() || undefined,
                paper: paperInput.value.trim() || undefined,
              },
            });
            stagedBatch.set(id, {
              ...entry,
              ...updated.item,
              preview: updated.preview,
            });
            renderPreview();
          } catch (error) {
            status.textContent = error.message || "Could not update preview.";
            status.setAttribute("role", "alert");
          }
          updateBtn.disabled = false;
        });
        controls.append(kindSel, paperInput, subjInput, updateBtn);
        row.append(controls);
      } else {
        row.append(el("span", SOURCE_STATUS[entry.status] || entry.status, "pill"));
      }
      previewBox.append(row);
    }
    const actions = el("div", null, "planner-source-actions");
    const confirmBtn = el("button", "Confirm & file batch", "btn btn-primary");
    confirmBtn.type = "button";
    confirmBtn.addEventListener("click", async () => {
      confirmBtn.disabled = true;
      try {
        await sourceJson("/api/sources/batch/confirm", {batch_id: currentBatchId, series});
        status.textContent = "Batch confirmed and queued for filing.";
        void pollBatch(currentBatchId);
      } catch (error) {
        status.textContent = error.message || "Could not confirm batch.";
        status.setAttribute("role", "alert");
        confirmBtn.disabled = false;
      }
    });
    const retryFailedBtn = el("button", "Retry failed items", "btn");
    retryFailedBtn.type = "button";
    retryFailedBtn.addEventListener("click", async () => {
      try {
        await sourceJson("/api/sources/batch/retry", {batch_id: currentBatchId, series});
        status.textContent = "Retrying failed batch items…";
        void pollBatch(currentBatchId);
      } catch (error) {
        status.textContent = error.message || "No failed items to retry.";
        status.setAttribute("role", "alert");
      }
    });
    const cancelBtn = el("button", "Cancel pending", "btn");
    cancelBtn.type = "button";
    cancelBtn.addEventListener("click", async () => {
      try {
        const res = await sourceJson("/api/sources/batch/cancel", {batch_id: currentBatchId});
        for (const item of res.items || []) stagedBatch.set(item.id, item);
        status.textContent = "Cancelled queued items (already filed PDFs preserved).";
        renderPreview();
        await refresh();
      } catch (error) {
        status.textContent = error.message || "Cancel failed.";
        status.setAttribute("role", "alert");
      }
    });
    actions.append(confirmBtn, retryFailedBtn, cancelBtn);
    previewBox.append(actions);
  }

  async function pollBatch(batchId) {
    for (let i = 0; i < 60; i++) {
      await new Promise(r => setTimeout(r, 500));
      try {
        const data = await responseData(await fetch("/api/jobs/" + encodeURIComponent(batchId)));
        const job = data.job;
        if (!job) break;
        for (const item of job.items || []) stagedBatch.set(item.id, item);
        renderPreview();
        if (["completed", "partial_failed", "cancelled"].includes(job.status)) {
          status.textContent = `Batch ${job.status}: ${job.progress}%`;
          await refresh();
          break;
        }
      } catch {
        break;
      }
    }
  }

  async function refreshUsed() {
    try {
      const data = await responseData(await fetch("/api/setup/files?series=" + encodeURIComponent(series)));
      if (!section.isConnected && !box.parentNode) return;
      used.replaceChildren(el("h3", "Files this series uses"));
      const items = el("ul");
      for (const book of data.textbooks || []) {
        const names = book.files.length ? ": " + book.files.join(", ") : "";
        items.append(el("li", book.found ? `Textbook · ${book.label} ✓${names}`
          : `Textbook · ${book.label} ✗ not on this PC yet`));
      }
      for (const file of data.exam_files || []) items.append(el("li", `${file.kind} · ${file.name}`));
      if (!items.children.length) items.append(el("li", data.problem || "No files yet.", "planner-empty"));
      used.append(items);
    } catch (error) {
      used.replaceChildren(el("p", error.message || "The file list is unavailable.", "planner-empty"));
    }
  }

  async function refresh() {
    try {
      const response = await fetch("/api/sources?series=" + encodeURIComponent(series));
      const data = await responseData(response);
      if (!section.isConnected && !box.parentNode) return;
      rights.textContent = "Textbook reuse terms are your responsibility. Attribution is not permission."
        + (data.rights_licence_no ? ` Rights licence: ${data.rights_licence_no}.` : "");
      list.replaceChildren();
      const rows = data.sources.filter(source => source.id);
      if (rows.length) list.append(el("h3", "Added from this page"));
      for (const source of rows) {
        const row = el("div", null, "planner-source-row");
        const detail = el("div", null, "planner-source-detail");
        detail.append(el("strong", source.name), el("small", `${KIND_LABEL[source.kind] || source.kind} · ${source.pages ?? "?"} pages`));
        row.append(detail, el("span", SOURCE_STATUS[source.status] || source.status, `pill pill-${source.status === "ready" ? "success" :
          source.status === "failed" ? "danger" : "warning"}`));
        if (source.status === "uploaded" || source.status === "failed") {
          const retry = source.status === "failed";
          const button = el("button", retry ? "Try again" : "File it now", "btn");
          button.type = "button";
          button.addEventListener("click", async () => {
            button.disabled = true;
            await processSource(source.id, retry);
          });
          row.append(button);
        }
        if (source.status === "failed") row.append(el("small", "This file could not be filed. Press Try again.", "planner-source-error"));
        list.append(row);
      }
    } catch (error) {
      if (section.isConnected || box.parentNode) {
        status.textContent = error.message || "The PDF list is unavailable.";
        status.setAttribute("role", "alert");
      }
    }
    void refreshUsed();
    onChange();
  }

  async function processSource(id, retry) {
    status.textContent = "Filing the PDF…";
    try {
      await sourceForm(series, id, retry
        ? `/api/sources/process/${encodeURIComponent(id)}/retry`
        : "/api/sources/process", false, "eng");
      status.textContent = "The PDF is being filed.";
    } catch (error) {
      status.textContent = error.message || "The PDF could not be filed.";
      status.setAttribute("role", "alert");
    }
    await refresh();
  }

  async function uploadSelected(fileList) {
    const selected = Array.from(fileList);
    currentBatchId = newBatchId();
    stagedBatch.clear();
    const errors = [];
    for (const file of selected) {
      if (!file.name.toLowerCase().endsWith(".pdf")) {
        errors.push(`${file.name}: choose a PDF file`);
        continue;
      }
      status.textContent = `Staging ${file.name}: 0%`;
      status.setAttribute("role", "status");
      try {
        const result = await sourceUpload(file, series, kind.value, percent => {
          status.textContent = `Staging ${file.name}: ${percent}%`;
        }, kind.value === "textbook" ? "" : currentBatchId);
        if (kind.value === "textbook" && !result.id) {
          status.textContent = `${result.name}: ${result.status === "saved" ? "saved in the shared textbook folder" : "already there"}.`;
        } else if (result.id) {
          stagedBatch.set(result.id, result);
        }
      } catch (error) {
        errors.push(`${file.name}: ${error.message || "could not be added"}`);
      }
    }
    renderPreview();
    if (errors.length) {
      status.textContent = errors.join(" · ");
      status.setAttribute("role", "alert");
    } else if (stagedBatch.size) {
      status.textContent = `Staged ${stagedBatch.size} file(s). Review classifications and press Confirm & file batch.`;
    }
    await refresh();
    files.value = "";
  }

  files.addEventListener("change", () => { void uploadSelected(files.files); });
  void refresh();
  return box;
}

const sorts = {position: "Production position", topic: "Topic", episode: "Lesson ID", status: "Status"};
const pageKey = series => "planner-list." + series;
const expandedBySeries = new Map();

export async function showPlanner(container, preferredSeries = "", isCurrent = () => true, resetSeries = false, choice = null) {
  const loadId = ++requestId;
  const query = new URLSearchParams(location.search);
  const series = resetSeries ? "" : preferredSeries || selectedSeries || query.get("series") || saved("planner-series");
  const loading = el("p", "Loading planner…", "planner-guide");
  loading.setAttribute("role", "status");
  container.replaceChildren(loading);
  try {
    const state = listState(pageKey(series), sorts);
    const url = "/api/planner?" + new URLSearchParams({series, ...state, ...(choice?.refresh ? {refresh: "1"} : {})});
    const data = choice?.reads ? await choice.reads.read(url, async response => {
      const plan = await responseData(response);
      if (!Array.isArray(plan?.rows)) throw new Error("Invalid Planner response");
      return plan;
    }) : await responseData(await fetch(url));
    if (loadId !== requestId || !container.isConnected || !isCurrent()) return;
    if (choice?.series && choice.series !== data.series) {
      return showPlanner(container, choice.series, isCurrent, false, {reads: choice.reads});
    }
    selectedSeries = data.series;
    save("planner-series", data.series);
    renderPlanner(container, data, loadId, isCurrent, state, resetSeries);
  } catch (error) {
    if (loadId !== requestId || !container.isConnected || !isCurrent()) return;
    const noSeries = /existing series/i.test(error.message || "");
    if (series && noSeries) {
      selectedSeries = "";
      save("planner-series", "");
      return showPlanner(container, "", isCurrent, true, {reads: choice?.reads});
    }
    const message = el("p", noSeries ? "There is no series yet. Press New series to create the first one."
      : error.message || "Planner unavailable.", "planner-error");
    message.setAttribute("role", "alert");
    const view = el("div", null, "planner-view");
    const setup = el("section");
    setup.append(message, startHere({onCreated: key => {
      openLessonsFor = key;
      selectedSeries = key;
      save("planner-series", key);
      void showPlanner(container, key, isCurrent);
    }}));
    guidedWorkspace(view, {}, [setup], 1);
    container.replaceChildren(view);
  }
}

// Videos grouped as exam > class > paper > subject > syllabus topic > sub-topic, with the source files.
export function groupedVideosPanel(data, actions = {}) {
  const grouped = data.grouped_videos;
  if (!grouped || !(grouped.syllabus_topics || []).length) return null;
  const panel = el("details", null, "card planner-grouped-videos");
  panel.id = "planner-grouped-videos";
  panel.open = false;
  const labels = [grouped.exam_label, grouped.class_label, grouped.paper_label, grouped.subject_label].filter(Boolean);
  const topics = grouped.syllabus_topics || [];
  const count = topics.reduce((n, unit) => n + (unit.subtopics || []).length, 0);
  panel.append(el("summary", "Videos by syllabus · " + (labels.join(" › ") || "Series") + " · " + count + " sub-topics"));
  panel.append(el("p", ["Exam: " + (grouped.exam_label || "-"), "Class: " + (grouped.class_label || "-"),
    "Paper: " + (grouped.paper_label || "-"), "Subject: " + (grouped.subject_label || "-")].join(" · "),
    "planner-grouped-path"));
  for (const unit of topics) {
    const box = el("section", null, "planner-grouped-unit");
    box.append(el("h3", unit.unit + (unit.unit_weight == null ? "" : " · " + unit.unit_weight + "%")));
    const list = el("ul");
    for (const st of unit.subtopics || []) {
      const item = el("li");
      const videos = (st.videos || []).map(v => v.episode + (v.display_status ? " (" + v.display_status + ")" : ""));
      item.append(el("strong", st.id + " " + st.objective),
        el("span", " · " + (st.stage || "Uncovered") + " · " + (videos.length ? videos.join(", ") : "No video yet")));
      for (const v of st.videos || []) {
        if (v.syllabus_lesson) item.append(syllabusLessonBox(v, actions, data.series));
      }
      list.append(item);
    }
    box.append(list);
    panel.append(box);
  }
  const unmapped = grouped.unmapped_videos || [];
  if (unmapped.length) {
    const box = el("section", null, "planner-grouped-unmapped");
    box.append(el("h3", "Textbook lessons (examples only)"));
    const list = el("ul");
    for (const v of unmapped) list.append(el("li", v.episode + " · " + (v.topic || "")));
    box.append(list);
    panel.append(box);
  }
  const files = grouped.source_files || data.source_files || {};
  const sources = el("section", null, "planner-grouped-sources");
  sources.append(el("h3", "Source files"));
  const fileList = el("ul");
  for (const book of files.textbooks || []) {
    fileList.append(el("li", "Textbook · " + book.label + ((book.files || []).length ? ": " + book.files.join(", ") : " (not on this PC yet)")));
  }
  for (const f of files.exam_files || []) fileList.append(el("li", f.kind + " · " + f.name));
  if (!fileList.children.length) fileList.append(el("li", "No source files found yet."));
  sources.append(fileList);
  panel.append(sources);
  const template = data.default_missing_template;
  if (template && template.content) {
    const box = el("details", null, "planner-default-template");
    box.id = "planner-default-template";
    box.append(el("summary", "Default template for anything missing"));
    box.append(el("p", "File: " + template.path + ". It is used for every missing source and every missing "
      + "lesson part. Missing parts stay MISSING; nothing is written by AI and no answer is invented.",
      "planner-default-template-note"));
    const pre = el("pre", JSON.stringify(template.content, null, 2), "planner-default-template-json");
    pre.setAttribute("aria-label", "Default template contents");
    box.append(pre);
    panel.append(box);
  }
  return panel;
}

const SYLLABUS_SOURCE_LABEL = {
  syllabus: "Syllabus", textbook: "Textbook", "practice-papers": "Practice papers",
  "previous-papers": "Previous papers", "answer-keys": "Answer key", "notes": "Notes", "teacher-template": "Teacher explanations",
};

// Show a message on the syllabus card of one episode, right beside its Build / Make video buttons.
function syllabusActionStatus(episode, text, role = "status") {
  for (const box of document.querySelectorAll(".planner-syllabus-lesson")) {
    if (box.dataset.episode !== episode) continue;
    const node = box.querySelector(".planner-syllabus-action-status");
    if (!node) continue;
    node.textContent = text || "";
    node.setAttribute("role", role);
  }
}

function appendSyllabusActions(box, video, actions, series) {
  const info = video.syllabus_lesson;
  const buttons = el("div", null, "planner-syllabus-actions");
  if (series) buttons.append(openInPrepBtn(series, video.episode));
  const build = el("button", info.build_label || "Build syllabus lesson", "btn planner-syllabus-build");
  build.type = "button";
  build.disabled = !info.can_build;
  build.setAttribute("aria-label", (info.build_label || "Build syllabus lesson") + " " + video.episode);
  build.addEventListener("click", () => actions.build && actions.build(video.episode, info.build_action || "script"));
  buttons.append(build);
  const make = el("button", "Make video", "btn planner-syllabus-video");
  make.type = "button";
  // can_run is false when the video is already built (Needs approval), approved, running, and so on.
  const canMake = Boolean(info.can_make_video) && video.can_run !== false;
  make.disabled = !canMake;
  make.setAttribute("aria-label", "Make video " + video.episode);
  make.addEventListener("click", () => actions.makeVideo && actions.makeVideo(video.episode));
  buttons.append(make);
  box.append(buttons);
  let note;
  if (canMake) {
    note = "The lesson is ready. Press Make video, or select it and press Make videos for selected lessons.";
  } else {
    note = info.video_reason || "";
    if (!note && video.can_run === false && video.display_status) {
      note = "A new video cannot start now. Current status: " + video.display_status + ".";
    }
    if (info.render_blocked && info.lesson_built) {
      note += (note ? " " : "")
        + "Add the missing teacher explanations in Lesson Prep, then press Rebuild syllabus lesson.";
    }
  }
  box.append(el("small", note, "planner-syllabus-video-note"));
  // Errors and progress for this card's buttons are shown here, next to the buttons.
  const actionStatus = el("p", null, "planner-syllabus-action-status");
  actionStatus.setAttribute("role", "status");
  actionStatus.setAttribute("aria-live", "polite");
  box.append(actionStatus);
}

// One syllabus sub-topic: build its lesson, see sources and pages, see what is MISSING, make the video when allowed.
function syllabusLessonBox(video, actions, series = "") {
  const info = video.syllabus_lesson;
  const box = el("div", null, "planner-syllabus-lesson");
  box.dataset.episode = video.episode;
  const missingSources = info.missing_sources || [];
  const missingParts = info.missing_part_labels || [];
  const summaryParts = [
    "Lesson: " + (info.lesson_built ? "built" : "not built yet"),
    "Teacher explanations: " + (info.teacher_template || "MISSING"),
    missingParts.length ? missingParts.length + " part(s) missing" : "all parts present",
  ];
  box.append(el("p", summaryParts.join(" · "), "planner-syllabus-lesson-state"));
  appendSyllabusActions(box, video, actions, series);
  // Tuck the raw source/status/page table behind a collapsed toggle so rows stay clean.
  const details = el("details", null, "planner-syllabus-details");
  details.append(el("summary", "Source details" + (missingSources.length ? ` (${missingSources.length} missing)` : "")));
  const table = el("table", null, "planner-syllabus-sources");
  const head = document.createElement("tr");
  for (const label of ["Source", "Status", "File", "Page"]) head.append(el("th", label));
  const thead = document.createElement("thead");
  thead.append(head);
  table.append(thead);
  const body = document.createElement("tbody");
  for (const s of info.sources || []) {
    const tr = document.createElement("tr");
    tr.dataset.status = s.status;
    tr.append(el("td", SYLLABUS_SOURCE_LABEL[s.kind] || s.kind), el("td", s.status), el("td", s.file),
      el("td", s.page + (s.from_default_template && s.status !== "MISSING" ? " (from default template)" : "")));
    body.append(tr);
  }
  table.append(body);
  details.append(table);
  details.append(el("p", "Missing sources: " + (missingSources.length
    ? missingSources.map(k => SYLLABUS_SOURCE_LABEL[k] || k).join(", ") : "none"), "planner-syllabus-missing-sources"));
  details.append(el("p", "Missing lesson parts: " + (missingParts.length ? missingParts.join("; ") : "none"),
    "planner-syllabus-missing-parts"));
  details.append(el("p", "Default template used for missing parts: " + (info.default_template || "-"),
    "planner-syllabus-default"));
  box.append(details);
  return box;
}

export function syllabusPanel(data) {
  const rows = data.syllabus || [];
  if (data.syllabus_error) return el("p", data.syllabus_error, "planner-reason");
  if (!rows.length) return null;
  const panel = el("details", null, "card");
  const missing = rows.filter(r => r.stage === "Uncovered").length;
  panel.append(el("summary", "Syllabus coverage · " + rows.length + " objectives · " + missing + " uncovered"));
  panel.append(el("p", "Subject weight " + (rows[0].subject_weight == null ? "unknown" : rows[0].subject_weight + "%")));
  const list = el("ol");
  for (const row of rows) {
    const item = el("li");
    item.append(el("strong", [row.id, row.topic, row.objective].filter((x,i,a) => a.indexOf(x) === i).join(" · ")));
    const episodes = Object.entries(row.episodes).map(([id, stage]) => id + " (" + stage + ")");
    item.append(el("p", [
      row.stage, row.weight == null ? "Weight unknown" : row.weight + "%",
      row.requires.length ? "Requires " + row.requires.join(", ") : "",
      ...episodes, row.source + " · line " + row.line,
    ].filter(Boolean).join(" · ")));
    list.append(item);
  }
  panel.append(list);
  return panel;
}

function confirmVideos(view, plan, episodes, crops, generate, drawer = null) {
  const {series, series_theme} = plan;
  if (view.querySelector(".video-confirm")) return;
  const count = episodes.length + (episodes.length === 1 ? " lesson" : " lessons");
  const dialog = el("dialog", null, "video-confirm");
  if (drawer) dialog.classList.add("lesson-drawer");
  const title = el("h2", drawer ? drawer.row.topic : "Generating " + count);
  title.id = "video-confirm-title";
  dialog.setAttribute("aria-labelledby", title.id);
  const frames = el("div", null, "video-frames");
  const empty = el("p", "No slide previews available.");
  const offPage = episodes.filter(episode => !crops.has(episode));
  const offPageNote = el("p", offPage.length
    ? "Slide previews unavailable for off-page selection: "
      + offPage.slice(0, 6).join(", ") + (offPage.length > 6 ? " (+" + (offPage.length - 6) + " more)" : "")
      + ". Visit their page in Choose Lessons to load draft placements."
    : "", "planner-summary");
  offPageNote.hidden = !offPage.length;
  function drawFrames(theme) {
    frames.replaceChildren();
    empty.textContent = "No slide previews available.";
    // Prefer different lessons before showing more slides from one lesson.
    for (let index = 0; index < 3 && frames.childElementCount < 3; index++) {
      for (const episode of episodes) {
        const crop = crops.get(episode)?.[index];
        if (!crop) continue;
        const card = el("figure");
        const img = el("img");
        img.alt = "Draft placement for " + episode;
        img.addEventListener("error", () => {
          if (card.parentNode !== frames) return;
          card.remove();
          empty.textContent = "Preview unavailable. Check image details and slide layout.";
          empty.hidden = !!frames.childElementCount;
        });
        card.append(img, el("figcaption", episode));
        frames.append(card);
        const params = new URLSearchParams({series, episode, crop, placement: "1"});
        if (theme) params.set("theme", theme);
        img.src = "/api/lesson-image?" + params;
        if (frames.childElementCount === 3) break;
      }
    }
    empty.hidden = !!frames.childElementCount;
  }
  drawFrames("");
  const voiceBox = el("fieldset");
  voiceBox.append(el("legend", "Narration voice"));
  const voiceRow = el("div", null, "planner-actions-row");
  const voiceSelect = el("select", null, "select");
  voiceSelect.id = "planner-modal-voice-preset";
  voiceSelect.setAttribute("aria-label", "Narration voice preset");
  voiceSelect.add(new Option("Loading voices…", ""));
  const previewVoiceBtn = el("button", "▶ Preview", "btn btn-compact");
  previewVoiceBtn.type = "button";
  const voiceMsg = el("small", "", "planner-summary");
  const audioPlayer = document.createElement("audio");
  audioPlayer.preload = "none";
  voiceRow.append(voiceSelect, previewVoiceBtn);
  voiceBox.append(voiceRow, voiceMsg);

  let voiceReady = false;
  let savedPreset = "";
  fetch("/api/voices?series=" + encodeURIComponent(series || "")).then(r => r.json()).then(payload => {
    const presets = Array.isArray(payload.presets) ? payload.presets : [];
    voiceSelect.replaceChildren();
    for (const p of presets) {
      const option = new Option(`${p.label} — ${p.description}`, p.id);
      option.dataset.missing = p.missing_key || "";
      voiceSelect.add(option);
    }
    const remembered = payload.selected || (presets[0]?.id || "");
    if (remembered && presets.some(p => p.id === remembered)) voiceSelect.value = remembered;
    savedPreset = voiceSelect.value;
    voiceReady = !!savedPreset;
    if (drawer) {
      voiceSelect.add(new Option("Silent preview", "silent"));
      voiceSelect.value = drawer.voice.value === "silent" ? "silent" : savedPreset;
      previewVoiceBtn.disabled = voiceSelect.value === "silent";
    }
    voiceMsg.textContent = presets.length ? `${presets.length} voice options available. Selection is saved for this series.` : "";
  }).catch(() => {
    voiceSelect.replaceChildren(new Option("Default voice", ""));
    voiceMsg.textContent = "Could not load voice presets.";
  });

  voiceSelect.addEventListener("change", async () => {
    const pid = voiceSelect.value;
    audioPlayer.pause();
    previewVoiceBtn.disabled = pid === "silent";
    if (pid === "silent") {
      voiceMsg.textContent = "Silent preview only. Series narration stays unchanged.";
      return;
    }
    if (!pid || !series) return;
    const missing = voiceSelect.selectedOptions[0]?.dataset.missing;
    if (missing) {
      voiceMsg.textContent = `Preview only. Set ${missing} in .env and restart VLP. Series voice unchanged.`;
      return;
    }
    voiceSelect.disabled = true;
    voiceMsg.textContent = "Saving voice for this series…";
    try {
      const token = document.querySelector('meta[name="csrf-token"]')?.content || "";
      const res = await fetch("/api/voices/series", {
        method: "POST",
        headers: {"Content-Type": "application/json", "X-VLP-Token": token},
        body: JSON.stringify({series, preset: pid, revision: plan.revision}),
      });
      const result = await responseData(res);
      if (result.revision) plan.revision = result.revision;
      savedPreset = pid;
      voiceMsg.textContent = "Voice saved for this series.";
    } catch (error) {
      voiceMsg.textContent = error.message || "Could not save voice. Previous voice restored.";
      voiceSelect.value = savedPreset;
    } finally {
      voiceSelect.disabled = false;
    }
  });

  previewVoiceBtn.addEventListener("click", () => {
    const pid = voiceSelect.value;
    if (!pid) return;
    if (!voiceSelect.selectedOptions[0]?.dataset.missing) voiceMsg.textContent = "Playing voice sample…";
    audioPlayer.src = "/api/voices/preview/" + encodeURIComponent(pid);
    audioPlayer.play().catch(() => {
      voiceMsg.textContent = "Voice sample unavailable. Check your connection and retry.";
    });
  });

  const themes = el("fieldset");
  const options = el("div", null, "video-themes");
  const hint = el("p", "Loading themes…");
  themes.append(el("legend", "Video theme"), hint, options);
  const status = el("p", "", "planner-reason");
  status.setAttribute("role", "alert");
  const actions = el("div", null, "video-actions");
  const back = el("button", "Back to edit", "btn");
  const confirm = el("button", "Looks good — Generate " + count, "btn btn-primary");
  back.type = confirm.type = "button";
  actions.append(back, confirm);
  const content = el("div", null, "video-options");
  content.append(el("h3", "Draft slide previews"), frames, empty, offPageNote, voiceBox, themes);
  const opener = drawer?.opener || document.activeElement;
  if (drawer) {
    const {row, details, home} = drawer;
    const wasOpen = details.open;
    const info = el("p", [row.episode, row.display_status || row.status].filter(Boolean).join(" · "));
    const themeMeta = row.theme
      ? "Theme override: " + String(row.theme).replaceAll("_", " ")
      : series_theme
        ? "Using series theme: " + String(series_theme).replaceAll("_", " ")
        : "";
    const themeLine = themeMeta ? el("p", themeMeta, "planner-summary") : null;
    const total = row.images?.length || 0;
    const placed = (row.images || []).filter(item => item.can_preview).length;
    const summary = el("p", total ? "Image previews available: " + placed + " of " + total : "No images matched yet.");
    details.open = true;
    const tools = details.querySelector(".lesson-tools");
    content.prepend(details, summary);
    if (themeLine) content.prepend(themeLine);
    if (row.next_action) content.prepend(el("p", row.next_action, "drawer-next"));
    content.append(el("h3", "Lesson tools"), tools);
    const label = el("label", "Voice ");
    label.append(voiceSelect);
    voiceBox.remove();
    content.prepend(voiceMsg);
    back.textContent = "Close";
    confirm.textContent = "Make video";
    confirm.disabled = !drawer.selectable;
    actions.prepend(label, previewVoiceBtn);
    dialog.append(title, info, actions, status, content);
    dialog.addEventListener("close", () => {
      details.append(tools);
      details.open = wasOpen;
      home.append(details);
    });
  } else {
    dialog.append(title, content, status, actions);
  }
  view.append(dialog);
  dialog.addEventListener("close", () => {
    audioPlayer.pause();
    dialog.remove();
    if (opener?.isConnected && typeof opener.focus === "function") opener.focus({preventScroll: true});
  });
  dialog.addEventListener("cancel", event => {
    if (back.disabled) event.preventDefault();
  });
  back.onclick = () => dialog.close();
  dialog.showModal();

  function addChoice(name, label, description = "") {
    const choice = el("label");
    if (description) choice.title = description;
    const radio = el("input");
    radio.type = "radio";
    radio.name = "video-theme";
    radio.value = name;
    radio.checked = !name;
    radio.addEventListener("change", () => {
      if (radio.checked) drawFrames(name);
    });
    if (name) {
      const img = el("img");
      img.alt = "";
      img.onerror = () => img.remove();
      img.src = "/api/themes/preview/" + encodeURIComponent(name) + "?scene=hook";
      choice.append(img);
    }
    choice.append(radio, document.createTextNode(label));
    options.append(choice);
  }
  addChoice("", "Keep current themes");
  fetch("/api/themes").then(responseData).then(data => {
    if (!dialog.open) return;
    const catalog = Array.isArray(data.themes) ? data.themes.filter(t => t?.name) : [];
    if (!catalog.length) throw new Error();
    hint.textContent = "Confirming saves the theme to the selected lessons before generation.";
    for (const {name, vibe, best_for} of catalog) {
      const label = name.replaceAll("_", " ").replace(/\b\w/g, c => c.toUpperCase());
      addChoice(name, label + (name === series_theme ? " (series default)" : ""), [vibe, best_for].filter(Boolean).join(" · "));
    }
  }).catch(() => {
    hint.textContent = "Themes unavailable. Your current settings will be used.";
  });

  let savedCount = 0;
  confirm.onclick = async () => {
    if (confirm.disabled) return;
    if (voiceSelect.disabled || !voiceReady) {
      status.textContent = "Wait for voice settings to load or save. Reopen if loading failed.";
      return;
    }
    if (voiceSelect.value !== "silent" && voiceSelect.value !== savedPreset) {
      status.textContent = "This voice is preview only. Choose a configured voice before generating.";
      return;
    }
    if (drawer) drawer.voiceValue = voiceSelect.value === "silent" ? "silent" : "edge";
    const theme = options.querySelector("input:checked").value;
    confirm.disabled = back.disabled = themes.disabled = true;
    content.inert = true;
    actions.inert = true;
    try {
      while (theme && savedCount < episodes.length) {
        const episode = episodes[savedCount];
        status.textContent = "Saving theme for " + episode + "…";
        await responseData(await fetch("/api/themes/lesson", {
          method: "POST",
          body: new URLSearchParams({token: csrfToken(), series, episode, theme}),
        }));
        savedCount++;
      }
    } catch (error) {
      status.textContent = "Could not save theme for " + episodes[savedCount] + ". " + error.message +
        " Saved " + savedCount + " of " + episodes.length + ". No videos started.";
      content.inert = actions.inert = false;
      confirm.disabled = back.disabled = false;
      themes.disabled = savedCount > 0;
      return;
    }
    dialog.close();
    generate();
  };
}

// Keep the existing forms mounted so navigation never discards an edit.
function guidedWorkspace(view, data, panels, initial, review) {
  // Streamlined 2-tab workspace: "Plan & Generate" (series switcher + lessons + inline theme/voice)
  // and "Queue & Status" (live jobs + recent runs + approval/publish). Zero Back/Next bouncing.
  const nav = el("nav", null, "planner-steps");
  nav.setAttribute("aria-label", "Planner views");
  const guide = el("section", null, "planner-guide");
  const heading = el("h2");
  heading.tabIndex = -1;
  const hint = el("span");
  hint.setAttribute("role", "status");
  guide.append(heading, hint);
  const context = el("div", null, "planner-context");
  const activeMeta = (Array.isArray(data.series_catalog) ? data.series_catalog : []).find(item => item.key === data.series);
  const pathParts = activeMeta ? [activeMeta.exam, activeMeta.level, activeMeta.paper, activeMeta.subject].filter(Boolean) : [];
  const contextLabel = el("strong", data.series || "No series selected");
  if (pathParts.length) contextLabel.title = pathParts.join(" / ");
  const change = el("button", "Switch series / Add PDF", "btn btn-compact");
  change.type = "button";
  change.setAttribute("aria-expanded", "false");
  context.append(contextLabel, change);
  const side = el("aside", null, "planner-context-card");
  const total = el("strong");
  const ids = el("p");
  const pageSummary = el("small", null, "planner-page-summary");
  side.append(total, pageSummary, ids);
  const bar = el("div", null, "planner-actions");
  const status = el("span");
  const queueBtn = el("button", "Queue & Status", "btn");
  queueBtn.type = "button";
  const next = el("button", null, "btn btn-primary");
  next.type = "button";
  bar.append(status, queueBtn, next);

  let mode = initial === 5 ? "queue" : "plan";
  let showSetup = !data.series || initial === 1;
  let confirmingNow = false;
  let selected = [];
  let empty = false;
  let visibleCount = 0;
  let totalCount = Number(data.total_count) || 0;

  const planTab = el("button");
  planTab.type = "button";
  planTab.append(el("b", "1"), el("span", "Plan & Generate"));
  planTab.addEventListener("click", () => switchMode("plan"));

  const queueTab = el("button");
  queueTab.type = "button";
  queueTab.append(el("b", "2"), el("span", "Queue & Status"));
  queueTab.addEventListener("click", () => switchMode("queue"));
  nav.append(planTab, queueTab);

  const [setupPanel, lessonsPanel, settingsPanel, , monitorPanel] = panels;
  const content = el("div", null, "planner-content");
  if (setupPanel) content.append(setupPanel);
  if (lessonsPanel) content.append(lessonsPanel);
  if (settingsPanel) content.append(settingsPanel);
  if (monitorPanel) content.append(monitorPanel);
  const layout = el("div", null, "planner-layout");
  layout.append(content, side);
  const topbarSlot = document.getElementById("topbar-center");
  if (topbarSlot) {
    topbarSlot.replaceChildren(nav);
    view.append(context, guide, layout, bar);
  } else {
    view.append(nav, context, guide, layout, bar);
  }

  function draw() {
    const count = selected.length;
    const valid = !!data.series;
    const inPlan = mode === "plan";
    if (confirmingNow) {
      heading.textContent = "Confirm videos";
      hint.textContent = "Preview themes and confirm before starting the batch.";
    } else if (inPlan) {
      heading.textContent = !valid ? "Choose a series" : empty ? "No lessons found" : "Plan & generate lessons";
      hint.textContent = !valid
        ? "Select or create a series to start planning."
        : empty
          ? "Reset filters or open Lesson Prep to add lessons."
          : count
            ? `${count} selected — tweak voice/theme below or click Generate.`
            : "Select lessons below to generate, or open any lesson in Lesson Prep.";
    } else {
      heading.textContent = "Queue & status";
      hint.textContent = "Track active runs, inspect exact error causes, and review finished videos.";
    }

    planTab.disabled = false;
    queueTab.disabled = !valid;
    if (inPlan) {
      planTab.setAttribute("aria-current", "step");
      queueTab.removeAttribute("aria-current");
    } else {
      queueTab.setAttribute("aria-current", "step");
      planTab.removeAttribute("aria-current");
    }
    planTab.classList.toggle("is-complete", !inPlan && valid);
    planTab.children[0].textContent = (!inPlan && valid) ? "✓" : "1";

    if (setupPanel) setupPanel.hidden = !(inPlan && (!valid || showSetup));
    if (lessonsPanel) lessonsPanel.hidden = !(inPlan && valid);
    if (settingsPanel) settingsPanel.hidden = !(inPlan && valid && count > 0);
    if (monitorPanel) monitorPanel.hidden = inPlan;

    change.hidden = !inPlan || !valid;
    change.textContent = showSetup ? "Hide series switcher" : "Switch series / Add PDF";
    change.setAttribute("aria-expanded", String(showSetup));

    const summary = count + " selected";
    total.textContent = valid ? (inPlan ? summary : "Series overview") : "Series required";
    pageSummary.textContent = inPlan
      ? (empty ? "No matching lessons on this page." : `Showing ${visibleCount} of ${totalCount} matching lessons.`)
      : pathParts.join(" · ");
    ids.textContent = count
      ? selected.slice(0, 12).join(", ") + (count > 12 ? ` … (+${count - 12} more)` : "")
      : valid ? `${data.available_count} available of ${data.total_count}` : "No lessons yet";
    status.textContent = valid ? (inPlan ? summary : data.series) : "Series required";

    queueBtn.hidden = !inPlan || !valid;
    next.disabled = inPlan && (!valid || !count);
    next.textContent = inPlan
      ? (count ? `Generate ${count} selected` : "Select lessons to generate")
      : "Back to Plan & Generate";
  }

  function switchMode(target) {
    if (target === "queue" && !data.series) return;
    mode = target;
    draw();
    heading.focus({preventScroll: true});
    view.scrollIntoView?.({block: "start"});
  }

  change.onclick = () => {
    showSetup = !showSetup;
    draw();
  };
  queueBtn.onclick = () => switchMode("queue");
  next.onclick = () => {
    if (mode === "queue") {
      switchMode("plan");
    } else if (selected.length > 0) {
      review();
    }
  };
  draw();
  return {
    side,
    update(values, noRows, visible = 0, matched = totalCount) {
      selected = values;
      empty = noRows;
      visibleCount = visible;
      totalCount = matched;
      draw();
    },
    confirming(dialog) {
      confirmingNow = true;
      draw();
      dialog.addEventListener("close", () => {
        confirmingNow = false;
        draw();
      }, {once: true});
    },
  };
}

function renderPlanner(container, data, viewId, isCurrent, state, resetSeries = false) {
  const summary = data.summary || data.rows;
  const selectable = row => row.display_status !== "Uploaded" && row.status !== "uploaded";
  const eligible = summary.filter(selectable).map(row => row.episode);
  const selection = selectionMap("planner-selection." + data.series, eligible);
  const expanded = expandedBySeries.get(data.series) || new Set();
  expandedBySeries.set(data.series, expanded);
  let pageRequest = 0;
  let saving = false;
  let generating = false;
  const MAX_VIDEO_BATCH = 100;
  const MAX_GENERATION_BATCH = 32;
  const view = el("div", null, "planner-view");
  const toolbar = el("section", null, "planner-toolbar");
  const catalog = Array.isArray(data.series_catalog) && data.series_catalog.length
    ? data.series_catalog
    : (data.series_options || []).map(key => ({
      key, title: key, exam: "", level: "", paper: "", subject: "", language: "", episode_count: 0, invalid: false,
    }));
  const metaOf = key => catalog.find(item => item.key === key) || {
    key, title: key, exam: "", level: "", paper: "", subject: "", language: "", episode_count: 0, invalid: false,
  };
  const seriesPath = item => [item.exam, item.level, item.paper, item.subject].filter(Boolean).join(" · ");
  const seriesLabel = el("label", "Series");
  seriesLabel.htmlFor = "planner-series";
  const series = document.createElement("select");
  series.id = "planner-series";
  series.className = "select";
  function fillSeriesOptions(items) {
    const allowed = items.some(item => item.key === data.series)
      ? items
      : [metaOf(data.series), ...items];
    series.replaceChildren();
    for (const item of allowed) {
      const path = seriesPath(item);
      const label = path ? `${item.key} (${path})` : item.key;
      const option = el("option", item.invalid ? `${item.key} (unreadable)` : label);
      option.value = item.key;
      option.selected = item.key === data.series;
      series.append(option);
    }
  }
  fillSeriesOptions(catalog);
  seriesLabel.append(series);
  series.addEventListener("change", () => {
    save("planner-series", series.value);
    showPlanner(container, series.value, isCurrent);
  });
  const activeEntry = metaOf(data.series);
  const breadcrumb = el("p", null, "planner-breadcrumb");
  const activePath = seriesPath(activeEntry);
  breadcrumb.textContent = [
    activePath || "No exam mapping yet",
    activeEntry.language ? `Language: ${activeEntry.language}` : "",
    activeEntry.title && activeEntry.title !== data.series ? activeEntry.title : "",
  ].filter(Boolean).join(" · ");
  const hierarchy = el("div", null, "planner-hierarchy");
  if (catalog.length > 1) {
    const filters = el("div", null, "planner-series-filters");
    const makeFilter = (id, label, values, format = v => v) => {
      const wrap = el("label", label);
      wrap.htmlFor = id;
      const select = document.createElement("select");
      select.id = id;
      select.className = "select";
      select.append(new Option(`All ${label.toLowerCase()}`, ""));
      for (const value of values) select.append(new Option(format(value), value));
      wrap.append(select);
      return [wrap, select];
    };
    const distinct = field => [...new Set(catalog.map(item => item[field]).filter(Boolean))].sort();
    const exams = distinct("exam");
    const levels = distinct("level");
    const hasPaperless = catalog.some(item => !item.paper);
    const papers = [...distinct("paper"), ...(hasPaperless ? ["__none__"] : [])];
    const [examWrap, examFilter] = makeFilter("planner-filter-exam", "Exam", exams);
    const [levelWrap, levelFilter] = makeFilter("planner-filter-level", "Class", levels);
    const [paperWrap, paperFilter] = makeFilter("planner-filter-paper", "Paper", papers,
      value => value === "__none__" ? "No paper" : value);
    const filterStatus = el("small", `${catalog.length} series`, "planner-summary");
    filterStatus.setAttribute("role", "status");
    const applyHierarchy = () => {
      const matched = catalog.filter(item =>
        (!examFilter.value || item.exam === examFilter.value)
        && (!levelFilter.value || item.level === levelFilter.value)
        && (!paperFilter.value || (paperFilter.value === "__none__" ? !item.paper : item.paper === paperFilter.value)));
      fillSeriesOptions(matched);
      filterStatus.textContent = matched.length === catalog.length
        ? `${catalog.length} series`
        : `${matched.length} of ${catalog.length} series match`;
    };
    for (const node of [examFilter, levelFilter, paperFilter]) {
      node.addEventListener("change", applyHierarchy);
    }
    if (exams.length) filters.append(examWrap);
    if (levels.length) filters.append(levelWrap);
    if (papers.length > 1) filters.append(paperWrap);
    if (filters.children.length) hierarchy.append(filters, filterStatus);
  }
  toolbar.append(seriesLabel, breadcrumb);
  if (hierarchy.children.length) toolbar.append(hierarchy);
  toolbar.append(el(
    "p", `${data.available_count} available · ${data.total_count} lessons`, "planner-summary",
  ));
  const setup = el("section");
  const lessons = el("section");
  const settings = el("section");
  const monitor = el("section");
  setup.append(toolbar);
  const params = new URLSearchParams(location.search);
  const legacy = (!params.has("series") || params.get("series") === data.series) && params.get("run");
  const openRun = !resetSeries && (legacy || saved("planner-run-" + data.series));
  if (openRun && ident.test(openRun)) {
    const link = el("a", "Open Batch", "btn btn-primary");
    link.href = batchHref(openRun);
    const summary = el("div", "Batch " + openRun.slice(0, 8), "planner-batch-controls");
    summary.id = "planner-run-summary";
    summary.append(link);
    monitor.append(summary);
  }
  const openLessons = openLessonsFor === data.series;
  openLessonsFor = "";
  const syllabusSubtopics = ((data.grouped_videos || {}).syllabus_topics || [])
    .reduce((n, unit) => n + (unit.subtopics || []).length, 0);
  setup.append(startHere({
    series: data.series,
    lessonCount: data.total_count,
    syllabusSubtopics,
    openLessons,
    onCreated: key => {
      openLessonsFor = key;
      selectedSeries = key;
      save("planner-series", key);
      void showPlanner(container, key, isCurrent);
    },
    onAdd: refs => change({action: "add_chapters", chapters: JSON.stringify(refs)}),
  }));
  const libraryLink = el("a", "Open resource library", "btn");
  libraryLink.href = "#sources";
  setup.append(libraryLink);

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
    ["edge", "Use series narration voice"],
    ["silent", "Silent preview (cannot be approved)"],
  ]) {
    const option = el("option", label);
    option.value = value;
    voice.append(option);
  }
  const voiceKey = "planner-voice-" + data.series;
  voice.value = saved(voiceKey, "edge") === "silent" ? "silent" : "edge";
  voice.addEventListener("change", () => save(voiceKey, voice.value));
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

  const message = el("p", null, "planner-message");
  message.setAttribute("role", "status");

  const generationForm = document.createElement("form");
  generationForm.className = "planner-generation";
  generationForm.id = "planner-generation";
  const providerLabel = el("label", "How do you want to make the lesson?");
  const provider = document.createElement("select");
  provider.className = "select";
  provider.id = "planner-generation-provider";
  const providers = [["manual", PROVIDER_LABEL.manual], ["template", PROVIDER_LABEL.template]];
  if (data.textbook_available) providers.unshift(["textbook", PROVIDER_LABEL.textbook]);
  for (const [value, label] of providers) {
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
  const providerHelp = el("small", PROVIDER_HELP[provider.value], "planner-provider-help");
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
  const generationStatus = el("p", null, "planner-generation-status");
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
  function lessonRow(row) {
    const tr = document.createElement("tr");
    const selectCell = document.createElement("td");
    const selectEpisode = document.createElement("input");
    selectEpisode.type = "checkbox";
    selectEpisode.dataset.episode = row.episode;
    selectEpisode.setAttribute("aria-label", `Select ${row.topic} (${row.episode})`);
    selectEpisode.disabled = !selectable(row);
    selectEpisode.checked = selection.selected.has(row.episode);
    selectEpisode.addEventListener("change", () => {
      selection.toggle(row.episode, selectEpisode.checked);
      renderSelectedInspector(selectEpisode.checked ? row : null);
      updateGenerateButton();
    });
    selectCell.append(selectEpisode);
    tr.append(selectCell);
    tr.append(el("td", String(row.position)));
    const lesson = document.createElement("td");
    lesson.append(el("strong", row.topic), el("code", row.episode, "planner-episode"));
    lesson.style.cursor = "pointer";
    lesson.addEventListener("click", (event) => {
      if (event.target.closest("button, a, input, summary, details")) return;
      renderInspector(row);
    });
    if (row.next_action) lesson.append(el("small", row.next_action, "planner-next-action"));
    const warnings = distinctMessages([row.image_warning, row.reason, ...(row.quality_warnings || [])])
      .filter(text => text !== row.next_action);
    const details = el("details", null, "lesson-details");
    const alerts = warnings.length === 1 ? " (1 alert)" : warnings.length ? " (" + warnings.length + " alerts)" : "";
    const title = el("summary", "Quick view"
      + (row.images?.length ? " · Images: " + row.images.length : ""));
    details.append(title);
    details.open = expanded.has(row.episode);
    details.addEventListener("toggle", () => {
      if (!details.isConnected) return;
      if (details.open) expanded.add(row.episode);
      else expanded.delete(row.episode);
    });
    for (const warning of warnings) details.append(el("small", warning, "planner-reason"));
    const tools = el("div", null, "lesson-tools");
    if (row.images?.length) tools.append(imagePanel(data.series, row));
    const metaBox = examPrepMeta(row);
    if (metaBox) details.append(metaBox);
    if (row.textbook) details.append(textbookLine(data.series, row));
    const open = el("button", "Details" + alerts, "btn planner-details");
    open.type = "button";
    open.setAttribute("aria-label", "Details for " + row.topic);
    open.setAttribute("aria-haspopup", "dialog");
    open.onclick = () => {
      if (saving) return;
      const drawer = {row, details, voice, home: lesson, opener: open, selectable: selectable(row)};
      confirmVideos(view, data, [row.episode], crops, () => {
        void change({action: "run_selected", episodes: JSON.stringify([row.episode]), voice: drawer.voiceValue});
      }, drawer);
    };
    tr.addEventListener("click", event => {
      if (!event.target.closest("button, a, input, label, select, textarea, details, form") &&
          !selectCell.contains(event.target)) open.click();
    });
    const inlineBar = el("div", null, "planner-inline-actions");
    const rowInspect = el("button", "Inspect", "btn btn-compact planner-inspect");
    rowInspect.type = "button";
    rowInspect.setAttribute("aria-label", "Inspect " + row.episode);
    rowInspect.addEventListener("click", () => renderInspector(row));
    inlineBar.append(open, rowInspect);
    if (data.series) {
      inlineBar.append(openInPrepBtn(data.series, row.episode, "Open in Prep"));
    }
    lesson.append(inlineBar, details);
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
        formRow = document.createElement("div");
        formRow.className = "planner-form-row";
        const cell = el("div");
        cell.append(lessonForm(row, values => change({
          action: "save_lesson", episode: row.episode, lesson: JSON.stringify(values),
        }), () => finish.click()));
        formRow.append(cell);
        finish.after(formRow);
        finish.setAttribute("aria-expanded", "true");
        cell.querySelector("input, textarea")?.focus();
      });
      details.append(finish);
    }
    const check = el("button", "Check lesson", "btn planner-check");
    check.type = "button";
    check.setAttribute("aria-label", "Check lesson " + row.episode);
    check.addEventListener("click", () => change({action: "check_lesson", episode: row.episode}));
    rowActions.append(check);
    const inspectBtn = el("button", "Inspect", "btn btn-compact planner-inspect");
    inspectBtn.type = "button";
    inspectBtn.setAttribute("aria-label", "Inspect " + row.episode);
    inspectBtn.addEventListener("click", () => renderInspector(row));
    rowActions.append(inspectBtn);
    if (data.series) {
      rowActions.append(openInPrepBtn(data.series, row.episode, "Open in Prep"));
    }
    if (row.lesson_exists && row.state !== "uploaded") {
      const editSlides = el("button", "Edit slides", "btn planner-edit-slides");
      editSlides.type = "button";
      editSlides.setAttribute("aria-label", "Edit slides for " + row.episode);
      editSlides.addEventListener("click", () => {
        openSlideEditorDrawer({series: data.series, episode: row.episode});
      });
      rowActions.append(editSlides);
    }
    if ((data.has_textbook ?? data.textbook_available) && row.lesson_exists && row.can_run && !row.can_move_draft && row.state !== "approved" && row.state !== "uploaded") {
      const rebuild = el("button", "Rebuild lesson", "btn planner-rebuild");
      rebuild.type = "button";
      rebuild.setAttribute("aria-label", "Rebuild lesson " + row.episode);
      rebuild.addEventListener("click", async () => {
        if (!window.confirm("Rebuild " + row.episode + " from the textbook with the latest layout and content rules? A backup copy is kept.")) return;
        const token = document.querySelector('meta[name="csrf-token"]')?.content || "";
        try {
          const result = await fetch("/api/generation", {
            method: "POST",
            body: new URLSearchParams({
              token, series: data.series, episodes: JSON.stringify([row.episode]), provider: "textbook", action: "rebuild",
            }),
          });
          await responseData(result);
          message.textContent = "Rebuilding " + row.episode + " from the textbook...";
          message.setAttribute("role", "status");
        } catch (error) {
          message.textContent = error.message;
          message.setAttribute("role", "alert");
        }
      });
      rowActions.append(rebuild);
    }
    if (row.silent_preview && row.can_run) {
      const audio = el("button", "Generate audio", "btn");
      audio.type = "button";
      audio.addEventListener("click", () => {
        if (window.confirm("Send narration to Edge online and rebuild " + row.episode +
          " with speech? The new video must pass QA and human review.")) {
          void change({action: "run_selected", episodes: JSON.stringify([row.episode]), voice: "edge"});
        }
      });
      rowActions.append(audio);
    }
    if (row.can_import_workspace) {
      const choose = document.createElement("input");
      choose.type = "file";
      choose.multiple = true;
      choose.accept = ".json,.png";
      const label = el("label", "Import workspace · Select one lesson JSON and any referenced PNGs (3 MiB total). ");
      label.append(choose);
      const submit = el("button", "Import workspace", "btn");
      submit.type = "button";
      submit.addEventListener("click", async () => {
        try {
          const fields = await workspaceFields(Array.from(choose.files), row.episode);
          await change(fields);
        } catch (error) {
          message.textContent = error.message;
          message.setAttribute("role", "alert");
        }
      });
      rowActions.append(label, submit);
    }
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
    if (row.can_edit_topic) {
      const edit = el("button", "Edit topic", "btn planner-edit-topic");
      edit.type = "button";
      edit.setAttribute("aria-label", "Edit the topic of " + row.episode);
      edit.setAttribute("aria-expanded", "false");
      let editor = null;
      edit.addEventListener("click", () => {
        if (editor) {
          editor.remove();
          editor = null;
          edit.setAttribute("aria-expanded", "false");
          return;
        }
        editor = topicEditor(row, topic => change({action: "edit_topic", episode: row.episode, topic}), () => edit.click());
        tools.append(editor);
        edit.setAttribute("aria-expanded", "true");
        editor.querySelector("input")?.focus();
      });
      rowActions.append(edit);
    }
    if (row.preview) {
      const watch = el("a", "Watch video", "planner-watch");
      watch.href = "#approval/" + mediaKey({series: data.series, id: row.episode});
      rowActions.append(watch);
    }
    tools.append(rowActions);
    details.append(tools);
    const state = el("td", null, "planner-state");
    state.append(statusPill(row.display_status || row.status));
    if (row.run_id || row.continue_run) {
      state.append(document.createElement("br"));
      const batch = el("a", "Open batch", "planner-open-batch");
      batch.href = batchHref(row.run_id || row.continue_run);
      state.append(batch);
    }
    tr.append(lesson, state);
    const actions = document.createElement("td");
    for (const [action, label, disabled] of [
      ["up", "Earlier", !row.can_move_up],
      ["down", "Later", !row.can_move_down],
    ]) {
      const button = el("button", label, "btn");
      button.type = "button";
      button.disabled = disabled;
      button.setAttribute("aria-label", "Move " + row.episode + " " + label.toLowerCase() + " in production");
      button.addEventListener("click", () => change({action, episode: row.episode}));
      actions.append(button);
    }
    tr.append(actions);
    return tr;
  }
  table.append(head, body);
  const tableWrapper = el("div", null, "table-wrapper");
  tableWrapper.append(table);
  const queue = el("section", null, "planner-queue");
  const controls = el("div");
  const selectionBar = el("div", null, "list-actions");
  const selectedCount = el("span");
  selectedCount.setAttribute("aria-live", "polite");
  const selectVisible = el("button", "Select visible", "btn");
  selectVisible.type = "button";
  selectVisible.addEventListener("click", () => {
    for (const input of body.querySelectorAll("input[data-episode]")) {
      if (input.disabled) continue;
      input.checked = true;
      selection.toggle(input.dataset.episode, true);
    }
    updateGenerateButton();
  });
  const clear = el("button", "Clear selection", "btn");
  clear.type = "button";
  clear.addEventListener("click", () => {
    selection.clear();
    for (const input of body.querySelectorAll("input[data-episode]")) input.checked = false;
    updateGenerateButton();
  });
  const selectedList = el("details", null, "list-selected");
  const selectedIds = el("p");
  selectedList.append(el("summary", "Review IDs"), selectedIds);
  selectionBar.append(selectedCount, selectedList, selectVisible, clear);
  for (const open of [true, false]) {
    const button = el("button", open ? "Expand all" : "Collapse all", "btn");
    button.type = "button";
    button.addEventListener("click", () => {
      expanded.clear();
      if (open) for (const row of summary) expanded.add(row.episode);
      for (const detail of body.querySelectorAll(".lesson-details")) detail.open = open;
    });
    selectionBar.append(button);
  }
  const feedback = el("p", null, "planner-summary");
  feedback.setAttribute("role", "status");
  queue.append(queueHeading, controls, selectionBar, feedback, tableWrapper);
  let currentPage = data;
  function drawControls() {
    controls.replaceChildren(listControls({
      key: pageKey(data.series), state, sorts, result: currentPage, onChange: loadPage,
      statuses: summary.map(row => row.display_status),
    }));
  }
  const crops = new Map();
  let workspace;
  function drawPage(result) {
    for (const row of result.rows) {
      crops.set(row.episode, (row.images || []).filter(item => item.can_preview).slice(0, 3).map(item => item.key));
    }
    currentPage = result;
    state.page = result.page ?? 0;
    drawControls();
    body.replaceChildren(...result.rows.map(lessonRow));
    const eligibleVisible = body.querySelectorAll("input[data-episode]:not(:disabled)").length;
    selectVisible.disabled = eligibleVisible === 0;
    workspace?.update(
      selectedEpisodeIds(),
      !result.rows.length,
      result.rows.length,
      result.totalElements ?? result.rows.length,
    );
    feedback.textContent = result.rows.length
      ? "Earlier and Later change production order, even when sorted or filtered."
      : "No lessons match. Reset the filters or add lessons.";
  }
  async function loadPage(next) {
    if (saving) return;
    const current = ++pageRequest;
    function editing() {
      if (!view.querySelector(".planner-lesson-form, .planner-topic-form, .lesson-drawer")) return false;
      drawControls();
      feedback.textContent = "Save or cancel the open editor before changing the list.";
      return true;
    }
    if (editing()) return;
    const active = () => current === pageRequest && viewId === requestId && container.isConnected && isCurrent();
    const focus = document.activeElement?.name;
    feedback.textContent = "Loading lessons...";
    try {
      const result = await responseData(await fetch("/api/planner?" +
        new URLSearchParams({series: data.series, ...next})));
      if (!active()) return;
      if (editing()) return;
      if (result.revision !== data.revision) {
        renderPlanner(container, result, ++requestId, isCurrent, next);
        return;
      }
      state = next;
      drawPage(result);
      const form = controls.querySelector("form");
      (form.elements.namedItem(focus || "search") || form.querySelector("input")).focus({preventScroll: true});
    } catch (error) {
      if (active()) {
        drawControls();
        feedback.textContent = error.message || "Could not load lessons. Try again.";
      }
    }
  }
  drawPage(data);
  const recent = el("p", null, "planner-recent");
  if (data.recent_runs.length) {
    recent.append(document.createTextNode("Recent batches: "));
    data.recent_runs.forEach((run, index) => {
      if (index) recent.append(document.createTextNode(", "));
      const batch = el("a", run.slice(0, 10));
      batch.href = batchHref(run);
      recent.append(batch);
    });
  } else recent.textContent = "No batches started yet.";
  const checkResult = el("section", null, "planner-check-result");
  checkResult.setAttribute("aria-live", "polite");
  checkResult.hidden = true;
  const syllabus = syllabusPanel(data);
  const files = (data.grouped_videos || {}).source_files || data.source_files || {};
  if ((files.textbooks || []).length || (files.exam_files || []).length) {
    const srcDetails = el("details", null, "planner-grouped-sources");
    srcDetails.append(el("summary", "Source files"));
    const fileList = el("ul");
    for (const book of files.textbooks || []) {
      fileList.append(el("li", "Textbook · " + book.label + ((book.files || []).length ? ": " + book.files.join(", ") : " (not on this PC yet)")));
    }
    for (const f of files.exam_files || []) fileList.append(el("li", f.kind + " · " + f.name));
    srcDetails.append(fileList);
    setup.append(srcDetails);
  }
  const tplInfo = data.default_missing_template;
  if (tplInfo && tplInfo.content) {
    const tplBox = el("details", null, "planner-default-template");
    tplBox.id = "planner-default-template";
    tplBox.append(el("summary", "Default template for anything missing"));
    tplBox.append(el("p", "File: " + tplInfo.path, "planner-default-template-note"));
    tplBox.append(el("pre", JSON.stringify(tplInfo.content, null, 2), "planner-default-template-json"));
    setup.append(tplBox);
  }
  lessons.append(queue, add);
  // Voice & Generate now live inside the confirm modal + sticky bottom bar.
  // Keep `start` in the DOM (hidden) so `start.requestSubmit()` continues to open the modal.
  start.hidden = true;
  settings.className = "planner-production-dock";
  settings.append(start, generationForm);
  monitor.append(generationJobs, recent, approvalGuide(data.series, summary), publishPanel(data.series, selectedEpisodeIds));
  const initial = legacy && ident.test(legacy) ? 5 : openLessons || resetSeries ? 1 : 2;
  if (resetSeries) message.textContent = "The previous series is unavailable. Check the series before continuing.";
  workspace = guidedWorkspace(view, data, [setup, lessons, settings, null, monitor], initial,
    () => start.requestSubmit());
  // Option C: Single syllabus-mapped Production order table + live right-side Lesson Inspector
  // (replaces the duplicate "Videos by syllabus" list while preserving every action & detail).
  const inspector = el("section", null, "planner-inspector");
  inspector.id = "planner-inspector";
  function renderInspector(row) {
    inspector.replaceChildren();
    if (!row) {
      inspector.append(el("strong", "Lesson Inspector"), el("p", "Click 'Inspect' on any lesson row to view blockers, sources, and quick actions.", "planner-summary"));
      return;
    }
    const syl = row.syllabus_lesson || null;
    const missingParts = Array.isArray(syl?.missing_part_labels) ? syl.missing_part_labels : [];
    const missingSources = Array.isArray(syl?.missing_sources) ? syl.missing_sources : [];
    const head = el("div", null, "planner-inspector-head");
    if (selection.selected.size >= 2) {
      const backBtn = el("button", `← Back to selected (${selection.selected.size})`, "btn btn-compact");
      backBtn.type = "button";
      backBtn.addEventListener("click", () => renderSelectedInspector());
      inspector.append(backBtn);
    }
    head.append(el("strong", row.episode + " · " + (row.topic || "")));
    inspector.append(head);
    const statusText = row.display_status || row.status || "planned";
    const statusLine = el("p", null, "planner-summary");
    statusLine.append(statusPill(statusText));
    if (row.unit) statusLine.append(document.createTextNode(` · ${row.unit}`));
    inspector.append(statusLine);
    if (missingParts.length) {
      const box = el("div", null, "planner-inspector-blockers");
      box.append(el("strong", `Blockers (${missingParts.length})`));
      const ul = el("ul");
      for (const p of missingParts) ul.append(el("li", String(p)));
      box.append(ul);
      inspector.append(box);
    } else if (syl) {
      inspector.append(el("p", "No missing syllabus parts.", "planner-summary"));
    }
    const act = el("div", null, "planner-inspector-actions");
    if (data.series) {
      act.append(openInPrepBtn(data.series, row.episode, "Open in Lesson Prep"));
    }
    const chk = el("button", "Check lesson", "btn btn-compact");
    chk.type = "button";
    chk.addEventListener("click", () => change({action: "check_lesson", episode: row.episode}));
    act.append(chk);
    if (syl) {
      const box = el("div", null, "planner-syllabus-lesson");
      box.dataset.episode = row.episode;
      appendSyllabusActions(box, row, {
        build: (episode, action) => startGeneration([episode], "textbook", action, episode),
        makeVideo: episode => change({
          action: "run_selected", episodes: JSON.stringify([episode]), voice: voice.value,
        }, episode),
      }, "");
      inspector.append(box);
    }
    if (row.lesson_exists && row.state !== "uploaded") {
      const ed = el("button", "Edit slides", "btn btn-compact");
      ed.type = "button";
      ed.addEventListener("click", () => openSlideEditorDrawer({series: data.series, episode: row.episode}));
      act.append(ed);
    }
    inspector.append(act);
    if (syl && Array.isArray(syl.sources) && syl.sources.length) {
      const srcDet = el("details", null, "planner-syllabus-details");
      srcDet.append(el("summary", "Source details" + (missingSources.length ? ` (${missingSources.length} missing)` : "")));
      const tbl = el("table", null, "planner-syllabus-sources");
      const htr = document.createElement("tr");
      for (const lbl of ["Source", "Status", "File"]) htr.append(el("th", lbl));
      const thd = document.createElement("thead");
      thd.append(htr);
      tbl.append(thd);
      const tb = document.createElement("tbody");
      for (const s of syl.sources) {
        const tr = document.createElement("tr");
        tr.dataset.status = s.status;
        tr.append(el("td", SYLLABUS_SOURCE_LABEL[s.kind] || s.kind), el("td", s.status), el("td", s.file));
        tb.append(tr);
      }
      tbl.append(tb);
      srcDet.append(tbl);
      inspector.append(srcDet);
    } else if (missingSources.length) {
      inspector.append(el("small", "Missing sources: " + missingSources.map(k => SYLLABUS_SOURCE_LABEL[k] || k).join(", "), "planner-summary"));
    }
  }
  function renderSelectedInspector(fallbackRow = null) {
    const picked = (data.rows || []).filter(r => selection.selected.has(r.episode));
    if (picked.length < 2) {
      renderInspector(picked[0] || fallbackRow || data.rows?.[0] || null);
      return;
    }
    inspector.replaceChildren();
    const head = el("div", null, "planner-inspector-head");
    head.append(el("strong", `Selected units (${picked.length})`));
    inspector.append(head);
    const list = el("ul", null, "planner-inspector-selected-list");
    for (const r of picked) {
      const li = document.createElement("li");
      li.className = "planner-inspector-selected-item";
      const info = el("div");
      info.append(el("strong", `${r.episode} · ${r.topic || ""}`));
      const meta = el("p", null, "planner-summary");
      meta.append(statusPill(r.display_status || r.status || "planned"));
      if (r.unit) meta.append(document.createTextNode(` · ${r.unit}`));
      const bCount = Array.isArray(r.syllabus_lesson?.missing_part_labels) ? r.syllabus_lesson.missing_part_labels.length : 0;
      if (bCount) meta.append(document.createTextNode(` · ${bCount} blocker(s)`));
      info.append(meta);
      const btn = el("button", "Inspect", "btn btn-compact");
      btn.type = "button";
      btn.addEventListener("click", () => renderInspector(r));
      li.append(info, btn);
      list.append(li);
    }
    inspector.append(list);
  }
  renderInspector(data.rows?.[0] || null);
  workspace.side.append(inspector);
  if (syllabus) workspace.side.append(syllabus);
  workspace.side.append(createCoveragePanel());
  view.querySelector(".planner-guide").append(message, checkResult, generationStatus);
  container.replaceChildren(view);

  function selectedEpisodeIds() {
    return eligible.filter(id => selection.selected.has(id));
  }

  function updateGenerateButton() {
    const count = selection.selected.size;
    workspace.update(
      selectedEpisodeIds(),
      !currentPage.rows.length,
      currentPage.rows.length,
      currentPage.totalElements ?? currentPage.rows.length,
    );
    selectedCount.textContent = count + " selected across all pages";
    selectedList.hidden = !count;
    selectedIds.textContent = selectedEpisodeIds().join(", ");
    startButton.textContent = count ? "Make videos for selected lessons (" + count + ")" : "Make videos for selected lessons";
    generationButton.textContent = count ? "Create lesson for selected (" + count + ")" : "Create lesson for selected";
    clear.disabled = !count;
    generationButton.disabled = generating || count === 0 || count > MAX_GENERATION_BATCH;
    generationButton.title = count > MAX_GENERATION_BATCH
      ? "Select at most " + MAX_GENERATION_BATCH + " lessons at a time for lesson creation."
      : "";
    startButton.disabled = count === 0 || count > MAX_VIDEO_BATCH;
    startButton.title = count > MAX_VIDEO_BATCH
      ? "Select at most " + MAX_VIDEO_BATCH + " lessons at a time for video generation."
      : "";
  }

  updateGenerateButton();
  let progressFilter = "all";
  let lastJobs = [];
  const topicOf = new Map(summary.map(row => [row.episode, row.topic]));

  function renderGenerationJobs(jobs) {
    lastJobs = jobs;
    const openHistory = new Set(
      [...generationJobs.querySelectorAll("li[data-episode]")]
        .filter(li => li.querySelector("details[open]"))
        .map(li => li.dataset.episode),
    );
    generationJobs.replaceChildren();
    const {rows, counts} = lessonProgress(jobs.filter(job => job.type !== "workflow"));
    const waitingStatuses = ["queued", "running", "retry_wait", "paused", "needs_input"];
    const batches = jobs.filter(job => job.type === "workflow"
      && (job.results || []).some(result => waitingStatuses.includes(result.status))).slice(0, 5);
    for (const job of batches) {
      const line = el("div", null, "planner-generation-job planner-batch-line");
      line.append(el("strong", `Video batch ${job.id.slice(0, 8)} · ${RUN_STATUS[job.status] || job.status} · ${job.progress}% done`));
      if (job.preview_only) line.append(el("small", "Silent preview only; not eligible for approval or upload."));
      const link = el("a", "Open batch", "planner-open-batch");
      link.href = batchHref(job.id);
      line.append(link);
      generationJobs.append(line);
    }
    if (!rows.length && batches.length) return;
    if (!rows.length) {
      generationJobs.append(el("p", "No lesson has been created or made into a video yet.", "planner-empty"));
      return;
    }
    generationJobs.append(el("p", `${counts.all} lesson${counts.all === 1 ? "" : "s"}: ${[["working", "working"], ["needs_you", "need you"],
      ["ready", "ready for your review"], ["failed", "failed"], ["done", "done"]]
      .filter(([key]) => counts[key]).map(([key, label]) => `${counts[key]} ${label}`).join(" · ")}`,
    "planner-progress-counts"));
    generationJobs.append(filterBar(counts, progressFilter, value => {
      progressFilter = value;
      renderGenerationJobs(lastJobs);
    }));
    const groups = retryGroups(rows);
    if (rows.some(row => row.kind === "lesson" && row.result.status === "failed")) {
      const retry = el("button", groups.length ? "Retry failed lessons" : "Retry can't help yet", "btn planner-retry-all");
      retry.type = "button";
      retry.disabled = !groups.length;
      retry.title = groups.length ? "Retries only failed lessons whose cause may now be fixed."
        : "Fix the cause shown on each lesson first.";
      retry.addEventListener("click", async () => {
        retry.disabled = true;
        for (const group of groups) await startGeneration(group.episodes, group.provider, group.action);
      });
      generationJobs.append(retry);
    }
    const list = el("ul", null, "planner-progress-list");
    const shown = rows.filter(row => progressFilter === "all" || row.group === progressFilter);
    for (const row of shown.slice(0, 200)) {
      const item = el("li", null, "planner-progress-row");
      item.dataset.group = row.group;
      item.dataset.episode = row.episode;
      item.append(el("strong", `${topicOf.get(row.episode) || row.episode} (${row.episode})`),
        el("span", `${row.what} · ${row.label}`, "planner-progress-state"));
      const when = istTime(row.updated);
      if (when) item.append(el("small", "Updated " + when, "planner-progress-time"));
      if (row.path) item.append(el("small", row.path, "planner-progress-path"));
      if (row.message) item.append(el("small", row.message, "planner-reason"));
      if (row.retryNote) item.append(el("small", row.retryNote, "planner-retry-note"));
      if (row.result.status === "failed") {
        const retry = el("button", row.retryNote ? "Retry can't help yet" : "Retry", "btn planner-retry");
        retry.type = "button";
        retry.disabled = Boolean(row.retryNote);
        retry.addEventListener("click", () => void startGeneration([row.episode], row.job.provider, row.job.action));
        item.append(retry);
      }
      if (row.history.length) {
        const history = historyBox(row.history);
        if (openHistory.has(row.episode)) history.open = true;
        item.append(history);
      }
      list.append(item);
    }
    if (shown.length > 200) list.append(el("li", `Showing 200 of ${shown.length}. Use the filters to narrow the list.`));
    if (!shown.length) list.append(el("li", "No lessons match this filter.", "planner-empty"));
    generationJobs.append(list);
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

  async function startGeneration(episodes, selectedProvider, selectedAction, syllabusEpisode = null) {
    if (generating || !episodes.length) return;
    if (episodes.length > MAX_GENERATION_BATCH) {
      generationStatus.textContent = `Select at most ${MAX_GENERATION_BATCH} lessons at a time to create lessons or slide plans.`;
      generationStatus.setAttribute("role", "alert");
      if (syllabusEpisode) syllabusActionStatus(syllabusEpisode, generationStatus.textContent, "alert");
      return;
    }
    const csrf = document.querySelector('meta[name="csrf-token"]')?.content;
    if (!csrf || csrf === "__VLP_CSRF_TOKEN__") {
      generationStatus.textContent = "Reload the dashboard to refresh its security token.";
      generationStatus.setAttribute("role", "alert");
      if (syllabusEpisode) syllabusActionStatus(syllabusEpisode, generationStatus.textContent, "alert");
      return;
    }
    generating = true;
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
      if (syllabusEpisode) syllabusActionStatus(syllabusEpisode, generationStatus.textContent);
      try {
        await loadJobs();
      } catch (error) {
        reportJobsError(error);
      }
    } catch (error) {
      generationStatus.textContent = error.message || "The lesson could not be created.";
      generationStatus.setAttribute("role", "alert");
      if (syllabusEpisode) syllabusActionStatus(syllabusEpisode, generationStatus.textContent, "alert");
    } finally {
      generating = false;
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

  async function change(fields, syllabusEpisode = null) {
    if (saving) {
      if (syllabusEpisode) syllabusActionStatus(syllabusEpisode, "Please wait. Another planner change is still being saved.");
      return;
    }
    saving = true;
    ++pageRequest;
    controls.inert = true;
    const drawer = view.querySelector(".lesson-drawer");
    if (drawer) drawer.inert = true;
    message.textContent = "Saving planner changes…";
    message.setAttribute("role", "status");
    if (syllabusEpisode) {
      syllabusActionStatus(syllabusEpisode, fields.action === "run_selected"
        ? "Starting the video…" : "Saving planner changes…");
    }
    try {
      const csrf = document.querySelector('meta[name="csrf-token"]')?.content;
      if (!csrf || csrf === "__VLP_CSRF_TOKEN__") throw new Error("Reload the dashboard to refresh its security token.");
      const payload = new URLSearchParams({
        token: csrf,
        series: data.series,
        rev: data.revision,
        ...fields,
      });
      const endpoint = fields.action === "import_workspace" ? "/api/workspace" : "/api/planner";
      const response = await fetch(endpoint + "?" + new URLSearchParams(state), {
        method: "POST",
        headers: {"Content-Type": "application/x-www-form-urlencoded"},
        body: payload,
      });
      const result = await responseData(response);
      if (viewId !== requestId || !container.isConnected || !isCurrent()) return;
      if (fields.action === "run_selected") {
        if (typeof result.run_id !== "string" || !ident.test(result.run_id)) {
          throw new Error("No valid batch ID returned. Check recent batches before trying again.");
        }
        save(voiceKey, fields.voice);
        rememberRun(result.run_id, data.series);
        startNotice = {run: result.run_id, text: startedMessage(result)};
        if (syllabusEpisode) syllabusActionStatus(syllabusEpisode, startedMessage(result));
        location.hash = batchHref(result.run_id);
        return;
      }
      if (result.plan) {
        const nextViewId = ++requestId;
        renderPlanner(container, result.plan, nextViewId, isCurrent, state);
        const status = container.querySelector(".planner-message");
        status.textContent = result.result?.message || (result.result ? "Checked." : "Queue updated.");
        showResult(container.querySelector(".planner-check-result"), result.result, data.series);
      } else if (result.run_id) {
        await showPlanner(container, data.series, isCurrent);
        const status = container.querySelector(".planner-message");
        if (status) status.textContent = startedMessage(result);
      }
    } catch (error) {
      if (viewId !== requestId || !container.isConnected || !isCurrent()) return;
      message.textContent = error.message || "Planner change failed.";
      if (syllabusEpisode) syllabusActionStatus(syllabusEpisode, message.textContent, "alert");
      const drawerError = drawer?.querySelector(":scope > [role=alert]");
      if (drawerError) drawerError.textContent = message.textContent;
      message.setAttribute("role", "alert");
    } finally {
      saving = false;
      controls.inert = false;
      if (drawer) drawer.inert = false;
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
    if (episodes.length > MAX_VIDEO_BATCH) {
      message.textContent = `Select at most ${MAX_VIDEO_BATCH} lessons at a time to make videos.`;
      message.setAttribute("role", "alert");
      return;
    }
    if (saving) return;
    const selectedVoice = voice.value;
    confirmVideos(view, data, episodes, crops, () => {
      void change({action: "run_selected", episodes: JSON.stringify(episodes), voice: selectedVoice});
    });
    const dialog = view.querySelector(".video-confirm");
    if (dialog) workspace.confirming(dialog);
  });
}

export async function workspaceFields(files, episode) {
  const lessons = files.filter(file => /\.json$/i.test(file.name));
  const images = files.filter(file => /\.png$/.test(file.name));
  if (lessons.length !== 1 || images.length + 1 !== files.length) {
    throw new Error("Select one lesson JSON and its PNGs. An MP4 alone cannot be edited.");
  }
  if (files.reduce((sum, file) => sum + file.size, 0) > 3 * 1024 * 1024) {
    throw new Error("Select a workspace of at most 3 MiB.");
  }
  const figures = {};
  for (const file of images) {
    if (file.name in figures) throw new Error("Duplicate PNG filename.");
    const bytes = new Uint8Array(await file.arrayBuffer());
    let binary = "";
    for (let pos = 0; pos < bytes.length; pos += 8192) {
      binary += String.fromCharCode(...bytes.subarray(pos, pos + 8192));
    }
    figures[file.name] = btoa(binary);
  }
  return {action: "import_workspace", episode, lesson: await lessons[0].text(), figures: JSON.stringify(figures)};
}

export function showResult(box, result, series = "") {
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
    for (const item of distinctMessages(items)) list.append(el("li", item));
    box.append(list);
  }
  for (const note of result.notes || []) box.append(el("p", note));
  if (series && result.episode && result.ok === false) {
    box.append(openInPrepBtn(series, result.episode, "Open in Lesson Prep to fix"));
  }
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
  box.append(el("summary", "What to do next"));
  box.append(el("p", "Approval stays with you. Nothing is signed off, approved or uploaded automatically. "
    + "Only approved videos can be uploaded, and only as private or unlisted."));
  const steps = approvalSteps(rows);
  if (!steps.length) {
    box.append(el("p", "No lesson is waiting for your review or approval right now."));
    return box;
  }
  box.open = true;
  const list = el("ul", null, "planner-next-steps");
  for (const step of steps) {
    const item = el("li");
    item.append(el("strong", `${step.topic || step.episode} (${step.episode}) · ${step.status}`));
    const ordered = el("ol");
    for (const text of step.steps) ordered.append(el("li", text));
    item.append(ordered);
    if (step.preview) {
      const watch = el("a", "Watch video", "planner-watch");
      watch.href = "#approval/" + mediaKey({series, id: step.episode});
      item.append(watch);
    }
    list.append(item);
  }
  box.append(list);
  return box;
}

let batchPoll = null;
let startNotice = null;
const pendingRuns = new Set();

export function rememberRun(run, series) {
  save("batch-run", run);
  if (series) {
    selectedSeries = series;
    save("planner-series", series);
    save("planner-run-" + series, run);
  }
}

export function stopBatch() {
  batchPoll?.stop();
  batchPoll = null;
}

async function batchAction({action, run}, series) {
  const token = csrfToken();
  // Planner mutations require an idle child. The live pause route sets pause_requested.
  const pause = action === "pause";
  const response = await fetch(pause ? "/pause?run=" + encodeURIComponent(run) : "/api/planner", {
    method: "POST",
    headers: {"Content-Type": "application/x-www-form-urlencoded"},
    body: new URLSearchParams(pause ? {token} : {token, series, action, run}),
  });
  if (pause && response.ok) return;
  const result = await responseData(response);
  if (result.run_id !== run) throw new Error("Could not confirm Resume. Refresh this batch.");
  return startedMessage(result);
}

const groups = {
  queued: "Waiting", retry_wait: "Waiting", paused: "Waiting", running: "Working",
  needs_input: "Needs you", ready_for_review: "Ready", failed: "Failed", skipped: "Done",
};

export function batchPanel(run, {act = batchAction, poll = true, historical = false} = {}) {
  stopBatch();
  activeJobsPoll?.stop();
  const section = el("section", null, "planner-batch");
  section.id = "planner-batch";
  const back = el("a", historical ? "Back to Batch History" : "Back to Planner", "planner-batch-back");
  back.href = historical ? "#batch/history" : "#planner";
  const notice = el("p", startNotice?.run === run ? startNotice.text : "", "planner-batch-note");
  startNotice = null;
  const warning = el("p", "", "planner-error");
  warning.setAttribute("role", "alert");
  notice.setAttribute("role", "status");
  const body = el("div", "Loading the batch…");
  section.append(back, notice, warning, body);
  if (!run || !ident.test(run)) {
    body.textContent = run ? "Invalid batch ID. Choose a recent batch in Planner."
      : "No batch selected. Start a batch or open a recent run in Planner.";
    return section;
  }

  let view = null;
  let timer = null;
  let stopped = false;
  let version = 0;
  let loading = false;
  let resumeChecks = 0;
  let watching = true;
  let controls = [];
  const clear = () => {
    if (timer !== null) window.clearTimeout(timer);
    timer = null;
  };
  function wake() {
    if (document.hidden) clear();
    else if (watching && timer === null) void load();
  }
  batchPoll = {run, refresh: load, stop() {
    stopped = true;
    clear();
    document.removeEventListener("visibilitychange", wake);
  }};
  if (poll) document.addEventListener("visibilitychange", wake);

  function lockControls() {
    for (const [button, enabled] of controls) {
      button.disabled = !enabled || pendingRuns.has(run) || !view.series || Boolean(warning.textContent);
    }
  }

  async function change(action) {
    if (stopped || pendingRuns.has(run)) return;
    if (historical && action === "continue" && !window.confirm(
      "Resume this run with current lesson inputs? Eligible lessons may replace existing episode videos."
    )) return;
    pendingRuns.add(run);
    version++;
    loading = false;
    clear();
    lockControls();
    notice.textContent = "Request pending…";
    try {
      const message = await act({action, run}, view.series);
      if (stopped) return;
      notice.textContent = message || "Pause requested. The current step may finish first.";
      if (action === "continue") resumeChecks = 3;
      watching = true;
    } catch (error) {
      notice.textContent = error.message || "Could not update this batch.";
    } finally {
      pendingRuns.delete(run);
      if (!stopped) await load();
      else if (batchPoll?.run === run) void batchPoll.refresh();
    }
  }

  function render() {
    const expanded = new Set([...body.querySelectorAll("details[open]")].map(node =>
      node.closest("li").dataset.episode + "/" + node.className));
    const counts = {"Waiting":0, "Working":0, "Needs you":0, "Ready":0, "Failed":0, "Done":0};
    for (const lesson of view.lessons) counts[groups[lesson.status]]++;
    const heading = el("header");
    const when = [view.created_utc && "Started " + istTime(view.created_utc, historical),
      view.updated_utc && "Updated " + istTime(view.updated_utc, historical)].filter(Boolean).join(" · ");
    heading.append(el("h2", "Batch " + run.slice(0, 8) + " · " + view.status),
      el("p", [view.series || "Series unavailable", view.lessons.length + (view.lessons.length === 1 ? " lesson" : " lessons"),
        view.preview_only ? "Silent preview" : "Voice · " + view.voice, when].filter(Boolean).join(" · "),
        "planner-batch-meta"));
    const actions = el("div", null, "planner-batch-controls");
    const pause = el("button", "Pause", "btn planner-batch-pause");
    const resume = el("button", "Resume", "btn btn-primary planner-batch-resume");
    // A lesson left "running" by a worker that stopped responding is not live work, so it must
    // not lock out Resume or claim that a running step is still finishing.
    const activeWorking = view.lessons.filter(lesson => groups[lesson.status] === "Working" && !lesson.worker_stale).length;
    controls = [[pause, view.can_pause], [resume, view.can_resume && !activeWorking]];
    pause.onclick = () => change("pause");
    resume.onclick = () => change("continue");
    if (!historical || view.can_pause) actions.append(pause);
    if (!historical || view.can_resume) actions.append(resume);
    heading.append(actions);
    if (view.paused && activeWorking) heading.append(el("p", "Pause requested. Running steps can finish."));
    if (counts["Needs you"] || counts.Failed || view.can_resume) {
      heading.append(el("p", "Resume continues paused lessons and retries eligible lessons after fixes. "
        + "For failed lessons, check Details and return to Planner to check eligibility for a new run.",
        "planner-batch-note"));
    }
    const stats = el("div", null, "planner-batch-counts");
    for (const [label, count] of Object.entries(counts)) {
      const stat = el("div", label);
      stat.append(el("strong", String(count)));
      stats.append(stat);
    }
    const totalCount = ["Working", "Waiting", "Needs you", "Failed", "Ready", "Done"]
      .reduce((sum, key) => sum + (counts[key] || 0), 0);
    const finishedCount = (counts.Ready || 0) + (counts.Done || 0);
    const activeRun = (counts.Working || 0) > 0 || (counts.Waiting || 0) > 0;
    const pct = totalCount > 0 ? Math.round((finishedCount / totalCount) * 100) : 0;
    const barWrap = el("div", null, "batch-progress-wrap");
    const barMeta = el("div", null, "batch-progress-meta");
    const stateLabel = activeRun
      ? `Generating… ${finishedCount}/${totalCount} complete`
      : (counts.Failed || 0) > 0
        ? `Finished with ${counts.Failed} failure(s) · ${finishedCount}/${totalCount} complete`
        : `${finishedCount}/${totalCount} complete`;
    barMeta.append(el("span", stateLabel), el("strong", activeRun && finishedCount === 0 ? "Working…" : `${pct}%`));
    const barTrack = el("div", null, "batch-progress-track");
    barTrack.setAttribute("role", "progressbar");
    barTrack.setAttribute("aria-valuemin", "0");
    barTrack.setAttribute("aria-valuemax", "100");
    barTrack.setAttribute("aria-valuenow", String(pct));
    const barFill = el(
      "div",
      null,
      "batch-progress-fill"
        + (activeRun ? " is-active" : "")
        + (activeRun && finishedCount === 0 ? " is-indeterminate" : "")
        + (!activeRun && (counts.Failed || 0) > 0 ? " is-error" : "")
        + (!activeRun && !(counts.Failed || 0) && totalCount > 0 && finishedCount === totalCount ? " is-complete" : ""),
    );
    barFill.style.width = activeRun && finishedCount === 0 ? "40%" : `${pct}%`;
    barTrack.append(barFill);
    barWrap.append(barMeta, barTrack);
    body.replaceChildren(heading, el("h3", "Overall progress"), barWrap, stats,
      el("p", "Ready requires human review. Done means skipped and left unchanged.", "planner-batch-note"));
    for (const [label, title] of [["Working", "Now working"], ["Waiting", "Waiting queue"],
      ["Needs you", "Needs you"], ["Failed", "Failed"], ["Ready", "Ready for review"], ["Done", "Done"]]) {
      if (label === "Ready") {
        body.append(el("h3", "Finished lessons"));
        if (!counts.Ready && !counts.Done) body.append(el("p", "No finished lessons yet."));
      }
      if (!counts[label] && !["Working", "Waiting"].includes(label)) continue;
      const group = el("section", null, "batch-group");
      group.dataset.status = label;
      group.append(el("h4", title));
      const list = el("ul", null, "planner-batch-list");
      for (const lesson of view.lessons.filter(item => groups[item.status] === label)) {
        const item = el("li", null, "planner-batch-row");
        item.dataset.group = lesson.group;
        item.dataset.episode = lesson.episode;
        const where = ["ready_for_review", "skipped"].includes(lesson.status) ? ""
          : (STAGE_LABEL[lesson.stage] || lesson.stage) + " · ";
        const status = lesson.worker_stale ? "worker stopped responding" : LESSON_STATUS[lesson.status] || lesson.status;
        item.append(el("strong", `${lesson.topic} (${lesson.episode})`), el("span", where + status, "planner-batch-state"));
        if (lesson.updated_utc) item.append(el("small", "Updated " + istTime(lesson.updated_utc, historical)));
        if (lesson.message) item.append(el("small", lesson.message, "planner-reason"));
        if (lesson.left_waiting) item.append(el("small", "Nothing changed yet since it stopped, so Resume leaves it waiting.",
          "planner-retry-note"));
        if (historical && lesson.status === "ready_for_review" && !lesson.preview) {
          item.append(el("small", "Video unavailable. The saved job result is still shown."));
        }
        if (lesson.preview && view.series) {
          const watch = el("a", historical ? "Watch current episode video" : "Watch video", "planner-watch");
          watch.href = "#approval/" + mediaKey({series: view.series, id: lesson.episode});
          item.append(watch);
        }
        const details = el("details", null, "batch-details");
        details.append(el("summary", "Details"), el("code", [lesson.stage, lesson.status,
          lesson.attempt != null && "Attempt " + lesson.attempt].filter(Boolean).join(" · ")));
        item.append(details);
        if (lesson.history?.length) {
          item.append(historyBox(lesson.history.map(old => ({
            what: `Batch ${old.run_id.slice(0, 8)}`, updated: old.updated_utc, message: old.message,
            label: ["ready_for_review", "skipped"].includes(old.status) ? LESSON_STATUS[old.status] || old.status
              : `${STAGE_LABEL[old.stage] || old.stage} · ${LESSON_STATUS[old.status] || old.status}`,
          })), historical));
        }
        for (const node of item.querySelectorAll("details")) {
          node.open = expanded.has(lesson.episode + "/" + node.className);
        }
        list.append(item);
      }
      group.append(counts[label] ? list : el("p", label === "Waiting" ? "Queue empty" : "No lesson running"));
      body.append(group);
    }
  }

  async function load() {
    if (stopped || loading || pendingRuns.has(run)) return;
    const request = ++version;
    loading = true;
    clear();
    let delay = 5000;
    try {
      const response = await fetch("/api/batch?run=" + encodeURIComponent(run));
      if (stopped || request !== version) return;
      if (response.status === 404) watching = false;
      const next = await responseData(response);
      if (stopped || request !== version) return;
      if (next.run_id !== run || !Array.isArray(next.lessons) ||
          next.lessons.some(item => !Object.hasOwn(groups, item.status))) throw new Error("Unexpected batch data.");
      warning.textContent = "";
      if (!historical && (!view || view.series !== next.series)) {
        rememberRun(run, next.series);
        if (next.series && ["silent", "edge"].includes(next.voice)) save("planner-voice-" + next.series, next.voice);
      }
      if (JSON.stringify(view) !== JSON.stringify(next)) {
        view = next;
        render();
      }
      // The resume child can start after the first snapshot is read.
      if (view.active || view.status === "completed") resumeChecks = 0;
      watching = view.active || resumeChecks > 0;
      if (resumeChecks) resumeChecks--;
    } catch (error) {
      if (stopped || request !== version) return;
      warning.textContent = (view ? "Connection problem. Showing the last update. " : "") + error.message;
      if (!view) body.textContent = "Batch unavailable. Check the run ID or refresh.";
      delay = 60000;
    } finally {
      if (!stopped && request === version) {
        loading = false;
        lockControls();
        if (poll && watching && !pendingRuns.has(run) && !document.hidden) timer = window.setTimeout(load, delay);
      }
    }
  }

  section.reload = load;
  void load();
  return section;
}

export function topicEditor(row, onSave, onCancel) {
  const form = el("form", null, "planner-topic-form");
  const id = `topic-${row.episode}`;
  const label = el("label", "Topic");
  label.htmlFor = id;
  const input = document.createElement("input");
  input.id = id;
  input.maxLength = 200;
  input.required = true;
  input.value = row.topic || "";
  label.append(input);
  const saveButton = el("button", "Save topic", "btn btn-primary");
  saveButton.type = "submit";
  const cancel = el("button", "Cancel", "btn");
  cancel.type = "button";
  cancel.addEventListener("click", onCancel);
  const note = el("small", "Changes the topic in the plan. A lesson that is already written keeps its own title.",
    "planner-form-help");
  form.append(label, saveButton, cancel, note);
  form.addEventListener("submit", event => {
    event.preventDefault();
    const topic = input.value.split(/\s+/).filter(Boolean).join(" ");
    if (!topic) {
      note.textContent = "Write a topic first.";
      note.setAttribute("role", "alert");
      return;
    }
    void onSave(topic);
  });
  return form;
}
