// "Start here" on the Planner: create a series, then add its lessons from the textbook. No typing of files.

const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};

async function json(response) {
  const text = await response.text();
  let data;
  try { data = JSON.parse(text); } catch { data = {}; }
  if (!response.ok) throw new Error(data.error || "The request failed. Try again.");
  return data;
}

function csrfToken() {
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content;
  if (!csrf || csrf === "__VLP_CSRF_TOKEN__") throw new Error("Reload the dashboard to refresh its security token.");
  return csrf;
}

function select(id, label) {
  const wrap = el("label", label);
  wrap.htmlFor = id;
  const node = document.createElement("select");
  node.id = id;
  node.className = "select";
  wrap.append(node);
  return [wrap, node];
}

function fill(node, items, keep) {
  node.replaceChildren();
  for (const item of items) {
    const option = el("option", item.label);
    option.value = item.key;
    node.append(option);
  }
  if (keep && items.some(item => item.key === keep)) node.value = keep;
}

// What a textbook line says: found on this PC or not.
export function bookLine(book) {
  return book.found
    ? `${book.label} ✓ found on this PC`
    : `${book.label} ✗ not on this PC yet — after creating the series, add it with Add PDF → Textbook`;
}

function syllabusImportWidget({idPrefix, getScope, seriesKey = "", heading = "Upload / update official syllabus (PDF, image, Excel .xlsx, CSV, JSON, TXT)", onSaved}) {
  const sylBox = el("div", null, "planner-syllabus-import");
  sylBox.append(el("strong", heading));
  const sylInput = document.createElement("input");
  sylInput.type = "file";
  sylInput.id = `${idPrefix}-file`;
  sylInput.accept = ".pdf,.png,.jpg,.jpeg,.webp,.xlsx,.csv,.json,.txt,.md";
  const sylParseBtn = el("button", "Parse syllabus", "btn");
  sylParseBtn.type = "button";
  sylParseBtn.id = `${idPrefix}-parse`;
  const sylStatus = el("p", "", "planner-setup-status");
  const sylPreview = el("div", null, "planner-syllabus-preview");
  let parsedSyllabus = null;

  function renderSyllabusPreview() {
    sylPreview.replaceChildren();
    if (!parsedSyllabus || !Array.isArray(parsedSyllabus.units)) return;
    const totalW = parsedSyllabus.units.reduce((acc, u) => acc + (Number(u.weight) || 0), 0);
    const count = parsedSyllabus.units.reduce((acc, u) => acc + (u.subtopics?.length || 0), 0);
    const summary = el(
      "p",
      `Units: ${parsedSyllabus.units.length} · Sub-topics: ${count} · Total weight: ${Math.round(totalW * 100) / 100}%`,
      "planner-setup-status",
    );
    sylPreview.append(summary);
    for (const warn of parsedSyllabus.warnings || []) {
      const wp = el("p", warn, "planner-setup-problem");
      wp.setAttribute("role", "alert");
      sylPreview.append(wp);
    }
    const list = el("ul", null, "planner-chapter-list");
    parsedSyllabus.units.forEach((u, ui) => {
      const li = el("li", null, "planner-chapter");
      const titleIn = document.createElement("input");
      titleIn.type = "text";
      titleIn.value = u.title || "";
      titleIn.setAttribute("aria-label", `Unit ${ui + 1} title`);
      titleIn.addEventListener("input", () => { u.title = titleIn.value; });
      const weightIn = document.createElement("input");
      weightIn.type = "number";
      weightIn.step = "0.5";
      weightIn.style.width = "72px";
      weightIn.value = String(u.weight ?? 0);
      weightIn.setAttribute("aria-label", `Unit ${ui + 1} weight`);
      weightIn.addEventListener("input", () => {
        u.weight = Number(weightIn.value) || 0;
        const tw = parsedSyllabus.units.reduce((acc, x) => acc + (Number(x.weight) || 0), 0);
        summary.textContent = `Units: ${parsedSyllabus.units.length} · Sub-topics: ${count} · Total weight: ${Math.round(tw * 100) / 100}%`;
      });
      const subsArea = document.createElement("textarea");
      subsArea.rows = Math.min(6, Math.max(2, (u.subtopics || []).length));
      subsArea.style.width = "100%";
      subsArea.value = (u.subtopics || []).map(st => st.title).join("\n");
      subsArea.addEventListener("input", () => {
        u.subtopics = subsArea.value.split("\n").map(t => t.trim()).filter(Boolean)
          .map((title, si) => ({id: `${u.id || ui + 1}.${si + 1}`, title}));
      });
      li.append(titleIn, document.createTextNode(" Weight %: "), weightIn, subsArea);
      list.append(li);
    });
    if (parsedSyllabus.units.length) {
      const saveBtn = el("button", seriesKey ? "Save syllabus & sync lessons" : "Save syllabus & create/sync series", "btn btn-primary");
      saveBtn.type = "button";
      saveBtn.id = `${idPrefix}-save`;
      saveBtn.addEventListener("click", async () => {
        saveBtn.disabled = true;
        sylStatus.textContent = "Saving syllabus and syncing lessons…";
        try {
          const scope = getScope();
          const res = await fetch("/api/syllabus/save", {
            method: "POST",
            headers: {"Content-Type": "application/json", "X-VLP-CSRF": csrfToken()},
            body: JSON.stringify({
              token: csrfToken(),
              exam: scope.exam,
              class: scope.class,
              paper: scope.paper,
              subject: scope.subject,
              language: scope.language,
              series_key: seriesKey || "",
              spec: {source: parsedSyllabus.source_name || "syllabus.json", units: parsedSyllabus.units},
            }),
          }).then(json);
          sylStatus.textContent = res.message;
          onSaved(res.series, res);
        } catch (err) {
          sylStatus.textContent = err.message;
          sylStatus.setAttribute("role", "alert");
          saveBtn.disabled = false;
        }
      });
      sylPreview.append(list, saveBtn);
    }
  }

  sylParseBtn.addEventListener("click", async () => {
    const file = sylInput.files?.[0];
    if (!file) {
      sylStatus.textContent = "Choose a syllabus file first.";
      return;
    }
    sylParseBtn.disabled = true;
    sylStatus.textContent = `Parsing ${file.name}…`;
    try {
      const scope = getScope();
      const bytes = new Uint8Array(await file.arrayBuffer());
      let binary = "";
      for (let i = 0; i < bytes.length; i += 1) binary += String.fromCharCode(bytes[i]);
      const b64 = btoa(binary);
      parsedSyllabus = await fetch("/api/syllabus/parse", {
        method: "POST",
        headers: {"Content-Type": "application/json", "X-VLP-CSRF": csrfToken()},
        body: JSON.stringify({
          token: csrfToken(),
          filename: file.name,
          content_base64: b64,
          language: scope.language || "mr",
        }),
      }).then(json);
      const methodTag = parsedSyllabus.extraction_method ? ` (${parsedSyllabus.extraction_method})` : "";
      sylStatus.textContent = `Parsed ${parsedSyllabus.row_count} sub-topics from ${parsedSyllabus.source_name}${methodTag}. Review below before saving.`;
      renderSyllabusPreview();
    } catch (err) {
      sylStatus.textContent = err.message;
      sylStatus.setAttribute("role", "alert");
    } finally {
      sylParseBtn.disabled = false;
    }
  });
  sylBox.append(sylInput, sylParseBtn, sylStatus, sylPreview);
  return sylBox;
}

