// Teacher-Review & Guided Lesson Preparation Workspace (Milestone 1 Step G).
// Plain English, non-technical UX. No raw JSON editing. Signoff/Approve stay disabled.

const GUIDED_STEPS = [
  {id: "select_exam", label: "1. Select exam"},
  {id: "select_subject", label: "2. Select subject"},
  {id: "select_objective", label: "3. Select syllabus objective"},
  {id: "prepare_content", label: "4. Prepare content"},
  {id: "review_missing", label: "5. Review missing content"},
  {id: "build_lesson", label: "6. Build lesson"},
  {id: "make_video", label: "7. Make video"},
];

const STATUS_LABELS = {
  SOURCE_EXTRACTED: {label: "From official source", tone: "info"},
  VERIFIED: {label: "Verified", tone: "success"},
  DETERMINISTICALLY_PREPARED: {label: "Prepared from sources", tone: "info"},
  TEACHER_SUPPLIED: {label: "Teacher written", tone: "success"},
  TEACHER_REVIEWED: {label: "Teacher reviewed", tone: "success"},
  NEEDS_REVIEW: {label: "Needs teacher review", tone: "warning"},
  MISSING: {label: "Missing", tone: "danger"},
  CONFLICTING: {label: "Conflicting source", tone: "danger"},
  NOT_APPLICABLE: {label: "Not required", tone: "muted"},
};

function csrfToken() {
  return document.querySelector('meta[name="csrf-token"]')?.content || "";
}

function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

export function lookupFieldStatus(statuses, fieldKey) {
  if (!statuses || !fieldKey) return "";
  if (Object.prototype.hasOwnProperty.call(statuses, fieldKey)) return statuses[fieldKey];
  const bracket = /^mcqs\[(\d+)\](?:\.(.+))?$/.exec(fieldKey);
  if (bracket) {
    const idx = Number(bracket[1]) - 1;
    const rest = bracket[2] ? "." + bracket[2] : "";
    const dotKey = `mcqs.${idx}${rest}`;
    if (Object.prototype.hasOwnProperty.call(statuses, dotKey)) return statuses[dotKey];
  }
  const dot = /^mcqs\.(\d+)(?:\.(.+))?$/.exec(fieldKey);
  if (dot) {
    const n = Number(dot[1]) + 1;
    const rest = dot[2] ? "." + dot[2] : "";
    const bracketKey = `mcqs[${n}]${rest}`;
    if (Object.prototype.hasOwnProperty.call(statuses, bracketKey)) return statuses[bracketKey];
  }
  return "";
}

export function statusBadge(status) {
  const meta = STATUS_LABELS[status] || {label: String(status || "Unknown"), tone: "info"};
  const badge = el("span", meta.label, "pill pill-" + meta.tone);
  badge.dataset.fieldStatus = status || "";
  return badge;
}

export function renderStepBar(activeStep) {
  const nav = el("ol", null, "prep-steps");
  nav.setAttribute("aria-label", "Guided lesson preparation steps");
  const activeIdx = Math.max(0, GUIDED_STEPS.findIndex(s => s.id === activeStep));
  GUIDED_STEPS.forEach((step, idx) => {
    const li = el("li", step.label, "prep-step" + (idx === activeIdx ? " active" : idx < activeIdx ? " done" : ""));
    li.dataset.step = step.id;
    if (idx === activeIdx) li.setAttribute("aria-current", "step");
    nav.append(li);
  });
  return nav;
}

export function renderHumanGateCard() {
  const card = el("section", null, "stat-card prep-human-gate");
  card.append(el("strong", "Signoff & Approval (Terminal Only)"));
  card.append(el("p", "Only you can sign off, approve, or upload a video from the terminal. Nothing is approved automatically."));
  const row = el("div", null, "prep-actions-row");
  const signoffBtn = el("button", "Signoff", "btn");
  signoffBtn.type = "button";
  signoffBtn.disabled = true;
  signoffBtn.id = "prep-signoff-btn";
  const approveBtn = el("button", "Approve (after signoff)", "btn");
  approveBtn.type = "button";
  approveBtn.disabled = true;
  approveBtn.id = "prep-approve-btn";
  row.append(signoffBtn, approveBtn);
  card.append(row);
  return card;
}

export function renderBulkSummary(summary) {
  const wrap = el("div", null, "prep-bulk-result");
  const strip = el("div", null, "stats-strip prep-bulk-summary");
  const metrics = [
    ["Total objectives", summary.total_objectives ?? 0, "info"],
    ["Prepared", summary.prepared ?? 0, "info"],
    ["Render ready", summary.render_ready ?? 0, "success"],
    ["Needs review", summary.needs_review ?? 0, "warning"],
    ["Missing sources", summary.missing_sources ?? 0, "warning"],
    ["Missing explanations", summary.missing_explanations ?? 0, "danger"],
    ["Conflicting keys", summary.conflicting_keys ?? 0, "danger"],
    ["Failed", summary.failed ?? 0, "danger"],
  ];
  for (const [label, value, tone] of metrics) {
    const card = el("div", null, "stat-card");
    card.append(el("div", label, "stat-label"), el("span", String(value), "pill pill-" + tone));
    strip.append(card);
  }
  wrap.append(strip);
  const note = el("p", "Blocked objectives are never rendered automatically. Review and fill missing fields first.", "prep-note");
  wrap.append(note);
  if (Array.isArray(summary.items) && summary.items.length) {
    const list = el("ul", null, "prep-bulk-items");
    for (const item of summary.items) {
      const li = el("li", null, "prep-bulk-item");
      const tone = item.render_eligible ? "success" : item.error ? "danger" : "warning";
      const stateText = item.render_eligible ? "Ready for video" : (item.error ? "Failed: " + item.error : "Needs teacher review");
      li.append(el("strong", (item.objective_id || item.episode_id) + " "), el("span", stateText, "pill pill-" + tone));
      list.append(li);
    }
    wrap.append(list);
  }
  return wrap;
}

const AI_PROVIDER_KEY = "vlp-ai-provider";
const AI_PROVIDER_LABELS = {groq: "Groq", gemini: "Gemini", openrouter: "OpenRouter", ollama: "Ollama"};

function savedAiProvider() {
  try {
    const v = localStorage.getItem(AI_PROVIDER_KEY);
    return v === "groq" || v === "gemini" || v === "openrouter" || v === "ollama" ? v : "";
  } catch { return ""; }
}

function saveAiProvider(provider) {
  try { localStorage.setItem(AI_PROVIDER_KEY, provider); } catch { /* Session only. */ }
}

