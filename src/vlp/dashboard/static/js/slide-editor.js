function node(tag, text, cls) {
  const n = document.createElement(tag);
  if (text != null) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}

function csrfToken() {
  return document.querySelector('meta[name="csrf-token"]')?.content || "";
}

async function jsonPost(url, payload) {
  const res = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-VLP-Token": csrfToken(),
    },
    body: JSON.stringify(payload),
  });
  const text = await res.text();
  let data = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = {error: text || "Request failed."};
  }
  if (!res.ok) throw new Error(data.error || "Request failed.");
  return data;
}

async function jsonGet(url) {
  const res = await fetch(url);
  const text = await res.text();
  let data = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = {error: text || "Request failed."};
  }
  if (!res.ok) throw new Error(data.error || "Request failed.");
  return data;
}

export function openSlideEditorDrawer({series, episode, lessonPath = "", onSaved = null}) {
  document.querySelector("dialog.slide-editor-dialog")?.remove();
  const modal = node("dialog", null, "slide-editor-dialog");
  modal.setAttribute("aria-label", "Edit slides for " + episode);

  const header = node("div", null, "slide-editor-header");
  const titleWrap = node("div");
  const heading = node("h2", "Edit slides — " + episode);
  const subtitle = node("small", "Loading lesson slides...", "slide-editor-sub");
  titleWrap.append(heading, subtitle);

  const headerActions = node("div", null, "slide-editor-header-actions");
  const signoffBtn = node("button", "Signoff (human review)", "btn");
  signoffBtn.type = "button";
  signoffBtn.disabled = true;
  signoffBtn.title = "Human review and signoff remain required before publishing.";
  const approveBtn = node("button", "Approve (human review)", "btn");
  approveBtn.type = "button";
  approveBtn.disabled = true;
  approveBtn.title = "Human approval remains required before publishing.";
  const closeBtn = node("button", "Close", "btn");
  closeBtn.type = "button";
  closeBtn.addEventListener("click", () => modal.close());
  headerActions.append(signoffBtn, approveBtn, closeBtn);
  header.append(titleWrap, headerActions);

  const statusBar = node("p", "", "slide-editor-status");
  statusBar.setAttribute("role", "status");
  statusBar.setAttribute("aria-live", "polite");

  const diagnosticsBox = node("section", null, "slide-editor-diagnostics");
  diagnosticsBox.setAttribute("aria-label", "Lesson quality diagnostics");

  const body = node("div", null, "slide-editor-layout");
  const listCol = node("nav", null, "slide-editor-list");
  listCol.setAttribute("aria-label", "Lesson slides");
  const formCol = node("div", null, "slide-editor-form");
  body.append(listCol, formCol);

  modal.append(header, statusBar, diagnosticsBox, body);
  modal.onclose = () => modal.remove();
  document.body.append(modal);
  if (typeof modal.showModal === "function") modal.showModal();
  else modal.setAttribute("open", "");

  let lessonPayload = null;
  let activeSlideId = null;
  let busy = false;

  function setStatus(text, isError = false) {
    statusBar.textContent = text;
    statusBar.setAttribute("role", isError ? "alert" : "status");
  }

  function renderDiagnostics() {
    diagnosticsBox.replaceChildren();
    const diagnostics = lessonPayload?.diagnostics || {};
    const items = Array.isArray(diagnostics.items) ? diagnostics.items : [];
    diagnosticsBox.append(node("h3", "Quality diagnostics"));
    if (!items.length) {
      diagnosticsBox.append(node("p", "No deterministic educational blockers or review items found."));
      return;
    }
    const summary = `${diagnostics.blocking_count || 0} blocking · ${diagnostics.review_count || 0} needs review`;
    diagnosticsBox.append(node("p", summary, "slide-editor-diagnostics-summary"));
    const list = node("ul", null, "slide-editor-diagnostics-list");
    for (const item of items) {
      const li = node("li");
      li.append(node("strong", `${item.severity || "review"}: ${item.code || "diagnostic"}`));
      li.append(node("p", item.message || "Review this diagnostic."));
      li.append(node("small", item.action || "Review the lesson content."));
      if (item.slide_id && lessonPayload.slides?.some(s => s.slide_id === item.slide_id)) {
        const openBtn = node("button", "Open affected slide", "btn");
        openBtn.type = "button";
        openBtn.addEventListener("click", () => {
          activeSlideId = item.slide_id;
          renderSlideList();
          renderSlideForm();
        });
        li.append(openBtn);
      }
      list.append(li);
    }
    diagnosticsBox.append(list);
  }

  function renderSlideForm() {
    formCol.replaceChildren();
    if (!lessonPayload || !Array.isArray(lessonPayload.slides) || !lessonPayload.slides.length) {
      formCol.append(node("p", "No slides found in this lesson."));
      return;
    }
    const slide = lessonPayload.slides.find(s => s.slide_id === activeSlideId) || lessonPayload.slides[0];
    activeSlideId = slide.slide_id;

    const meta = node(
      "p",
      `Slide ${slide.slide_index || ""} · ${slide.kind || "slide"}${slide.read_only ? " · Read-only" : ""}${slide.truth && slide.truth.label ? ` · ${slide.truth.label}` : ""}`,
      "slide-editor-meta",
    );
    formCol.append(meta);
    if (slide.truth && Array.isArray(slide.truth.errors) && slide.truth.errors.length > 0) {
      const box = node("div", null, "slide-editor-truth-errors");
      box.style.cssText = "border:1px solid #ef4444;background:rgba(239,68,68,0.12);padding:8px 10px;border-radius:8px;margin-bottom:10px;font-size:0.88rem;";
      for (const err of slide.truth.errors) {
        box.append(node("p", String(err.message || err.code || "Verification error")));
      }
      if (slide.truth.expected) {
        box.append(node("p", `Expected: ${slide.truth.expected}`));
      }
      formCol.append(box);
    }
    if (slide.truth) {
      const grounding = slide.truth.source_grounding || {};
      const infoRow = node("div", null, "slide-editor-grounding");
      infoRow.style.cssText = "display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:10px;font-size:0.82rem;opacity:0.9;";
      const refLabel = grounding.paper_ref
        ? `Source: ${grounding.paper_ref}`
        : grounding.question_ref
          ? "Official question_ref attached"
          : grounding.has_evidence
            ? `Evidence citations: ${grounding.citation_count || 0}`
            : "No official key/source attached";
      infoRow.append(node("span", refLabel));
      const recheckBtn = node("button", "Re-check slide", "button");
      recheckBtn.type = "button";
      recheckBtn.addEventListener("click", async () => {
        recheckBtn.disabled = true;
        try {
          const res = await fetch("/api/v2/editor/slide/recheck", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              path: lessonPayload.lesson_path,
              slide_id: slide.slide_id,
              authoring_mode: "deterministic",
            }),
          });
          const data = await res.json();
          if (res.ok && data.truth) {
            slide.truth = { ...slide.truth, ...data.truth };
            renderSlideList();
            renderSlideForm();
            setStatus(`Re-checked ${slide.slide_id}: ${data.truth.label}`);
          } else {
            setStatus(data.error || "Re-check failed.");
          }
        } catch (err) {
          setStatus(`Re-check error: ${err.message}`);
        } finally {
          recheckBtn.disabled = false;
        }
      });
      infoRow.append(recheckBtn);
      formCol.append(infoRow);
    }

    const editable = new Set(slide.editable_fields || []);
    const fields = slide.fields || {};
    const form = node("form", null, "slide-editor-fields");

    let titleInput = null;
    const titleKey = editable.has("title")
      ? "title"
      : editable.has("heading")
        ? "heading"
        : fields.title != null
          ? "title"
          : fields.heading != null
            ? "heading"
            : null;
    if (titleKey) {
      const lbl = node("label", "Slide title");
      titleInput = document.createElement("input");
      titleInput.type = "text";
      titleInput.name = titleKey;
      titleInput.value = String(fields[titleKey] || "");
      titleInput.disabled = Boolean(slide.read_only);
      lbl.append(titleInput);
      form.append(lbl);
    }

    let bulletsInput = null;
    const bodyKey = editable.has("bullets")
      ? "bullets"
      : editable.has("body")
        ? "body"
        : editable.has("on_screen_text")
          ? "on_screen_text"
          : null;
    if (bodyKey) {
      const lbl = node("label", bodyKey === "bullets" ? "Slide points (one per line)" : "On-screen text");
      bulletsInput = document.createElement("textarea");
      bulletsInput.name = bodyKey;
      bulletsInput.rows = 4;
      const cur = fields[bodyKey];
      bulletsInput.value = Array.isArray(cur)
        ? cur.map(item => {
            if (item && typeof item === "object") {
              if (typeof item.t === "string") return item.t;
              if (Array.isArray(item.pair)) return item.pair.join(" – ");
            }
            return String(item ?? "");
          }).join("\n")
        : String(cur || "");
      bulletsInput.disabled = Boolean(slide.read_only);
      lbl.append(bulletsInput);
      form.append(lbl);
    }

    let questionInput = null;
    if (editable.has("question")) {
      const lbl = node("label", "Question");
      questionInput = document.createElement("textarea");
      questionInput.name = "question";
      questionInput.rows = 2;
      questionInput.value = String(fields.question || "");
      questionInput.disabled = Boolean(slide.read_only);
      lbl.append(questionInput);
      form.append(lbl);
    }

    let optionsInput = null;
    const initialOptionsText = Array.isArray(fields.options)
      ? fields.options.map(item => String(item ?? "")).join("\n")
      : "";
    if (editable.has("options")) {
      const lbl = node("label", "Options (one per line, in printed order)");
      optionsInput = document.createElement("textarea");
      optionsInput.name = "options";
      optionsInput.rows = 4;
      optionsInput.value = initialOptionsText;
      optionsInput.disabled = Boolean(slide.read_only);
      lbl.append(optionsInput);
      form.append(lbl);
    }

    let narrationInput = null;
    const formatNarrationItem = item => (item && typeof item === "object") ? JSON.stringify(item) : String(item ?? "");
    const initialNarrationText = Array.isArray(fields.narration)
      ? fields.narration.map(formatNarrationItem).join("\n")
      : String(fields.narration || "");
    if (editable.has("narration") || fields.narration != null) {
      const lbl = node("label", "Spoken narration (one line per cue)");
      narrationInput = document.createElement("textarea");
      narrationInput.name = "narration";
      narrationInput.rows = 4;
      narrationInput.value = initialNarrationText;
      narrationInput.disabled = Boolean(slide.read_only);
      lbl.append(narrationInput);
      form.append(lbl);
    }

    const buildPatch = () => {
      const patch = {};
      if (titleInput && titleKey && editable.has(titleKey)) patch[titleKey] = titleInput.value.trim();
      if (bulletsInput && bodyKey) {
        if (bodyKey === "bullets") {
          patch.bullets = bulletsInput.value.split("\n").map(l => l.trim()).filter(Boolean);
        } else {
          patch[bodyKey] = bulletsInput.value.trim();
        }
      }
      if (questionInput && editable.has("question")) {
        const nextQ = questionInput.value.trim();
        if (nextQ !== String(fields.question || "").trim()) patch.question = nextQ;
      }
      if (optionsInput && editable.has("options") && optionsInput.value !== initialOptionsText) {
        patch.options = optionsInput.value.split("\n").map(l => l.trim()).filter(Boolean);
      }
      if (narrationInput && editable.has("narration") && narrationInput.value !== initialNarrationText) {
        const lines = narrationInput.value.split("\n").map(l => l.trim()).filter(Boolean);
        patch.narration = Array.isArray(fields.narration)
          ? lines.map(line => {
              if (line.startsWith("{") && line.endsWith("}")) {
                try { return JSON.parse(line); } catch { return line; }
              }
              return line;
            })
          : lines.join(" ");
      }
      return patch;
    };

    const actionRow = node("div", null, "slide-editor-save-row");
    const saveOnlyBtn = node("button", "Save slide", "btn");
    saveOnlyBtn.type = "button";
    saveOnlyBtn.disabled = busy || Boolean(slide.read_only);
    const saveAndVideoBtn = node("button", "Save & update video", "btn btn-primary");
    saveAndVideoBtn.type = "button";
    saveAndVideoBtn.disabled = busy || Boolean(slide.read_only);

    async function submitEdit(rerender) {
      if (busy || slide.read_only) return;
      busy = true;
      saveOnlyBtn.disabled = saveAndVideoBtn.disabled = true;
      setStatus(rerender ? "Saving slide and updating changed video chunk..." : "Saving slide...");
      try {
        const res = await jsonPost("/api/v2/editor/slide/edit", {
          series,
          episode,
          path: lessonPayload.lesson_path || lessonPath || undefined,
          lesson_id: lessonPayload.lesson_id,
          slide_id: slide.slide_id,
          expected_revision: lessonPayload.lesson_revision,
          patch: buildPatch(),
          rerender,
        });
        if (res.lesson_revision) lessonPayload.lesson_revision = res.lesson_revision;
        const msg = res.rerender?.message || res.message || "Slide saved.";
        busy = false;
        setStatus(msg);
        await reloadLesson(slide.slide_id, msg);
        if (typeof onSaved === "function") onSaved(res);
      } catch (err) {
        busy = false;
        saveOnlyBtn.disabled = saveAndVideoBtn.disabled = Boolean(slide.read_only);
        setStatus(err.message || "Could not save slide.", true);
      }
    }

    saveOnlyBtn.addEventListener("click", () => { void submitEdit(false); });
    saveAndVideoBtn.addEventListener("click", () => { void submitEdit(true); });
    actionRow.append(saveOnlyBtn, saveAndVideoBtn);
    form.append(actionRow);
    formCol.append(form);

    // Quick actions
    const quickActions = Array.isArray(slide.quick_actions) ? slide.quick_actions : [];
    if (quickActions.length && !slide.read_only) {
      const qaBox = node("div", null, "slide-editor-quick-actions");
      qaBox.append(node("strong", "Quick actions"));
      const qaBar = node("div", null, "slide-editor-qa-buttons");
      for (const qa of quickActions) {
        const btn = node("button", qa.label || qa.action_id, "btn");
        btn.type = "button";
        const unavailable = qa.available === false;
        btn.disabled = busy || unavailable;
        btn.title = (unavailable && qa.reason) ? qa.reason : (qa.description || "");
        let layoutSelect = null;
        const needsLayout = qa.action_id === "switch_constrained_layout" && qa.requires_payload;
        if (needsLayout) {
          layoutSelect = document.createElement("select");
          layoutSelect.className = "slide-editor-qa-layout";
          layoutSelect.setAttribute("aria-label", "Approved layout");
          layoutSelect.disabled = busy || unavailable;
          const placeholder = node("option", "Choose a layout");
          placeholder.value = "";
          layoutSelect.append(placeholder);
          const current = slide.fields && slide.fields.layout_family;
          for (const family of Array.isArray(qa.allowed_values) ? qa.allowed_values : []) {
            const opt = node("option", String(family).replaceAll("_", " ") + (family === current ? " (current)" : ""));
            opt.value = family;
            layoutSelect.append(opt);
          }
        }
        btn.addEventListener("click", async () => {
          if (busy || unavailable) return;
          if (needsLayout && !layoutSelect.value) {
            setStatus("Choose an approved layout from the list first, then click Switch Approved Layout.", true);
            return;
          }
          busy = true;
          setStatus("Applying " + (qa.label || qa.action_id) + "...");
          try {
            const res = await jsonPost("/api/v2/editor/slide/quick-action", {
              series,
              episode,
              path: lessonPayload.lesson_path || lessonPath || undefined,
              lesson_id: lessonPayload.lesson_id,
              slide_id: slide.slide_id,
              action_id: qa.action_id,
              expected_revision: lessonPayload.lesson_revision,
              rerender: false,
              ...(needsLayout ? {payload: {layout_family: layoutSelect.value}} : {}),
            });
            const msg = res.summary || res.message || "Quick action applied.";
            busy = false;
            await reloadLesson(slide.slide_id, msg);
          } catch (err) {
            busy = false;
            setStatus(err.message || "Could not apply quick action.", true);
          }
        });
        if (layoutSelect) {
          const group = node("span", null, "slide-editor-qa-layout-group");
          group.append(layoutSelect, btn);
          qaBar.append(group);
        } else {
          qaBar.append(btn);
        }
      }
      qaBox.append(qaBar);
      formCol.append(qaBox);
    }
  }

  function renderSlideList() {
    listCol.replaceChildren();
    if (!lessonPayload || !Array.isArray(lessonPayload.slides)) return;
    for (const s of lessonPayload.slides) {
      const btn = node("button", null, "slide-editor-item" + (s.slide_id === activeSlideId ? " is-active" : ""));
      btn.type = "button";
      const label = (s.fields && s.fields.title) || s.slide_id;
      const badgeIcon = s.truth
        ? ({ red: " [ERROR]", blue: " [Math OK]", green: " [Key OK]", yellow: "" }[s.truth.badge] || "")
        : "";
      btn.append(node("strong", String(label)), node("small", `${s.kind || "slide"}${badgeIcon}`));
      btn.addEventListener("click", () => {
        activeSlideId = s.slide_id;
        renderSlideList();
        renderSlideForm();
      });
      listCol.append(btn);
    }
  }

  async function reloadLesson(preserveSlideId = null, keepStatus = null) {
    const qp = new URLSearchParams();
    if (series) qp.set("series", series);
    if (episode) qp.set("episode", episode);
    if (lessonPath) qp.set("path", lessonPath);
    try {
      lessonPayload = await jsonGet("/api/v2/editor/lesson?" + qp.toString());
      subtitle.textContent = `${lessonPayload.slide_count || 0} slides · Theme: ${lessonPayload.theme || "chai_hybrid"}`;
      activeSlideId = preserveSlideId || lessonPayload.slides?.[0]?.slide_id || null;
      renderDiagnostics();
      renderSlideList();
      renderSlideForm();
      if (keepStatus) setStatus(keepStatus);
      else setStatus("Select a slide to edit its text, narration, or quick actions.");
    } catch (err) {
      subtitle.textContent = "Could not load lesson.";
      setStatus(err.message || "Could not load lesson slides.", true);
    }
  }

  void reloadLesson();
  return modal;
}