export function newSeriesPanel(onCreated) {
  const box = el("section", null, "planner-new-series");
  box.id = "planner-new-series-panel";
  box.append(el("h3", "New series"));
  const status = el("p", "Loading the exams…", "planner-setup-status");
  status.setAttribute("role", "status");
  box.append(status);
  fetch("/api/setup/catalog").then(json).then(data => {
    if (!box.isConnected && !box.parentNode) return;
    if (!data.exams?.length) {
      status.textContent = "No exams were found in the sources folder.";
      return;
    }
    status.textContent = "Choose the exam, class, paper and subject. The textbooks it uses are shown below.";
    const [examLabel, exam] = select("planner-new-exam", "Exam");
    const [classLabel, klass] = select("planner-new-class", "Class");
    const [paperLabel, paper] = select("planner-new-paper", "Paper");
    const [subjectLabel, subject] = select("planner-new-subject", "Subject");
    const [languageLabel, language] = select("planner-new-language", "Language of the videos");
    fill(exam, data.exams);
    fill(language, data.languages);
    const books = el("ul", null, "planner-new-books");
    const create = el("button", "Create series", "btn btn-primary");
    create.type = "button";
    create.id = "planner-create-series";
    const pick = (list, key) => list.find(item => item.key === key) || list[0];
    function sync(changed) {
      const e = pick(data.exams, exam.value);
      if (changed === "exam") language.value = e.language;
      fill(klass, e.classes, klass.value);
      const c = pick(e.classes, klass.value);
      fill(paper, c.papers, paper.value);
      const p = pick(c.papers, paper.value);
      fill(subject, p.subjects, subject.value);
      const s = pick(p.subjects, subject.value);
      books.replaceChildren();
      if (!s.books.length) {
        books.append(el("li", "This exam has no textbook linked for this subject. You can still type lessons yourself.",
          "planner-book-missing"));
      }
      for (const book of s.books) books.append(el("li", bookLine(book), book.found ? "planner-book-found" : "planner-book-missing"));
    }
    exam.addEventListener("change", () => sync("exam"));
    for (const node of [klass, paper, subject]) node.addEventListener("change", () => sync());
    sync("exam");
    create.addEventListener("click", async () => {
      create.disabled = true;
      status.textContent = "Creating the series…";
      status.setAttribute("role", "status");
      try {
        const body = new URLSearchParams({
          token: csrfToken(), exam: exam.value, class: klass.value, paper: paper.value,
          subject: subject.value, language: language.value,
        });
        const result = await fetch("/api/setup/series", {
          method: "POST", headers: {"Content-Type": "application/x-www-form-urlencoded"}, body,
        }).then(json);
        status.textContent = result.message;
        onCreated(result.series, result);
      } catch (error) {
        status.textContent = error.message;
        status.setAttribute("role", "alert");
        create.disabled = false;
      }
    });
    const textbooks = el("div", null, "planner-new-books-box");
    textbooks.append(el("strong", "Textbooks for this subject"), books);

    const sylBox = syllabusImportWidget({
      idPrefix: "planner-syllabus",
      heading: "Official syllabus (optional — PDF, image, Excel .xlsx, CSV, JSON, TXT)",
      getScope: () => ({
        exam: exam.value,
        class: klass.value,
        paper: paper.value,
        subject: subject.value,
        language: language.value,
      }),
      onSaved: (seriesKey, res) => onCreated(seriesKey, res),
    });

    box.append(examLabel, classLabel, paperLabel, subjectLabel, languageLabel, textbooks, sylBox, create);
  }).catch(error => {
    status.textContent = error.message;
    status.setAttribute("role", "alert");
  });
  return box;
}