export function renderOllamaControls(data, handlers = {}) {
  const box = el("div", null, "prep-ollama-controls");
  box.id = "prep-ollama-controls";
  const row = el("div", null, "prep-actions-row");
  const badge = el("span", "AI providers", "pill pill-muted");
  badge.id = "prep-ollama-status";
  const providerSelect = el("select", null, "select");
  providerSelect.id = "prep-ai-provider";
  providerSelect.setAttribute("aria-label", "AI explanation provider");
  providerSelect.add(new Option("Groq Free Tier (Cloud)", "groq"));
  providerSelect.add(new Option("Google Gemini Free Tier (Cloud)", "gemini"));
  providerSelect.add(new Option("OpenRouter Free Tier (Cloud)", "openrouter"));
  providerSelect.add(new Option("Local Ollama (Offline)", "ollama"));
  const modelSelect = el("select", null, "select");
  modelSelect.id = "prep-ollama-model";
  modelSelect.setAttribute("aria-label", "Ollama model");
  modelSelect.disabled = true;
  const fillBtn = el("button", "Auto-fill missing explanations", "btn");
  fillBtn.type = "button";
  fillBtn.id = "prep-ollama-fill";
  fillBtn.disabled = true;
  const draftEvidenceBtn = el("button", "Draft passage evidence", "btn");
  draftEvidenceBtn.type = "button";
  draftEvidenceBtn.id = "prep-evidence-draft";
  draftEvidenceBtn.disabled = true;
  const webResearchBtn = el("button", "Search web (fallback)", "btn");
  webResearchBtn.type = "button";
  webResearchBtn.id = "prep-web-research-btn";
  webResearchBtn.title = "Checks local sources first; searches Wikipedia/DuckDuckGo/Brave only if local sources miss this topic. All web results stay marked Needs review.";
  webResearchBtn.onclick = () => handlers.onWebResearch?.();
  const hasPassageMcq = Array.isArray(data.template?.mcqs)
    && data.template.mcqs.some(m => m && String(m.supporting_passage || "").trim());
  const note = el("p", "Fills only empty or MISSING explanations. Your own written text is never changed. Drafts are marked 'Needs teacher review' for you to check in the Advanced Content Editor.", "prep-note");
  row.append(badge, providerSelect, modelSelect, fillBtn, draftEvidenceBtn, webResearchBtn);
  box.append(row, note);
  const drafted = data.ollama_drafted;
  if (drafted && Array.isArray(drafted.fields) && drafted.fields.length) {
    const draftedNote = el("p", `Drafted earlier (${drafted.model || "model"}): ${drafted.fields.length} field(s). Please review them.`, "prep-note");
    draftedNote.id = "prep-ollama-drafted";
    box.append(draftedNote);
  }

  let ollamaStatus = {available: false, models: [], recommended_model: "", error: ""};
  let cloudProviders = {};

  function syncUi() {
    const pid = providerSelect.value || "ollama";
    const label = AI_PROVIDER_LABELS[pid] || "AI";
    fillBtn.textContent = `Auto-fill missing explanations with ${label}`;
    draftEvidenceBtn.textContent = `Draft passage evidence with ${label}`;
    // Only show passage evidence drafting when the lesson actually has a passage/poem/dialogue MCQ.
    draftEvidenceBtn.hidden = !hasPassageMcq;
    if (pid === "ollama") {
      modelSelect.hidden = false;
      const models = Array.isArray(ollamaStatus.models) ? ollamaStatus.models : [];
      if (ollamaStatus.available && models.length) {
        badge.textContent = "Local Ollama: connected";
        badge.className = "pill pill-success";
        modelSelect.disabled = false;
        fillBtn.disabled = false;
        draftEvidenceBtn.disabled = !hasPassageMcq;
        note.textContent = "Uses Ollama on this computer only. Fills only empty or MISSING explanations. Drafts are marked 'Needs teacher review'.";
      } else if (ollamaStatus.available) {
        badge.textContent = "Local Ollama: connected, no model installed";
        badge.className = "pill pill-warning";
        modelSelect.disabled = true;
        fillBtn.disabled = true;
        draftEvidenceBtn.disabled = true;
        note.textContent = ollamaStatus.error || note.textContent;
      } else {
        badge.textContent = "Local Ollama: not running";
        badge.className = "pill pill-muted";
        modelSelect.disabled = true;
        fillBtn.disabled = true;
        draftEvidenceBtn.disabled = true;
        note.textContent = (ollamaStatus.error || "Local Ollama is not running.") + " Switch to Groq, Gemini, or OpenRouter above, or write explanations in the Advanced Content Editor.";
      }
    } else {
      modelSelect.hidden = true;
      const meta = cloudProviders[pid] || {};
      if (meta.configured) {
        badge.textContent = `${label} Free: connected`;
        badge.className = "pill pill-success";
        fillBtn.disabled = false;
        draftEvidenceBtn.disabled = !hasPassageMcq;
        note.textContent = `Uses ${label} Free Tier (cloud, with your consent). Fills only empty or MISSING explanations. Drafts are marked 'Needs teacher review'.`;
      } else {
        badge.textContent = `${label}: key missing`;
        badge.className = "pill pill-warning";
        fillBtn.disabled = true;
        draftEvidenceBtn.disabled = true;
        note.textContent = meta.signup_hint || `Configure ${pid.toUpperCase()}_API_KEY in .env to enable ${label}.`;
      }
    }
  }

  providerSelect.addEventListener("change", () => {
    saveAiProvider(providerSelect.value);
    syncUi();
  });
  fillBtn.onclick = () => handlers.onOllamaFill?.({provider: providerSelect.value, model: modelSelect.value});
  draftEvidenceBtn.onclick = () => handlers.onEvidenceDraft?.({provider: providerSelect.value, model: modelSelect.value});

  const check = el("button", "Check AI providers", "btn");
  check.type = "button";
  row.prepend(check);
  check.onclick = () => {
    check.disabled = true;
    badge.textContent = "Checking AI providers…";
    return fetch("/api/ai/status")
      .then(res => res.ok ? res.json() : fetch("/api/ollama/status")
        .then(r => r.json()).then(ollama => ({ollama, cloud: {providers: {}}})))
      .then(status => {
        ollamaStatus = status.ollama || status || {};
        cloudProviders = (status.cloud && status.cloud.providers) || {};
        const models = Array.isArray(ollamaStatus.models) ? ollamaStatus.models : [];
        modelSelect.replaceChildren();
        for (const m of models) modelSelect.add(new Option(m === ollamaStatus.recommended_model ? `${m} (recommended)` : m, m));
        if (ollamaStatus.recommended_model) modelSelect.value = ollamaStatus.recommended_model;
        const saved = savedAiProvider();
        if (saved) {
          providerSelect.value = saved;
        } else if (cloudProviders.groq?.configured) {
          providerSelect.value = "groq";
        } else if (cloudProviders.gemini?.configured) {
          providerSelect.value = "gemini";
        } else if (cloudProviders.openrouter?.configured) {
          providerSelect.value = "openrouter";
        } else {
          providerSelect.value = "ollama";
        }
        syncUi();
      }).catch(() => {
        badge.textContent = "AI status unavailable";
        badge.className = "pill pill-muted";
      }).finally(() => { check.disabled = false; });
  };
  return box;
}