export function createCoveragePanel() {
  const details = node("details", null, "planner-coverage-panel");
  const summary = node("summary", "Curriculum coverage");
  const body = node("div", null, "planner-coverage-body");
  const refreshBtn = node("button", "Refresh coverage", "btn");
  refreshBtn.type = "button";
  const stats = node("p", "Open to check lesson coverage across the workspace.", "planner-coverage-stats");
  const list = node("ul", null, "planner-coverage-list");
  body.append(refreshBtn, stats, list);
  details.append(summary, body);

  let loaded = false;
  async function loadCoverage() {
    stats.textContent = "Loading curriculum coverage...";
    list.replaceChildren();
    try {
      const data = await jsonGet("/api/v2/coverage?page=1&page_size=12");
      loaded = true;
      const totals = data.summary || data.counts || {};
      const items = Array.isArray(data.items) ? data.items : [];
      const total = data.total_items ?? totals.total ?? items.length;
      const ready = totals.ready ?? totals.reviewed ?? items.filter(i => i.status === "ready" || i.status === "reviewed").length;
      const needsWork = totals.needs_work ?? totals.missing ?? Math.max(0, total - ready);
      stats.textContent = `Total: ${total} · Ready: ${ready} · Needs work: ${needsWork}`;
      for (const item of items.slice(0, 8)) {
        const li = node("li", `${item.title || item.item_id} — ${item.status || "planned"}`);
        list.append(li);
      }
      if (!items.length) {
        list.append(node("li", "No coverage entries found yet."));
      }
    } catch (err) {
      stats.textContent = err.message || "Could not load curriculum coverage.";
    }
  }

  details.addEventListener("toggle", () => {
    if (details.open && !loaded) void loadCoverage();
  });
  refreshBtn.addEventListener("click", () => { void loadCoverage(); });
  return details;
}