export function syllabusLessonsPanel(series, onSync) {
  const box = el("section", null, "planner-textbook-lessons");
  box.id = "planner-syllabus-lessons";
  box.append(el("h3", "Lessons from the syllabus"));
  const status = el("p", "Loading official syllabus objectives…", "planner-setup-status");
  status.setAttribute("role", "status");
  box.append(status);
  fetch("/api/setup/syllabus?series=" + encodeURIComponent(series)).then(json).then(data => {
    const objectives = data.objectives || [];
    if (data.problem) {
      const problem = el("p", data.problem, "planner-setup-problem");
      problem.setAttribute("role", "alert");
      box.append(problem);
    }
    if (!objectives.length) {
      status.textContent = "No syllabus objectives found for this series yet.";
    } else {
      const missing = objectives.filter(item => !item.already);
      const weightNote = data.subject_weight == null ? "" : ` · Subject weight ${data.subject_weight}%`;
      status.textContent = missing.length
        ? `${objectives.length} official syllabus objectives${weightNote} · ${missing.length} not added yet.`
        : `All ${objectives.length} official syllabus objectives are in this series${weightNote}.`;
      const list = el("ol", null, "planner-chapter-list");
      for (const item of objectives) {
        const row = el("li", null, "planner-chapter");
        const title = [item.id, item.topic, item.objective]
          .filter((x, i, a) => x && a.indexOf(x) === i)
          .join(" · ");
        row.append(el("strong", title));
        const notes = [
          item.already ? "added" : "not added yet",
          item.weight != null ? `${item.weight}%` : (item.unit_weight != null ? `unit ${item.unit_weight}%` : ""),
          item.episodes?.length ? item.episodes.join(", ") : "",
          item.source ? item.source : "",
        ].filter(Boolean);
        if (notes.length) row.append(el("small", " · " + notes.join(" · "), "planner-chapter-note"));
        list.append(row);
      }
      box.append(list);
      const syncBtn = el(
        "button",
        missing.length ? `Sync ${missing.length} missing syllabus lesson(s)` : "Sync lessons from syllabus",
        "btn btn-primary",
      );
      syncBtn.type = "button";
      syncBtn.id = "planner-sync-syllabus";
      syncBtn.addEventListener("click", () => {
        syncBtn.disabled = true;
        status.textContent = "Syncing lessons from official syllabus…";
        onSync();
      });
      box.append(syncBtn);
    }
    if (data.scope?.exam && data.scope?.class && data.scope?.paper && data.scope?.subject) {
      box.append(syllabusImportWidget({
        idPrefix: "planner-existing-syllabus",
        seriesKey: series,
        heading: objectives.length
          ? "Update official syllabus (PDF, image, Excel .xlsx, CSV, JSON, TXT)"
          : "Upload official syllabus (PDF, image, Excel .xlsx, CSV, JSON, TXT)",
        getScope: () => data.scope,
        onSaved: () => onSync(),
      }));
    }
    if (data.official_links?.length) {
      const refs = el("div", null, "planner-syllabus-note");
      refs.append(el("strong", "Official exam syllabus references"));
      refs.append(el("p", "Official syllabi can change — verify against these official sites when updating:"));
      const linksList = el("ul");
      for (const url of data.official_links) {
        const li = el("li");
        const a = el("a", url);
        a.href = url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        li.append(a);
        linksList.append(li);
      }
      refs.append(linksList);
      box.append(refs);
    }
  }).catch(error => {
    status.textContent = error.message || "Could not load the official syllabus.";
    status.setAttribute("role", "alert");
  });
  return box;
}