export function renderObjectiveDetail(data, handlers = {}) {
  const root = el("div", null, "prep-detail");
  root.id = "prep-objective-detail";
  root.append(renderStepBar(data.guided_step || "prepare_content"));

  // Header & main action bar
  const header = el("section", null, "stat-card prep-header-card");
  const rawObjId = String(data.objective_id || "").trim();
  const rawTitle = String(data.topic_title || data.episode_id || "").trim();
  const headingText = rawObjId && !rawTitle.startsWith(rawObjId) ? `${rawObjId} · ${rawTitle}` : (rawTitle || rawObjId);
  const heading = el("h3", headingText);
  const metaLine = el("p", [data.exam, data.paper, data.subject, data.series_title].filter(Boolean).join(" › "), "prep-note");
  const statusRow = el("div", null, "prep-actions-row");
  statusRow.append(
    el("span", data.render_eligible ? "Ready to make video" : "Blocked until missing fields are reviewed", "pill pill-" + (data.render_eligible ? "success" : "warning")),
    el("span", "Recorded state: " + (data.video_status?.state || "planned"), "pill pill-info"),
    el("span", data.video_status?.video_exists ? "Video exists" : "No video yet", "pill pill-" + (data.video_status?.video_exists ? "success" : "muted")),
  );

  const styleSelect = el("select", null, "select");
  styleSelect.id = "prep-teaching-style";
  styleSelect.setAttribute("aria-label", "Teaching style");
  const recId = data.teaching_style_recommendation?.recommended_style || "contextual_hybrid";
  styleSelect.add(new Option(`Auto (${recId})`, "auto"));
  for (const st of (Array.isArray(data.teaching_styles) ? data.teaching_styles : [])) {
    styleSelect.add(new Option(st.label || st.style_id, st.style_id));
  }

  const actions = el("div", null, "prep-actions-row");
  const prepareBtn = el("button", "Prepare content", "btn");
  prepareBtn.type = "button";
  prepareBtn.id = "prep-run-prepare";
  prepareBtn.onclick = () => handlers.onPrepare?.(false);

  const buildBtn = el("button", "Build & preview lesson", "btn");
  buildBtn.type = "button";
  buildBtn.id = "prep-run-build";
  buildBtn.onclick = () => handlers.onBuild?.(styleSelect.value);

  const videoBtn = el("button", "Make video", "btn btn-primary");
  videoBtn.type = "button";
  videoBtn.id = "prep-run-video";
  videoBtn.disabled = !data.render_eligible;
  videoBtn.title = data.render_eligible ? "Start video production for this objective" : "Complete all missing fields before making the video";
  videoBtn.onclick = () => handlers.onMakeVideo?.();

  actions.append(styleSelect, prepareBtn, buildBtn, videoBtn);
  header.append(heading, metaLine, statusRow, actions);
  header.append(renderOllamaControls(data, handlers));
  root.append(header);

  // Sources availability & verification
  const srcCard = el("section", null, "stat-card");
  srcCard.append(el("h4", "Sources & verification"));
  if (Array.isArray(data.sources) && data.sources.length) {
    const srcList = el("ul", null, "prep-list");
    for (const s of data.sources) {
      const li = el("li");
      const avail = s.status === "AVAILABLE" || s.available;
      const tone = !avail ? "danger" : (s.verified ? "success" : "warning");
      const label = s.status_label || (avail ? (s.verified ? "Available & verified" : "Available") : "Missing");
      li.append(el("strong", (s.label || s.kind || "Source") + ": "), el("span", label, "pill pill-" + tone));
      if (Array.isArray(s.files) && s.files.length) {
        li.append(" — " + s.files.join(", "));
      }
      if (Array.isArray(s.candidate_pages) && s.candidate_pages.length) {
        li.append(" (candidate pages: " + s.candidate_pages.join(", ") + ")");
      }
      if (!avail && s.optional) {
        li.append(el("span", " optional — does not block video", "prep-note"));
      }
      srcList.append(li);
    }
    srcCard.append(srcList);
  } else {
    srcCard.append(el("p", "No source inventory recorded yet. Click Prepare content to scan sources."));
  }

  // Missing content checklist
  const missingCard = el("section", null, "stat-card");
  missingCard.id = "prep-missing-report";
  missingCard.append(el("h4", "Missing content checklist"));
  if (Array.isArray(data.missing_report) && data.missing_report.length) {
    const ul = el("ul", null, "prep-list");
    for (const item of data.missing_report) {
      const li = el("li");
      const text = typeof item === "string" ? item : (item.reason || item.label || item.field || "Missing item");
      const why = typeof item === "object" && item && item.why_required ? " — " + item.why_required : "";
      const status = typeof item === "object" && item ? item.status || "MISSING" : "MISSING";
      li.append(statusBadge(status), " " + text + why);
      if (typeof item === "object" && item && item.blocks_render === false) {
        li.append(el("span", " (does not block video)", "prep-note"));
      }
      const fieldKey = typeof item === "object" && item ? String(item.field || "") : "";
      if (fieldKey === "mcqs") {
        const jumpBtn = el("button", "Open editor to add MCQ", "btn btn-compact");
        jumpBtn.type = "button";
        jumpBtn.style.marginLeft = "8px";
        jumpBtn.addEventListener("click", () => {
          const details = document.getElementById("prep-advanced-editor");
          if (details && details.tagName === "DETAILS") details.open = true;
          const addBtn = document.getElementById("prep-add-mcq-btn");
          const target = addBtn || details || document.getElementById("prep-edit-form");
          if (target) target.scrollIntoView({behavior: "smooth", block: "start"});
          if (addBtn) addBtn.focus?.();
        });
        li.append(jumpBtn);
      }
      ul.append(li);
    }
    missingCard.append(ul);
  } else {
    missingCard.append(el("p", "All required fields are complete and verified. Ready to build the lesson and make the video."));
  }

  // Mapped questions & verified answers
  const tpl = data.template || {};
  const statuses = data.field_statuses || {};
  const qCard = el("section", null, "stat-card");
  qCard.id = "prep-mapped-questions";
  qCard.append(el("h4", "Mapped questions & verified answers"));
  if (Array.isArray(data.mapped_questions) && data.mapped_questions.length) {
    const ol = el("ol", null, "prep-list");
    const tplMcqs = Array.isArray(tpl.mcqs) ? tpl.mcqs : [];
    data.mapped_questions.forEach((q, idx) => {
      const li = el("li");
      const answerStatus = q.answer_status || "NEEDS_REVIEW";
      const qLabel = (q.question_number != null ? "Q" + q.question_number + ": " : "") + (q.question || q.q || "Question");
      li.append(el("strong", qLabel), " ", statusBadge(answerStatus));
      if (Array.isArray(q.options) && q.options.length) {
        const opts = el("ol", null, "prep-list");
        q.options.forEach(o => opts.append(el("li", String(o))));
        li.append(opts);
      }
      if (q.answer != null && q.answer !== "") {
        const prefix = answerStatus === "VERIFIED" ? "Verified answer: Option " : "Recorded answer: Option ";
        li.append(el("div", prefix + q.answer + (q.paper_ref ? " · " + q.paper_ref : ""), "prep-note"));
      }
      const mcq = tplMcqs[idx] || {};
      const draft = mcq.evidence_draft;
      const quote = mcq.evidence_quote || q.evidence_quote || "";
      if (quote || draft) {
        const evBox = el("div", null, "prep-evidence-box");
        const evStatus = lookupFieldStatus(statuses, `mcqs.${idx}.evidence_quote`) || "NEEDS_REVIEW";
        evBox.append(el("strong", "Passage evidence "), statusBadge(evStatus));
        if (quote) {
          evBox.append(el("div", `“${quote}”`));
        } else if (draft && Array.isArray(draft.evidence_quotes) && draft.evidence_quotes.length) {
          evBox.append(el("div", draft.evidence_quotes.map(s => `“${s}”`).join(" / ")));
        }
        if (draft) {
          const metaParts = [
            Array.isArray(draft.line_ids) && draft.line_ids.length ? `Lines: ${draft.line_ids.join(", ")}` : "",
            draft.visual_type ? `Visual: ${draft.visual_type}` : "",
            draft.provider ? `Drafted by ${draft.provider}${draft.model ? " (" + draft.model + ")" : ""}` : "",
            draft.cached ? "cached" : "",
          ].filter(Boolean);
          if (metaParts.length) evBox.append(el("div", metaParts.join(" · "), "prep-note"));
          if (draft.teaching_explanation) evBox.append(el("div", String(draft.teaching_explanation), "prep-note"));
        }
        li.append(evBox);
      }
      ol.append(li);
    });
    qCard.append(ol);
  } else {
    qCard.append(el("p", "No past-exam or practice questions mapped yet."));
  }

  // Concept-aware Advanced Content Editor
  const advancedEditor = el("details", null, "stat-card prep-advanced-editor");
  advancedEditor.id = "prep-advanced-editor";
  const form = el("form", null, "prep-edit-form");
  form.id = "prep-edit-form";
  form.append(el("p", "Edit any teaching field, supporting material, or MCQ in plain text. Your edits are saved directly and preserved across re-preparation.", "prep-note"));

  const supportSpec = data.supporting_material_spec || {
    required: false,
    key: "supporting_passage",
    label: "Supporting material (optional)",
    hint: "Attach any passage, problem statement, or reference text students must see first.",
  };
  const diagnostics = Array.isArray(data.field_diagnostics) ? data.field_diagnostics : [];
  const diagByField = new Map();
  for (const d of diagnostics) {
    if (!d || !d.field) continue;
    const list = diagByField.get(d.field) || [];
    list.push(d);
    diagByField.set(d.field, list);
  }
  const blockingMissingCount = (Array.isArray(data.missing_report) ? data.missing_report : []).filter(
    item => typeof item === "object" && item && item.blocks_render === true
  ).length;
  const diagBlockingCount = diagnostics.filter(d => d && d.severity === "blocking").length;
  const diagWarningCount = diagnostics.filter(d => d && d.severity === "warning").length;

  const lines = v => Array.isArray(v) ? v.join("\n") : (v || "");
  const supportKey = supportSpec.key || "supporting_passage";
  const existingSupportVal = tpl[supportKey] || tpl.dialogue || tpl.source_passage || tpl.passage || tpl.poem || tpl.advertisement || tpl.supporting_passage || "";

  const editableFields = [];
  if (supportSpec.required || existingSupportVal) {
    editableFields.push({
      key: supportKey,
      label: supportSpec.label + (supportSpec.required ? " (required)" : ""),
      value: existingSupportVal,
      hint: supportSpec.hint || "",
      rows: 5,
      required: Boolean(supportSpec.required),
    });
  }
  editableFields.push(
    {key: "concept.points", label: "Concept points (one per line)", value: lines(tpl.concept?.points), list: true},
    {key: "concept.explanation", label: "Concept explanation", value: tpl.concept?.explanation || ""},
    {key: "examples.items", label: "Worked examples (one per line)", value: lines(tpl.examples?.items), list: true},
    {key: "examples.explanation", label: "Examples explanation", value: tpl.examples?.explanation || ""},
    {key: "common_mistake.points", label: "Common mistake points (one per line)", value: lines(tpl.common_mistake?.points), list: true},
    {key: "common_mistake.explanation", label: "Common mistake explanation", value: tpl.common_mistake?.explanation || ""},
    {
      key: "common_mistake.revision_tip",
      label: "Positive revision tip (optional — shown on recap slide)",
      value: tpl.common_mistake?.revision_tip || "",
      hint: "State what students SHOULD do instead of repeating the mistake.",
    },
  );
  const existingMcqs = Array.isArray(tpl.mcqs) ? tpl.mcqs : [];
  existingMcqs.forEach((mcq, idx) => {
    const n = idx + 1;
    const reading = mcq.supporting_passage || mcq.source_passage || mcq.passage || mcq.poem ||
      mcq.dialogue || mcq.advertisement || tpl.passage || tpl.source_passage || tpl.poem || tpl.dialogue || tpl.advertisement;
    editableFields.push({
      key: `mcqs[${n}].q`,
      label: `Question ${n} — Question text`,
      value: mcq?.q || "",
      rows: 2,
    });
    if (reading) {
      editableFields.push({
        key: `mcqs[${n}].evidence_sentences`,
        label: `Question ${n} — Exact supporting lines, one per row (optional)`,
        value: lines(mcq.evidence_sentences),
        list: true,
        reading: lines(reading),
      });
    }
    const opts = Array.isArray(mcq?.options) ? mcq.options : [];
    editableFields.push({
      key: `mcqs[${n}].options`,
      label: `Question ${n} — Options (one per line, keep printed order)`,
      value: lines(opts),
      list: true,
      rows: 4,
    });
    const ansVal = mcq?.answer;
    const ansIsList = Array.isArray(ansVal) && ansVal.length > 0;
    const ansStr = ansIsList
      ? ansVal.map(v => String(v).trim()).filter(Boolean).join(",")
      : (ansVal != null && String(ansVal).toUpperCase() !== "MISSING") ? String(ansVal) : "";
    const baseOpts = Array.from({length: Math.max(opts.length, 4)}, (_, i) => String(i + 1));
    if (ansIsList && !baseOpts.includes(ansStr)) baseOpts.push(ansStr);
    editableFields.push({
      key: `mcqs[${n}].answer`,
      label: `Question ${n} — Correct option number`,
      value: ansStr,
      selectOptions: baseOpts,
      isInt: true,
    });
    const qref = mcq?.question_ref;
    const qrefHint = (qref && typeof qref === "object" && qref.key)
      ? `Linked official answer key: ${qref.key} Q${qref.q}`
      : "Use 'ai_practice_draft' for AI-drafted practice questions or a past-paper ref (e.g. 2026-A Q12).";
    editableFields.push({
      key: `mcqs[${n}].paper_ref`,
      label: `Question ${n} — Source / paper reference`,
      value: mcq?.paper_ref || "",
      hint: qrefHint,
      rows: 1,
    });
    editableFields.push(
      {key: `mcqs[${n}].method`, label: `Question ${n} — Solving method`, value: mcq?.method || ""},
      {key: `mcqs[${n}].why_right`, label: `Question ${n} — Why the answer is right`, value: mcq?.why_right || ""},
    );
    if (mcq && String(mcq.supporting_passage || "").trim()) {
      editableFields.push({
        key: `mcqs[${n}].evidence_quote`,
        label: `Question ${n} — Supporting passage quote`,
        value: mcq?.evidence_quote || "",
      });
    }
    const ans = mcq?.answer;
    const ansSet = new Set(Array.isArray(ans) ? ans : [ans]);
    opts.forEach((_, oi) => {
      const optNo = oi + 1;
      if (ansSet.has(optNo)) return;
      if (lookupFieldStatus(statuses, `mcqs.${idx}.why_wrong.${optNo}`) === "NOT_APPLICABLE") return;
      editableFields.push({
        key: `mcqs[${n}].why_wrong.${optNo}`,
        label: `Question ${n} — Why option ${optNo} is wrong`,
        value: mcq?.why_wrong?.[String(optNo)] || "",
      });
    });
    const rawAv = mcq?.answer_verification;
    const isHumanVerified = Boolean(
      rawAv && typeof rawAv === "object"
      && String(rawAv.status || "").toLowerCase() === "human_verified"
      && String(rawAv.verified_by || rawAv.reviewer || "").trim()
    );
    const hasOfficialQref = Boolean(qref && typeof qref === "object" && qref.key);
    editableFields.push({
      key: `__verify_mcq_${idx}`,
      verifyMcqIndex: idx,
      verifyMcqNum: n,
      verifyAnswer: ansStr,
      isVerified: isHumanVerified || hasOfficialQref,
      verifyLabel: hasOfficialQref
        ? `Official key linked: ${qref.key} Q${qref.q}`
        : isHumanVerified
          ? `Human verified by ${rawAv.verified_by || rawAv.reviewer}`
          : `Confirm answer (human) — Question ${n}`,
    });
    editableFields.push({
      key: `__remove_mcq_${idx}`,
      removeMcqIndex: idx,
      label: `Remove Question ${n}`,
    });
  });

  const review = data.source_review;
  if (review) {
    const panel = el("details", null, "prep-diag-strip");
    const issues = review.findings || [];
    panel.open = issues.length > 0;
    panel.append(el("summary", review.decision === "stale" ? "Lesson or evidence changed. Run review again." :
      `Last built lesson · ${review.mode} · ${review.decision} · ${issues.length} exceptions`));
    panel.append(el("p", "Rebuild and review after editing the template or changing sources.", "prep-note"));
    for (const issue of issues) {
      const line = el("div", null, "stat-card");
      line.append(el("strong", [issue.slide, issue.field, issue.source].filter(Boolean).join(" · ")),
        el("p", issue.message));
      if (issue.before) line.append(el("p", "Current — " + issue.before));
      if (issue.after) line.append(el("p", "Source suggestion — " + issue.after));
      panel.append(line);
    }
    form.append(panel);
  }

  // Diagnostic summary strip inside the editor when issues exist
  if (diagnostics.length) {
    const diagStrip = el("div", null, "prep-diag-strip");
    diagStrip.id = "prep-editor-diagnostics";
    const summaryLine = [
      diagBlockingCount ? `${diagBlockingCount} blocking` : "",
      diagWarningCount ? `${diagWarningCount} quality warning(s)` : "",
    ].filter(Boolean).join(" · ");
    diagStrip.append(el("strong", `Pre-render checks: ${summaryLine}`));
    const dList = el("ul", null, "prep-list");
    for (const d of diagnostics) {
      const li = el("li");
      li.append(el("span", d.severity === "blocking" ? "Blocking" : "Warning", "pill pill-" + (d.severity === "blocking" ? "danger" : "warning")), " " + d.message);
      dList.append(li);
    }
    diagStrip.append(dList);
    form.append(diagStrip);
  }

  const showAll = el("button", "Show all fields", "btn");
  showAll.type = "button";
  const resolvedFields = [];
  let exceptionsOnly = Boolean(review?.findings?.length);
  function filterFields() {
    for (const item of resolvedFields) item.hidden = exceptionsOnly;
    showAll.textContent = exceptionsOnly ? "Show all fields" : "Show exceptions only";
    showAll.setAttribute("aria-pressed", String(exceptionsOnly));
  }
  showAll.onclick = () => {
    exceptionsOnly = !exceptionsOnly;
    filterFields();
  };
  form.append(showAll);
  let needsAttentionCount = 0;
  const inputs = new Map();
  const initialValues = new Map();
  const reviewableDraftFields = [];
  const listKeys = new Set(editableFields.filter(f => f.list).map(f => f.key));
  const intKeys = new Set(editableFields.filter(f => f.isInt).map(f => f.key));
  for (const field of editableFields) {
    if (field.verifyMcqIndex != null) {
      const vRow = el("div", null, "prep-actions-row");
      if (field.isVerified) {
        vRow.append(el("span", field.verifyLabel, "pill pill-success"));
      } else {
        const vBtn = el("button", field.verifyLabel, "btn btn-compact");
        vBtn.type = "button";
        vBtn.dataset.verifyMcqIndex = String(field.verifyMcqIndex);
        vBtn.addEventListener("click", () => {
          const curAns = field.verifyAnswer || String(inputs.get(`mcqs[${field.verifyMcqNum}].answer`)?.value || "").trim();
          if (!curAns) {
            window.alert(`Select the correct option number for Question ${field.verifyMcqNum} first.`);
            return;
          }
          const reviewer = window.prompt(
            `Confirm you checked Question ${field.verifyMcqNum} and Option ${curAns} is correct.\nEnter your name to record human verification:`,
            reviewerInput.value.trim() === "teacher" ? "" : reviewerInput.value.trim(),
          );
          const cleanName = String(reviewer || "").trim();
          if (!cleanName) return;
          handlers.onSaveEdits?.({
            edits: {
              [`mcqs[${field.verifyMcqNum}].answer_verification`]: {
                status: "human_verified",
                verified_by: cleanName,
                detail: `Human-verified by ${cleanName} in Lesson Prep`,
              },
            },
            reviewer: cleanName,
            save_to_bank: false,
            statusEl: saveStatus,
          });
        });
        vRow.append(el("span", "Answer unverified — blocks video", "pill pill-warning"), vBtn);
      }
      form.append(vRow);
      continue;
    }
    if (field.removeMcqIndex != null) {
      const rmIdx = field.removeMcqIndex;
      const rmRow = el("div", null, "prep-actions-row");
      const rmBtn = el("button", field.label, "btn btn-compact");
      rmBtn.type = "button";
      rmBtn.dataset.removeMcqIndex = String(rmIdx);
      rmBtn.addEventListener("click", () => {
        if (!window.confirm(`Remove Question ${rmIdx + 1} from this lesson?`)) return;
        const remaining = existingMcqs.filter((_, i) => i !== rmIdx);
        handlers.onSaveEdits?.({
          edits: {mcqs: remaining},
          reviewer: reviewerInput.value.trim() || "teacher",
          save_to_bank: false,
        });
      });
      rmRow.append(rmBtn);
      form.append(rmRow);
      continue;
    }
    const resolvedStatus = lookupFieldStatus(statuses, field.key) || (
      field.reading || (field.value && field.value !== "MISSING") ? "DETERMINISTICALLY_PREPARED" : (field.required ? "MISSING" : "NEEDS_REVIEW")
    );
    if (resolvedStatus === "MISSING" || resolvedStatus === "NEEDS_REVIEW" || resolvedStatus === "CONFLICTING") {
      needsAttentionCount += 1;
    }
    const normInitCheck = field.value === "MISSING" ? "" : String(field.value || "").trim();
    if (resolvedStatus === "NEEDS_REVIEW" && normInitCheck) {
      reviewableDraftFields.push({key: field.key, value: normInitCheck});
    }
    const group = el("div", null, "prep-field-card");
    const head = el("div", null, "prep-field-head");
    const lbl = el("label", field.label);
    const inputId = "prep-field-" + field.key.replace(/[^a-zA-Z0-9_-]/g, "_");
    lbl.htmlFor = inputId;
    head.append(lbl, statusBadge(resolvedStatus));
    const normInit = field.value === "MISSING" ? "" : String(field.value || "").trim();
    let control;
    if (Array.isArray(field.selectOptions)) {
      const sel = el("select", null, "select");
      sel.id = inputId;
      sel.name = field.key;
      sel.add(new Option("Select answer…", ""));
      for (const opt of field.selectOptions) sel.add(new Option(`Option ${opt}`, opt));
      sel.value = normInit;
      control = sel;
    } else {
      const ta = el("textarea", null, "prep-textarea");
      ta.id = inputId;
      ta.name = field.key;
      ta.rows = field.rows || 3;
      ta.value = field.value === "MISSING" ? "" : String(field.value || "");
      ta.placeholder = field.hint || "Write teacher explanation here…";
      control = ta;
    }
    inputs.set(field.key, control);
    initialValues.set(field.key, normInit);
    group.append(head);
    if (field.reading) {
      group.append(el("p", field.reading, "prep-note"));
      control.placeholder = "Copy exact lines from the reading above or leave empty for automatic matching.";
    }
    const fieldDiags = diagByField.get(field.key) || [];
    for (const fd of fieldDiags) {
      const msg = el("p", (fd.severity === "blocking" ? "⚠ Blocking: " : "ℹ Quality: ") + fd.message, "prep-note");
      msg.dataset.diagnosticCode = fd.code || "";
      group.append(msg);
    }
    if (!fieldDiags.length && normInit && !["MISSING", "NEEDS_REVIEW", "CONFLICTING"].includes(resolvedStatus)) {
      resolvedFields.push(group);
    }
    group.append(control);
    form.append(group);
  }

  // Inline MCQ builder: lets teachers add new MCQs directly (saved as NEEDS_REVIEW without official key)
  const newMcqContainer = el("div", null, "prep-new-mcqs");
  newMcqContainer.id = "prep-new-mcqs";
  const newMcqDrafts = [];
  let nextMcqNum = existingMcqs.length + 1;

  const mcqBar = el("div", null, "prep-actions-row");
  const addMcqBtn = el("button", "+ Add MCQ", "btn");
  addMcqBtn.type = "button";
  addMcqBtn.id = "prep-add-mcq-btn";
  addMcqBtn.addEventListener("click", () => {
    const n = nextMcqNum;
    nextMcqNum += 1;
    const card = el("div", null, "prep-field-card prep-new-mcq-card");
    card.dataset.mcqNumber = String(n);
    const hdr = el("div", null, "prep-field-head");
    hdr.append(el("strong", `New Question ${n} (marked 'Needs teacher review' until checked against official key)`));
    const removeBtn = el("button", "Remove", "btn btn-compact");
    removeBtn.type = "button";
    hdr.append(removeBtn);

    const makeField = (labelText, rows, placeholder) => {
      const wrap = el("div");
      const l = el("label", labelText);
      const t = el("textarea", null, "prep-textarea");
      t.rows = rows;
      t.placeholder = placeholder;
      wrap.append(l, t);
      return {wrap, ta: t};
    };
    const qF = makeField(`Question ${n} — Stem`, 2, "Enter the question text…");
    const spF = makeField(
      `Question ${n} — Supporting ${supportSpec.label} (optional if set above)`,
      3,
      "Paste the dialogue/passage/poem excerpt for this question if different from above…",
    );
    const optsF = makeField(`Question ${n} — Options (one per line, keep printed order)`, 4, "Option 1\nOption 2\nOption 3\nOption 4");
    const ansWrap = el("div");
    const ansLbl = el("label", `Question ${n} — Correct option number (1-4)`);
    const ansSel = el("select", null, "select");
    ansSel.add(new Option("Select answer…", ""));
    for (let oi = 1; oi <= 4; oi += 1) ansSel.add(new Option(`Option ${oi}`, String(oi)));
    ansWrap.append(ansLbl, ansSel);
    const methodF = makeField(`Question ${n} — Solving method`, 2, "Step-by-step solving method…");
    const whyRightF = makeField(`Question ${n} — Why the answer is right`, 2, "Explain why the correct option is right using source evidence…");
    const whyWrongF = makeField(`Question ${n} — Why other options are wrong (optional, format: '2: reason' one per line)`, 3, "2: Reason option 2 is wrong\n3: Reason option 3 is wrong\n4: Reason option 4 is wrong");

    card.append(hdr, qF.wrap, spF.wrap, optsF.wrap, ansWrap, methodF.wrap, whyRightF.wrap, whyWrongF.wrap);
    newMcqContainer.append(card);
    const entry = {n, card, q: qF.ta, sp: spF.ta, opts: optsF.ta, ans: ansSel, method: methodF.ta, whyRight: whyRightF.ta, whyWrong: whyWrongF.ta};
    newMcqDrafts.push(entry);
    removeBtn.addEventListener("click", () => {
      const idx = newMcqDrafts.indexOf(entry);
      if (idx >= 0) newMcqDrafts.splice(idx, 1);
      card.remove();
    });
    qF.ta.focus?.();
  });
  mcqBar.append(addMcqBtn);
  const draftMcqBtn = el("button", "Draft practice MCQ with AI", "btn");
  draftMcqBtn.type = "button";
  draftMcqBtn.id = "prep-draft-mcq-btn";
  draftMcqBtn.addEventListener("click", () => {
    const provEl = document.getElementById("prep-ai-provider");
    const modelEl = document.getElementById("prep-ollama-model");
    handlers.onDraftMcq?.({
      provider: provEl?.value || "gemini",
      model: modelEl?.value || "",
    });
  });
  mcqBar.append(draftMcqBtn);
  mcqBar.append(el("span", existingMcqs.length ? `${existingMcqs.length} existing question(s)` : "No MCQs yet — add one manually or click 'Draft practice MCQ with AI'.", "prep-note"));
  form.append(mcqBar, newMcqContainer);

  // Candidate source snippets (Phase 3): surface extracted textbook/syllabus context
  const snippets = Array.isArray(data.candidate_snippets) ? data.candidate_snippets : [];
  if (snippets.length) {
    const snipDetails = el("details", null, "prep-candidate-snippets");
    snipDetails.id = "prep-candidate-snippets";
    snipDetails.append(el("summary", `Candidate source snippets (${snippets.length} found — click to inspect or draft)`, "prep-note"));
    for (const sn of snippets) {
      const sCard = el("div", null, "prep-field-card");
      const isWeb = sn.source_kind === "web_research";
      const meta = isWeb
        ? [sn.ref_id, sn.provider || "web", sn.source_document, sn.accessed ? `accessed ${sn.accessed}` : ""].filter(Boolean).join(" · ")
        : [sn.source_kind, sn.source_document, sn.pdf_page != null ? `p.${sn.pdf_page}` : ""].filter(Boolean).join(" · ");
      const sHead = el("div", null, "prep-field-head");
      const titleWrap = el("span");
      titleWrap.append(el("strong", meta || "Source snippet"));
      if (isWeb) {
        titleWrap.append(" ", statusBadge("NEEDS_REVIEW"));
      }
      sHead.append(titleWrap);
      if (inputs.has(supportKey)) {
        const useBtn = el("button", `Use as ${supportSpec.label} draft`, "btn btn-compact");
        useBtn.type = "button";
        useBtn.addEventListener("click", () => {
          const targetTa = inputs.get(supportKey);
          if (targetTa) {
            targetTa.value = sn.text || "";
            targetTa.focus?.();
          }
        });
        sHead.append(useBtn);
      }
      sCard.append(sHead, el("p", sn.text || "", "prep-note"));
      if (isWeb && sn.url) {
        const link = el("a", sn.url, "prep-note");
        link.href = sn.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        sCard.append(link);
      }
      snipDetails.append(sCard);
    }
    form.append(snipDetails);
  }

  filterFields();
  const totalIssues = (review?.findings?.length || 0) + needsAttentionCount + diagBlockingCount + (diagBlockingCount === 0 ? blockingMissingCount : 0);
  const summaryText = totalIssues > 0
    ? `Advanced Content Editor (${totalIssues} item(s) need attention${diagWarningCount ? `, ${diagWarningCount} warning(s)` : ""})`
    : diagWarningCount > 0
      ? `Advanced Content Editor (${diagWarningCount} quality warning(s))`
      : "Advanced Content Editor (optional — all fields populated)";
  if (review?.findings?.length || diagBlockingCount > 0 || blockingMissingCount > 0) {
    advancedEditor.open = true;
  }
  advancedEditor.append(el("summary", summaryText, "prep-advanced-summary"), form);

  const saveOpts = el("div", null, "prep-actions-row");
  const bankLabel = el("label", null, "prep-checkbox");
  const bankCheck = el("input");
  bankCheck.type = "checkbox";
  bankCheck.id = "prep-save-to-bank";
  bankLabel.append(bankCheck, " Save reusable teaching content");

  const reviewerInput = el("input", null, "select");
  reviewerInput.type = "text";
  reviewerInput.id = "prep-reviewer";
  reviewerInput.value = "teacher";
  reviewerInput.setAttribute("aria-label", "Reviewer name");

  const saveBtn = el("button", "Save field edits", "btn btn-primary");
  saveBtn.type = "submit";
  saveBtn.id = "prep-save-edits";

  const saveStatus = el("span", "", "prep-note");
  saveStatus.id = "prep-save-status";
  saveStatus.setAttribute("role", "status");

  saveOpts.append(bankLabel, reviewerInput, saveBtn);
  if (reviewableDraftFields.length) {
    const acceptBtn = el("button", `Mark ${reviewableDraftFields.length} draft(s) reviewed`, "btn");
    acceptBtn.type = "button";
    acceptBtn.id = "prep-accept-drafts";
    acceptBtn.title = "Confirm you have read the non-empty 'Needs teacher review' fields above and mark them reviewed (never marks official answer-key VERIFIED).";
    acceptBtn.addEventListener("click", () => {
      const reviewer = reviewerInput.value.trim() || "teacher";
      if (!window.confirm(
        `Mark ${reviewableDraftFields.length} drafted field(s) as reviewed by '${reviewer}'?\n` +
        `Only non-empty 'Needs teacher review' fields are updated. Empty/MISSING fields are unchanged.`
      )) return;
      const edits = {};
      for (const item of reviewableDraftFields) {
        const ctrl = inputs.get(item.key);
        const cur = String(ctrl?.value || item.value).trim();
        if (!cur) continue;
        if (listKeys.has(item.key)) {
          edits[item.key] = cur.split(/\r?\n/).map(s => s.trim()).filter(Boolean);
        } else if (intKeys.has(item.key) && /^\d+$/.test(cur)) {
          edits[item.key] = Number(cur);
        } else {
          edits[item.key] = cur;
        }
      }
      handlers.onSaveEdits?.({
        edits,
        reviewer,
        save_to_bank: bankCheck.checked,
        statusEl: saveStatus,
      });
    });
    saveOpts.append(acceptBtn);
  }
  saveOpts.append(saveStatus);
  form.append(saveOpts);
  form.addEventListener("submit", event => {
    event.preventDefault();
    const edits = {};
    for (const [k, ctrl] of inputs.entries()) {
      const trimmed = String(ctrl.value || "").trim();
      const initVal = initialValues.get(k) || "";
      // Only send modified fields so untouched AI drafts keep their 'Needs teacher review' badge.
      if (trimmed === initVal) continue;
      if (!trimmed) {
        if (initVal) edits[k] = listKeys.has(k) ? [] : "";
        continue;
      }
      if (listKeys.has(k)) {
        edits[k] = trimmed.split(/\r?\n/).map(s => s.trim()).filter(Boolean);
      } else if (intKeys.has(k) && /^\d+(?:\s*,\s*\d+)+$/.test(trimmed)) {
        edits[k] = trimmed.split(",").map(s => Number(s.trim()));
      } else if (intKeys.has(k) && /^\d+$/.test(trimmed)) {
        edits[k] = Number(trimmed);
      } else {
        edits[k] = trimmed;
      }
    }
    for (const d of newMcqDrafts) {
      const prefix = `mcqs[${d.n}]`;
      if (d.q.value.trim()) edits[`${prefix}.q`] = d.q.value.trim();
      if (d.sp.value.trim()) edits[`${prefix}.supporting_passage`] = d.sp.value.trim();
      const optList = d.opts.value.split(/\r?\n/).map(s => s.trim()).filter(Boolean);
      if (optList.length) edits[`${prefix}.options`] = optList;
      if (d.ans.value) edits[`${prefix}.answer`] = Number(d.ans.value);
      if (d.method.value.trim()) edits[`${prefix}.method`] = d.method.value.trim();
      if (d.whyRight.value.trim()) edits[`${prefix}.why_right`] = d.whyRight.value.trim();
      for (const row of d.whyWrong.value.split(/\r?\n/)) {
        const m = /^\s*(\d+)\s*[:\-–]\s*(.+)$/.exec(row);
        if (m && m[2].trim()) edits[`${prefix}.why_wrong.${m[1]}`] = m[2].trim();
      }
    }
    handlers.onSaveEdits?.({
      edits,
      reviewer: reviewerInput.value.trim() || "teacher",
      save_to_bank: bankCheck.checked,
      statusEl: saveStatus,
    });
  });

  const upgradeCard = el("section", null, "stat-card prep-upgrade-controls");
  upgradeCard.id = "prep-upgrade-controls";
  upgradeCard.append(el("h4", "Upgrade & regeneration controls"));
  const revCount = Array.isArray(data.revisions) ? data.revisions.length : 0;
  upgradeCard.append(el("p", `Preserved revisions: ${revCount}. Originals are backed up before re-rendering.`, "prep-note"));
  const modeRow = el("div", null, "prep-actions-row");
  const modeSelect = el("select", null, "select");
  modeSelect.id = "prep-upgrade-mode";
  modeSelect.setAttribute("aria-label", "Upgrade mode");
  const modes = Array.isArray(data.upgrade_modes) && data.upgrade_modes.length
    ? data.upgrade_modes
    : [
      {id: "rebuild_rerender", label: "Rebuild & Re-render"},
      {id: "render_only", label: "Render only"},
      {id: "selective_scene", label: "Selective scene/audio regeneration"},
      {id: "qa_only", label: "QA-only revalidation"},
    ];
  for (const m of modes) modeSelect.add(new Option(m.label || m.id, m.id));
  const themeInput = el("input", null, "select");
  themeInput.id = "prep-upgrade-theme";
  themeInput.placeholder = "Theme override (optional)";
  const themeList = el("datalist");
  themeList.id = "prep-upgrade-theme-list";
  for (const tName of ["light_whiteboard", "chai_hybrid", "chai_slate", "clear_sky", "forest_study", "lilac_notes", "whiteboard", "cards"]) {
    const opt = el("option");
    opt.value = tName;
    themeList.append(opt);
  }
  themeInput.setAttribute("list", themeList.id);
  const voiceInput = el("input", null, "select");
  voiceInput.id = "prep-upgrade-voice";
  voiceInput.placeholder = "Voice override (optional)";
  const previewUpgradeBtn = el("button", "Preview upgrade impact", "btn");
  previewUpgradeBtn.type = "button";
  previewUpgradeBtn.id = "prep-upgrade-preview";
  const upgradeResult = el("div", null, "prep-note");
  upgradeResult.id = "prep-upgrade-result";
  upgradeResult.setAttribute("role", "status");
  previewUpgradeBtn.onclick = () => handlers.onPreviewUpgrade?.({
    mode: modeSelect.value,
    teaching_style: styleSelect.value,
    theme: themeInput.value.trim(),
    voice: voiceInput.value.trim(),
  }, upgradeResult);
  modeRow.append(modeSelect, themeInput, themeList, voiceInput, previewUpgradeBtn);
  upgradeCard.append(modeRow, upgradeResult);

  const grid = el("div", null, "prep-grid");
  grid.append(srcCard, missingCard, qCard);
  root.append(grid, upgradeCard, advancedEditor, renderHumanGateCard());
  return root;
}