export function lessonsPanel(series, onAdd) {
  const box = el("section", null, "planner-textbook-lessons");
  box.id = "planner-textbook-lessons";
  box.append(el("h3", "Lessons from the textbook"));
  const status = el("p", "Reading the textbook's contents page… The first time can take up to a minute.",
    "planner-setup-status");
  status.setAttribute("role", "status");
  box.append(status);
  fetch("/api/setup/chapters?series=" + encodeURIComponent(series)).then(json).then(data => {
    if (data.problem) {
      const problem = el("p", data.problem, "planner-setup-problem");
      problem.setAttribute("role", "alert");
      box.append(problem);
    }
    if (!data.chapters.length) {
      status.textContent = "No chapters to show. You can still type lessons yourself under Add lesson.";
      return;
    }
    const fresh = data.chapters.filter(item => !item.already);
    status.textContent = fresh.length
      ? `Found ${data.chapters.length} chapters. Untick any you don't want, then press Add ticked lessons.`
      : "Every chapter of the textbook is already a lesson in this series.";
    const list = el("ul", null, "planner-chapter-list");
    for (const item of data.chapters) {
      const row = el("li", null, "planner-chapter");
      const label = el("label");
      const tick = document.createElement("input");
      tick.type = "checkbox";
      tick.dataset.ref = item.ref;
      tick.checked = !item.already;
      tick.disabled = item.already;
      label.append(tick, document.createTextNode(` ${item.number}. ${item.title}`));
      row.append(label);
      const notes = [];
      if (item.pages) notes.push("pages " + item.pages);
      if (item.already) notes.push("already added");
      if (item.on_syllabus === true) notes.push("on the syllabus");
      if (item.on_syllabus === false) notes.push("not found in the syllabus");
      if (notes.length) row.append(el("small", " · " + notes.join(" · "), "planner-chapter-note"));
      list.append(row);
    }
    box.append(list);
    if (data.syllabus === null) {
      box.append(el("small", "No syllabus PDF for this series yet. Add one with Add PDF → Syllabus to see which "
        + "chapters are on the syllabus.", "planner-syllabus-note"));
    } else if (data.syllabus?.missing?.length) {
      const missing = el("div", null, "planner-syllabus-missing");
      missing.append(el("strong", "Syllabus topics with no chapter in the textbook"));
      const items = el("ul");
      for (const topic of data.syllabus.missing) items.append(el("li", topic));
      missing.append(items);
      box.append(missing);
    }
    const add = el("button", "Add ticked lessons", "btn btn-primary");
    add.type = "button";
    add.id = "planner-add-chapters";
    add.disabled = !fresh.length;
    add.addEventListener("click", () => {
      const refs = [...list.querySelectorAll("input[data-ref]:checked:not(:disabled)")].map(input => input.dataset.ref);
      if (!refs.length) {
        status.textContent = "Tick at least one lesson first.";
        status.setAttribute("role", "alert");
        return;
      }
      add.disabled = true;
      onAdd(refs);
    });
    box.append(add);
  }).catch(error => {
    status.textContent = error.message + " You can still type lessons yourself under Add lesson.";
    status.setAttribute("role", "alert");
  });
  return box;
}