export function bulkPrepPanel(seriesList = [], initialSeries = "") {
  const section = el("section", null, "stat-card prep-bulk-panel");
  section.id = "prep-bulk-panel";
  section.append(el("h3", "Bulk Prepare Series"));
  section.append(el("p", "Prepare all syllabus objectives in a series with safe resume and per-objective isolation. Blocked objectives are never auto-rendered.", "prep-note"));

  const controls = el("div", null, "prep-actions-row");
  const select = el("select", null, "select");
  select.id = "prep-bulk-series";
  select.setAttribute("aria-label", "Series for bulk preparation");
  for (const item of seriesList) {
    const opt = new Option((item.title || item.series) + " (" + (item.objective_count ?? 0) + " objectives)", item.series);
    select.add(opt);
  }
  if (initialSeries) select.value = initialSeries;

  const resumeLabel = el("label", null, "prep-checkbox");
  const resumeCheck = el("input");
  resumeCheck.type = "checkbox";
  resumeCheck.checked = true;
  resumeCheck.id = "prep-bulk-resume";
  resumeLabel.append(resumeCheck, " Resume unfinished only");

  const runBtn = el("button", "Prepare entire series", "btn btn-primary");
  runBtn.type = "button";
  runBtn.id = "prep-bulk-run";

  const statusMsg = el("p", "", "prep-note");
  statusMsg.setAttribute("role", "status");
  const output = el("div", null, "prep-bulk-output");

  async function loadSaved(seriesKey) {
    if (!seriesKey) return;
    try {
      const res = await fetch("/api/v2/prep/bulk?series=" + encodeURIComponent(seriesKey));
      if (!res.ok) return;
      const data = await res.json();
      if (data.status && data.status !== "not_started") output.replaceChildren(renderBulkSummary(data));
      else output.replaceChildren();
    } catch { /* ignore */ }
  }

  runBtn.onclick = async () => {
    const seriesKey = select.value;
    if (!seriesKey) { statusMsg.textContent = "Choose a series first."; return; }
    runBtn.disabled = true;
    statusMsg.textContent = "Preparing syllabus objectives…";
    try {
      const res = await fetch("/api/v2/prep/bulk", {
        method: "POST",
        headers: {"Content-Type": "application/json", "X-VLP-Token": csrfToken()},
        body: JSON.stringify({series: seriesKey, resume: resumeCheck.checked, force: !resumeCheck.checked}),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Bulk preparation failed.");
      statusMsg.textContent = `Prepared ${data.prepared}/${data.total_objectives} objectives (${data.render_ready} render ready, ${data.failed} failed).`;
      output.replaceChildren(renderBulkSummary(data));
    } catch (err) {
      statusMsg.textContent = err.message || "Bulk preparation failed.";
    } finally {
      runBtn.disabled = false;
    }
  };

  const draftProvSelect = el("select", null, "select");
  draftProvSelect.id = "prep-bulk-ai-provider";
  draftProvSelect.setAttribute("aria-label", "AI provider for bulk explanation drafting");
  draftProvSelect.add(new Option("Google Gemini Free Tier (Cloud)", "gemini"));
  draftProvSelect.add(new Option("Groq Free Tier (Cloud)", "groq"));
  draftProvSelect.add(new Option("OpenRouter Free Tier (Cloud)", "openrouter"));
  draftProvSelect.add(new Option("Local Ollama (Offline)", "ollama"));
  const savedBulkProv = savedAiProvider();
  if (savedBulkProv) draftProvSelect.value = savedBulkProv;

  const draftAllBtn = el("button", "Draft missing explanations (all)", "btn");
  draftAllBtn.type = "button";
  draftAllBtn.id = "prep-bulk-draft-run";
  draftAllBtn.title = "Opt-in: fills ONLY empty/MISSING explanations across the series. Never overwrites teacher text or fabricates answers.";
  draftAllBtn.onclick = async () => {
    const seriesKey = select.value;
    if (!seriesKey) { statusMsg.textContent = "Choose a series first."; return; }
    const prov = draftProvSelect.value || "ollama";
    const label = AI_PROVIDER_LABELS[prov] || prov;
    if (prov !== "ollama") {
      const ok = window.confirm(
        `Draft ONLY empty/MISSING explanations for every objective in '${seriesKey}' using ${label} Free Tier?\n` +
        `Stops cleanly if the daily quota cap is hit. Never overwrites teacher text or fabricates answers. ` +
        `All drafts stay marked 'Needs teacher review'.`
      );
      if (!ok) return;
    }
    runBtn.disabled = true;
    draftAllBtn.disabled = true;
    statusMsg.textContent = `Drafting missing explanations across '${seriesKey}' with ${label}…`;
    try {
      const res = await fetch("/api/v2/prep/bulk-draft", {
        method: "POST",
        headers: {"Content-Type": "application/json", "X-VLP-Token": csrfToken()},
        body: JSON.stringify({series: seriesKey, provider: prov, consent: prov !== "ollama"}),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Bulk AI drafting failed.");
      statusMsg.textContent = data.message || `Drafted ${data.total_filled_fields} field(s) across ${data.drafted_objectives} objective(s).`;
      const list = el("ul", null, "prep-bulk-items");
      for (const item of (Array.isArray(data.items) ? data.items : [])) {
        const li = el("li", null, "prep-bulk-item");
        const tone = item.status === "drafted" ? "success"
          : item.status === "up_to_date" ? "info"
            : item.status === "deferred_quota" ? "warning"
              : item.status === "skipped_protected" ? "muted" : "danger";
        const detail = item.status === "drafted"
          ? `Drafted ${item.filled_count} field(s) (Needs review)`
          : item.status === "up_to_date" ? "Already complete"
            : item.status === "skipped_protected" ? "Skipped (approved/published)"
              : item.status === "deferred_quota" ? "Deferred (quota cap)"
                : ("Failed: " + (item.error || "error"));
        li.append(el("strong", (item.objective_id || item.episode_id) + " "), el("span", detail, "pill pill-" + tone));
        list.append(li);
      }
      output.replaceChildren(list);
    } catch (err) {
      statusMsg.textContent = err.message || "Bulk AI drafting failed.";
    } finally {
      runBtn.disabled = false;
      draftAllBtn.disabled = false;
    }
  };

  select.addEventListener("change", () => loadSaved(select.value));
  controls.append(select, resumeLabel, runBtn, draftProvSelect, draftAllBtn);
  section.append(controls, statusMsg, output);
  if (select.value) void loadSaved(select.value);
  return section;
}

export async function showPrep(container, isCurrent, initialKey = "") {
  const workspace = el("div", null, "prep-workspace");
  const statusMsg = el("p", "Loading syllabus catalog…", "prep-note");
  statusMsg.setAttribute("role", "status");
  workspace.append(statusMsg);
  container.replaceChildren(workspace);

  // A deep link already identifies its objective. Fetch in parallel with the selectors.
  const initialRequest = initialKey.match(/^([a-zA-Z0-9_-]+)\/([a-zA-Z0-9_-]+)$/);
  let prefetched = initialRequest
    ? fetch(`/api/v2/prep/objective?series=${initialRequest[1]}&episode=${initialRequest[2]}`).catch(() => null)
    : null;
  let catalog;
  try {
    const res = await fetch("/api/v2/prep/catalog");
    if (!res.ok) throw new Error("Could not load preparation catalog.");
    catalog = await res.json();
  } catch (err) {
    if (!isCurrent()) return;
    statusMsg.setAttribute("role", "alert");
    statusMsg.textContent = err.message || "Preparation catalog unavailable.";
    return;
  }
  if (!isCurrent()) return;

  statusMsg.textContent = "";
  const selectorCard = el("section", null, "stat-card prep-selectors");
  selectorCard.append(el("h3", "Guided Lesson Preparation"));
  selectorCard.append(el("p", "Choose an exam, subject, and syllabus objective to prepare, review missing fields, build the lesson, and make the video.", "prep-note"));

  const row = el("div", null, "prep-actions-row");
  const examSelect = el("select", null, "select");
  examSelect.id = "prep-exam-select";
  examSelect.setAttribute("aria-label", "Select exam");
  const subjectSelect = el("select", null, "select");
  subjectSelect.id = "prep-subject-select";
  subjectSelect.setAttribute("aria-label", "Select subject");
  const objSelect = el("select", null, "select");
  objSelect.id = "prep-objective-select";
  objSelect.setAttribute("aria-label", "Select syllabus objective");
  row.append(examSelect, subjectSelect, objSelect);
  selectorCard.append(row);

  const detailHost = el("div", null, "prep-detail-host");
  const previewHost = el("div", null, "prep-preview-host");
  const feedback = el("p", "", "prep-note");
  feedback.setAttribute("role", "status");

  const exams = Array.isArray(catalog.exams) ? catalog.exams : [];
  const seriesList = Array.isArray(catalog.series) ? catalog.series : [];
  if (!exams.length) {
    detailHost.append(el("p", "No series configured yet. Add sources in Sources or Planner first.", "stat-card"));
    workspace.replaceChildren(selectorCard, detailHost, renderHumanGateCard());
    return;
  }

  for (const ex of exams) examSelect.add(new Option(ex.label, ex.id));

  let objectiveRequest;
  async function loadObjective(seriesKey, episodeId) {
    objectiveRequest?.abort();
    objectiveRequest = new AbortController();
    const {signal} = objectiveRequest;
    if (!seriesKey || !episodeId) return;
    previewHost.replaceChildren();
    feedback.textContent = "Loading objective…";
    try {
      const pending = initialKey === seriesKey + "/" + episodeId ? prefetched : null;
      prefetched = null;
      const res = (await pending) || await fetch(`/api/v2/prep/objective?series=${encodeURIComponent(seriesKey)}&episode=${encodeURIComponent(episodeId)}`, {signal});
      const data = await res.json();
      if (signal.aborted || !isCurrent()) return;
      if (!res.ok) throw new Error(data.error || "Could not load objective.");
      feedback.textContent = "";
      renderDetail(data);
    } catch (err) {
      if (signal.aborted || !isCurrent()) return;
      feedback.textContent = err.message || "Objective unavailable.";
    }
  }

  function renderDetail(data) {
    detailHost.replaceChildren(renderObjectiveDetail(data, {
      async onPrepare(force) {
        feedback.textContent = "Preparing content from sources…";
        const res = await fetch("/api/v2/prep/prepare", {
          method: "POST",
          headers: {"Content-Type": "application/json", "X-VLP-Token": csrfToken()},
          body: JSON.stringify({series: data.series, episode: data.episode_id, force}),
        });
        const updated = await res.json();
        feedback.textContent = res.ok ? "Content prepared." : (updated.error || "Prepare failed.");
        if (res.ok) renderDetail(updated);
      },
      async onOllamaFill(choice) {
        const provider = typeof choice === "string" ? "ollama" : (choice?.provider || "ollama");
        const model = typeof choice === "string" ? choice : (choice?.model || "");
        const label = AI_PROVIDER_LABELS[provider] || "AI";
        if (provider !== "ollama") {
          const ok = window.confirm(
            `Send this topic's prompt to ${label} Free Tier to draft missing explanations?\nDrafted text will stay marked 'Needs teacher review'.`
          );
          if (!ok) return;
        }
        feedback.textContent = `Asking ${label} to draft missing explanations…`;
        try {
          const endpoint = provider === "ollama" ? "/api/v2/prep/ollama-fill" : "/api/v2/prep/cloud-fill";
          const payload = provider === "ollama"
            ? {series: data.series, episode: data.episode_id, model: model || undefined}
            : {series: data.series, episode: data.episode_id, provider, consent: true};
          const res = await fetch(endpoint, {
            method: "POST",
            headers: {"Content-Type": "application/json", "X-VLP-Token": csrfToken()},
            body: JSON.stringify(payload),
          });
          const updated = await res.json();
          const filledCount = Array.isArray(updated.filled_fields) ? updated.filled_fields.length : 0;
          const remainingBlocking = Array.isArray(updated.blocking_fields) ? updated.blocking_fields : [];
          if (res.ok) {
            feedback.textContent = filledCount > 0
              ? (updated.message || `${label} drafted ${filledCount} missing explanation(s). Please review them in the Advanced Content Editor.`)
              : (remainingBlocking.length
                ? `All prose explanations are already filled. Still needed in Advanced Content Editor: ${remainingBlocking.join(", ")}.`
                : `All prose explanations are already filled. No further drafting needed.`);
          } else {
            feedback.textContent = updated.error || `${label} drafting failed. Nothing was changed.`;
          }
          if (res.ok) renderDetail(updated);
        } catch (err) {
          feedback.textContent = `${label} drafting failed. Nothing was changed.`;
        }
      },
      async onWebResearch() {
        const ok = window.confirm(
          "Search local sources first and fall back to the web (Wikipedia / DuckDuckGo / Brave) if local sources don't cover this topic?\n" +
          "All web facts will be saved with their URL and access date and marked 'Needs teacher review'."
        );
        if (!ok) return;
        feedback.textContent = "Checking local sources and running web fallback if needed…";
        try {
          const res = await fetch("/api/v2/prep/web-research", {
            method: "POST",
            headers: {"Content-Type": "application/json", "X-VLP-Token": csrfToken()},
            body: JSON.stringify({series: data.series, episode: data.episode_id, consent: true}),
          });
          const updated = await res.json();
          if (res.ok) {
            feedback.textContent = updated.message || "Research complete.";
            renderDetail(updated);
          } else {
            feedback.textContent = updated.error || "Web research failed.";
          }
        } catch (err) {
          feedback.textContent = "Web research failed.";
        }
      },
      async onDraftMcq(choice) {
        const provider = choice?.provider || "gemini";
        const model = choice?.model || "";
        const label = AI_PROVIDER_LABELS[provider] || "AI";
        if (provider !== "ollama") {
          const ok = window.confirm(
            `Ask ${label} Free Tier to draft ONE original practice MCQ for this topic?\n` +
            `It will be labeled as an AI practice draft and marked 'Needs teacher review' (never marked as an official past-paper question).`
          );
          if (!ok) return;
        }
        feedback.textContent = `Asking ${label} to draft a practice MCQ…`;
        try {
          const res = await fetch("/api/v2/prep/draft-mcq", {
            method: "POST",
            headers: {"Content-Type": "application/json", "X-VLP-Token": csrfToken()},
            body: JSON.stringify({
              series: data.series,
              episode: data.episode_id,
              provider,
              model: model || undefined,
              consent: provider !== "ollama",
            }),
          });
          const updated = await res.json();
          if (res.ok) {
            feedback.textContent = updated.message || `${label} drafted a practice MCQ. Please review it carefully.`;
            renderDetail(updated);
          } else {
            feedback.textContent = updated.error || `${label} could not draft a practice MCQ.`;
          }
        } catch (err) {
          feedback.textContent = `${label} could not draft a practice MCQ.`;
        }
      },
      async onEvidenceDraft(choice) {
        const provider = choice?.provider || "ollama";
        const model = choice?.model || "";
        const label = AI_PROVIDER_LABELS[provider] || "AI";
        if (provider !== "ollama") {
          const ok = window.confirm(
            `Send passage excerpts for unresolved questions to ${label} Free Tier to draft evidence line IDs?\nOnly excerpts, questions, options, and verified answers are sent (no file paths or coordinates). Drafts stay marked 'Needs teacher review'.`
          );
          if (!ok) return;
        }
        feedback.textContent = `Drafting passage evidence with ${label}…`;
        try {
          const res = await fetch("/api/v2/prep/evidence-draft", {
            method: "POST",
            headers: {"Content-Type": "application/json", "X-VLP-Token": csrfToken()},
            body: JSON.stringify({
              series: data.series,
              episode: data.episode_id,
              provider,
              model: model || undefined,
              consent: provider !== "ollama",
            }),
          });
          const updated = await res.json();
          if (!res.ok) {
            feedback.textContent = updated.error || `${label} evidence drafting failed. Nothing was changed.`;
            return;
          }
          const rows = Array.isArray(updated.results) ? updated.results : [];
          const drafted = rows.filter(r => r.status === "drafted").length;
          const cached = rows.filter(r => r.status === "cached").length;
          const localMatch = rows.filter(r => r.status === "local_match").length;
          const review = rows.filter(r => r.status === "needs_review").length;
          feedback.textContent = `Evidence check complete: ${drafted} drafted, ${cached} cached, ${localMatch} matched locally, ${review} need manual review.`;
          renderDetail(updated);
        } catch (err) {
          feedback.textContent = `${label} evidence drafting failed. Nothing was changed.`;
        }
      },
      async onSaveEdits({edits, reviewer, save_to_bank, statusEl}) {
        const showSave = (msg, tone = "prep-note") => {
          feedback.textContent = msg;
          if (statusEl) {
            statusEl.textContent = msg;
            statusEl.className = tone;
          }
        };
        if (!Object.keys(edits).length) {
          showSave("No changes to save — edit a field or add an MCQ first.", "pill pill-warning");
          return;
        }
        showSave("Saving teacher edits…");
        const res = await fetch("/api/v2/prep/edits", {
          method: "POST",
          headers: {"Content-Type": "application/json", "X-VLP-Token": csrfToken()},
          body: JSON.stringify({series: data.series, episode: data.episode_id, edits, reviewer, save_to_bank}),
        });
        const updated = await res.json();
        if (res.ok) {
          showSave(save_to_bank ? "Edits saved and added to reusable teaching bank." : "Edits saved.", "pill pill-success");
          renderDetail(updated);
        } else {
          showSave(updated.error || "Save failed.", "pill pill-danger");
        }
      },
      async onBuild(teachingStyle) {
        feedback.textContent = "Building lesson preview…";
        const res = await fetch("/api/v2/prep/build", {
          method: "POST",
          headers: {"Content-Type": "application/json", "X-VLP-Token": csrfToken()},
          body: JSON.stringify({
            series: data.series,
            episode: data.episode_id,
            force: true,
            teaching_style: teachingStyle && teachingStyle !== "auto" ? teachingStyle : undefined,
          }),
        });
        const built = await res.json();
        feedback.textContent = built.message || (res.ok ? "Lesson preview built." : (built.error || "Build failed."));
        if (res.ok && Array.isArray(built.slides_preview)) {
          const card = el("section", null, "stat-card");
          card.append(el("h4", `Lesson Preview (${built.slide_count} slides)`));
          const ol = el("ol", null, "prep-list");
          for (const s of built.slides_preview) {
            const row = el("li", `${s.title}${s.stage ? " · " + s.stage : ""}`);
            if (s.evidence_review) row.append(el("p", s.evidence_review));
            ol.append(row);
          }
          card.append(ol);
          previewHost.replaceChildren(card);
          if (built.status === "blocked") return;
          const audit = el("div", "Checking the built lesson against mapped sources…", "prep-note");
          audit.setAttribute("role", "status");
          card.prepend(audit);
          try {
            const response = await fetch("/api/v2/prep/review", {
              method: "POST",
              headers: {"Content-Type": "application/json", "X-VLP-Token": csrfToken()},
              body: JSON.stringify({series: data.series, episode: data.episode_id}),
            });
            const report = await response.json();
            if (!response.ok) throw new Error(report.error);
            audit.replaceChildren();
            if (report.decision === "disabled") {
              audit.append(el("small", "Source review disabled"));
            } else {
              const count = Array.isArray(report.findings) ? report.findings.length : 0;
              audit.append(el("small", count
                ? `Final human review still required before publishing (${count} background note${count === 1 ? "" : "s"}).`
                : "Source checks look clean — final human review still required before publishing."));
              if (count) {
                const tech = el("details", null, "prep-tech-details");
                tech.append(el("summary", `Technical details (${count} source check${count === 1 ? "" : "s"} — optional)`));
                for (const issue of report.findings) {
                  tech.append(el("p", [issue.slide, issue.source, issue.message].filter(Boolean).join(" · ")));
                }
                audit.append(tech);
              }
            }
          } catch (err) {
            audit.textContent = err.message || "Source check unavailable. Repeat review before production.";
          }
        }
      },
      async onPreviewUpgrade(opts, resultHost) {
        const show = (text, isError = false) => {
          feedback.textContent = text;
          if (resultHost) {
            resultHost.textContent = text;
            resultHost.className = isError ? "pill pill-warning" : "prep-note";
          }
        };
        show("Checking upgrade impact…");
        try {
          const res = await fetch("/api/v2/prep/upgrade-plan", {
            method: "POST",
            headers: {"Content-Type": "application/json", "X-VLP-Token": csrfToken()},
            body: JSON.stringify({
              series: data.series,
              episode: data.episode_id,
              mode: opts.mode,
              teaching_style: opts.teaching_style && opts.teaching_style !== "auto" ? opts.teaching_style : undefined,
              theme: opts.theme || undefined,
              voice: opts.voice || undefined,
            }),
          });
          const plan = await res.json().catch(() => ({}));
          if (!res.ok) {
            const hint = res.status === 403 ? " Try hard-refreshing the page (Ctrl+F5) and retry." : "";
            show((plan.error || "Could not compute upgrade plan.") + hint, true);
            return;
          }
          const status = plan.eligible ? "Eligible" : `Blocked: ${(plan.block_reasons || []).join(" ")}`;
          const rev = plan.preserves_original_revision ? " Original revision will be preserved." : "";
          const flags = [
            plan.requires_rebuild ? "rebuild" : null,
            plan.requires_render ? "render" : null,
            plan.requires_qa ? "QA" : null,
            plan.invalidates_approval ? "revokes stale approval" : null,
          ].filter(Boolean).join(", ");
          const summary = `${plan.label}: ${status}.${flags ? " Steps: " + flags + "." : ""}${rev}`;
          show(summary, !plan.eligible);
        } catch (err) {
          show("Could not reach server to preview upgrade impact. Check that Dashboard is running and try again.", true);
        }
      },
      async onMakeVideo() {
        feedback.textContent = "Starting video production…";
        const res = await fetch("/api/v2/prep/produce", {
          method: "POST",
          headers: {"Content-Type": "application/json", "X-VLP-Token": csrfToken()},
          body: JSON.stringify({series: data.series, episode: data.episode_id}),
        });
        const prod = await res.json();
        if (res.ok) {
          if (prod.run_id) (await import("./planner.js")).rememberRun(prod.run_id, data.series);
          const link = el("a", "Open Active Batch →");
          link.href = prod.run_id ? "#batch/" + encodeURIComponent(prod.run_id) : "#batch";
          feedback.replaceChildren(
            document.createTextNode(`Video queued in batch ${prod.run_id}. Signoff and approval remain terminal-only. `),
            link,
          );
        } else {
          feedback.textContent = prod.error || (prod.block_reasons || []).join(" ") || "Video production blocked.";
        }
      },
    }));
  }

  function populateObjectives(seriesKey, preferredEpisode = "") {
    objSelect.replaceChildren();
    const entry = seriesList.find(s => s.series === seriesKey);
    const objs = entry?.objectives || [];
    for (const o of objs) {
      const oId = String(o.objective_id || "").trim();
      const oTitle = String(o.title || "").trim();
      const optLabel = oId && !oTitle.startsWith(oId) ? `${oId} · ${oTitle}` : (oTitle || oId);
      objSelect.add(new Option(optLabel, o.episode_id));
    }
    if (preferredEpisode && objs.some(o => o.episode_id === preferredEpisode)) {
      objSelect.value = preferredEpisode;
    }
    objectiveRequest?.abort();
    if (objs.length) void loadObjective(seriesKey, objSelect.value);
    else detailHost.replaceChildren(el("p", "No syllabus objectives in this series yet.", "stat-card"));
  }

  function populateSubjects(examId, preferredSeries = "", preferredEpisode = "") {
    subjectSelect.replaceChildren();
    const ex = exams.find(e => e.id === examId);
    const subs = ex?.subjects || [];
    for (const sub of subs) {
      subjectSelect.add(new Option(sub.label + (sub.paper ? " · " + sub.paper : ""), sub.series));
    }
    if (preferredSeries && subs.some(sub => sub.series === preferredSeries)) {
      subjectSelect.value = preferredSeries;
    }
    if (subs.length) populateObjectives(subjectSelect.value, preferredEpisode);
  }

  examSelect.addEventListener("change", () => populateSubjects(examSelect.value));
  subjectSelect.addEventListener("change", () => populateObjectives(subjectSelect.value));
  objSelect.addEventListener("change", () => loadObjective(subjectSelect.value, objSelect.value));

  let initialSeries = "";
  let initialEpisode = "";
  if (initialKey && initialKey.includes("/")) {
    const [rawSer, rawEp] = initialKey.split("/");
    initialSeries = decodeURIComponent(rawSer || "");
    initialEpisode = decodeURIComponent(rawEp || "");
  }
  const matchedExam = initialSeries
    ? exams.find(ex => (ex.subjects || []).some(sub => sub.series === initialSeries))
    : null;
  if (matchedExam) examSelect.value = matchedExam.id;

  workspace.replaceChildren(selectorCard, feedback, detailHost, previewHost, bulkPrepPanel(seriesList, initialSeries || seriesList[0]?.series || ""));
  populateSubjects(examSelect.value, initialSeries, initialEpisode);
}