// The first step of the Planner, in order: New series, Lessons from the syllabus, then Make videos below.
export function startHere({series = "", lessonCount = 0, onCreated, onSyncSyllabus, openLessons = false, syllabusSubtopics = 0}) {
  const section = el("section", null, "planner-setup");
  section.id = "planner-setup";
  section.append(el("h2", "Start here"));
  const steps = el("ol", null, "planner-setup-steps");
  for (const step of [
    syllabusSubtopics
      ? "Series: created automatically from the sources folder, with one lesson per syllabus sub-topic."
      : "New series: choose the exam, class, paper and subject.",
    "Lessons from the syllabus: review and sync lessons from the exam's official syllabus (check official site links for updates).",
    "Make videos: select lessons below and press Make videos for selected lessons.",
  ]) steps.append(el("li", step));
  section.append(steps);
  const buttons = el("div", null, "planner-setup-buttons");
  const panel = el("div", null, "planner-setup-panel");
  const newButton = el("button", syllabusSubtopics ? "Add another series" : "New series", "btn");
  newButton.type = "button";
  newButton.id = "planner-new-series";
  newButton.setAttribute("aria-expanded", "false");
  buttons.append(newButton);
  let lessonsButton = null;
  const show = (which) => {
    const open = which === "new" ? newButton : lessonsButton;
    const wasOpen = open?.getAttribute("aria-expanded") === "true";
    newButton.setAttribute("aria-expanded", "false");
    lessonsButton?.setAttribute("aria-expanded", "false");
    panel.replaceChildren();
    if (wasOpen) return;
    open.setAttribute("aria-expanded", "true");
    panel.append(which === "new" ? newSeriesPanel(onCreated) : syllabusLessonsPanel(series, onSyncSyllabus));
  };
  newButton.addEventListener("click", () => show("new"));
  if (series) {
    lessonsButton = el("button", "Lessons from the syllabus", "btn btn-primary");
    lessonsButton.type = "button";
    lessonsButton.id = "planner-find-lessons";
    lessonsButton.setAttribute("aria-expanded", "false");
    lessonsButton.addEventListener("click", () => show("lessons"));
    buttons.append(lessonsButton);
    if (!lessonCount) section.append(el("p", "This series has no lessons yet. Press Lessons from the syllabus.",
      "planner-setup-hint"));
    else if (syllabusSubtopics) section.append(el("p",
      "This series has one lesson for each of the " + syllabusSubtopics + " official syllabus sub-topics.",
      "planner-setup-hint"));
  }
  section.append(buttons, panel);
  if (openLessons && lessonsButton) show("lessons");
  return section;
}
