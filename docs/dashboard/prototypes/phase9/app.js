const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};

const content = document.querySelector("#content");

function panel(title, subtitle) {
  const section = el("section", null, "panel");
  section.append(el("h2", title));
  if (subtitle) section.append(el("p", subtitle));
  return section;
}

function setup() {
  const section = el("section", null, "grid");
  const bulk = el("button", null, "btn mode-card selected");
  bulk.append(el("h2", "Bulk videos"), el("p", "Create several episodes from a paper or topic list."));
  const single = el("button", null, "btn mode-card");
  single.append(el("h2", "Single video"), el("p", "Create one episode in an existing series."));
  bulk.addEventListener("click", () => {
    bulk.classList.add("selected"); single.classList.remove("selected");
  });
  single.addEventListener("click", () => {
    single.classList.add("selected"); bulk.classList.remove("selected");
  });
  section.append(bulk, single);
  const context = panel("Exam context");
  context.className = "panel";
  const fields = el("div", null, "context");
  for (const [labelText, value] of [
    ["Series", "msce-class4-paper1"], ["Exam", "MSCE Scholarship"], ["Class", "Class 4"],
    ["Paper", "Paper 1"], ["Subject", "Marathi"], ["Language", "Marathi"],
  ]) {
    const label = el("label", labelText);
    const input = document.createElement("input");
    input.value = value;
    label.append(input);
    fields.append(label);
  }
  context.append(fields);
  return [section, context];
}

function sources() {
  const section = panel("PDF source manager", "Choose a source kind and add one or more PDF files.");
  section.append(el("p", "Textbook reuse terms are the user's responsibility. Rights notice: Sample licence L-2026-01.", "rights"));
  const kind = el("label", "Source kind");
  const select = document.createElement("select");
  for (const name of ["previous-papers", "practice-papers", "syllabus", "books", "answer-keys", "notes"]) {
    const option = el("option", name); option.value = name; select.append(option);
  }
  kind.append(select);
  section.append(kind, el("div", "Drop PDF files here or choose PDFs", "drop"));
  const rows = [
    ["paper-2025-set-a.pdf", "Uploading", "42%", "warn"],
    ["practice-set-b.pdf", "Processing", "Indexing pages", "warn"],
    ["syllabus.pdf", "Ready", "Page count: 18", "ready"],
    ["duplicate.pdf", "Duplicate", "Already at destination", "ready"],
    ["damaged.pdf", "Failed", "PDF could not be opened", "danger"],
  ];
  for (const [name, state, detail, tone] of rows) {
    const row = el("div", null, "source-row");
    row.append(el("strong", name), el("span", detail), el("span", state, `badge badge-${tone}`));
    if (state === "Failed") {
      const retry = el("button", "Retry", "btn");
      retry.addEventListener("click", () => { retry.textContent = "Retry queued"; retry.disabled = true; });
      row.append(retry);
    }
    section.append(row);
  }
  section.append(el("p", "Figure preparation and verification remain terminal-only: `vlp sources crop`, `vlp sources figures list`, `vlp sources figures preview`."));
  return [section];
}

function topics() {
  const section = panel("Bulk topic entry", "One topic per line. IDs are editable before submit.");
  const textarea = el("textarea");
  textarea.value = "Fractions: parts of a whole\nDecimals: tenths and hundredths\nWord problems with units";
  section.append(el("label", "Topics", textarea));
  const rows = el("div");
  for (const [number, topic, id] of [[1, "Fractions: parts of a whole", "lesson-01"], [2, "Decimals: tenths and hundredths", "lesson-02"], [3, "Word problems with units", "lesson-03"]]) {
    const row = el("div", null, "topic-row");
    row.append(el("span", String(number)), el("span", topic), el("input"));
    row.lastElementChild.value = id;
    row.lastElementChild.setAttribute("aria-label", `Episode ID for ${topic}`);
    rows.append(row);
  }
  section.append(rows, el("p", "3 episodes will be created."));
  const add = el("button", "Preview and add episodes", "btn btn-primary");
  add.addEventListener("click", () => { add.textContent = "3 episodes ready"; });
  section.append(add);
  return [section];
}

function queue() {
  const section = panel("Production queue", "Recorded state and derived next actions.");
  section.append(el("p", "Paid providers may incur cost. Web research sends topic text to search services only with opt-in.", "rights"));
  const episodes = [
    ["lesson-01", "Fractions", "Preview only", "Silent preview complete", "Needs approval", "vlp signoff lesson-01 --by NAME"],
    ["lesson-02", "Decimals", "Processing", "Script 60%", "In progress", "Wait for lesson generation"],
    ["lesson-03", "Word problems", "Ready", "Lesson draft", "Needs review", "vlp review msce-class4-paper1 lesson-03"],
  ];
  for (const [id, topic, source, lesson, status, action] of episodes) {
    const row = el("div", null, "queue-row");
    row.append(el("strong", id), el("span", `${topic}\n${source}\n${lesson}`), el("span", status, "badge badge-warn"), el("code", action));
    section.append(row);
  }
  const progress = el("div", null, "progress");
  progress.append(el("span"));
  progress.firstElementChild.style.width = "60%";
  section.append(el("h3", "Generation progress"), progress);
  const controls = el("div", null, "actions");
  const prepare = el("button", "Prepare lesson", "btn btn-primary");
  const provider = document.createElement("select");
  for (const name of ["template (local)", "manual draft", "hybrid"]) {
    const option = el("option", name); provider.append(option);
  }
  const research = document.createElement("input");
  research.type = "checkbox";
  const researchLabel = el("label", "Allow web research");
  researchLabel.append(research);
  controls.append(prepare, provider);
  section.append(controls, researchLabel);
  return [section];
}

function review() {
  const section = panel("Review, render, QA and approval", "Human approval actions remain in the terminal.");
  const state = el("div", null, "queue-row");
  state.append(el("strong", "lesson-01"), el("span", "QA passed\nSilent preview"), el("span", "Needs approval", "badge badge-warn"), el("code", "vlp signoff msce-class4-paper1 lesson-01 --by NAME"));
  section.append(state);
  section.append(el("p", "After signoff: `vlp approve msce-class4-paper1 lesson-01 --by NAME`."));
  section.append(el("p", "Preview only — this render is not eligible for publishing.", "rights"));
  section.append(el("button", "Open review.md", "btn"));
  section.append(el("button", "Open contact sheet", "btn"));
  return [section];
}

let publishEnabled = false;
let publishState = "disabled";

function publish() {
  const section = panel("Publish approved videos", "Dashboard publishing is off by default.");
  const toggle = el("button", publishEnabled ? "Disable publishing flag (sample)" : "Enable publishing flag (sample)", "btn");
  toggle.addEventListener("click", () => { publishEnabled = !publishEnabled; publishState = publishEnabled ? "ready" : "disabled"; showView("publish"); });
  section.append(toggle);

  if (!publishEnabled) {
    section.append(el("p", "Publishing is disabled. Start the server with `vlp autopilot dashboard --enable-publish`; default remains off.", "rights"));
  } else if (publishState === "confirm") {
    section.append(el("p", "Confirm exact upload: 2 eligible, 1 ineligible."));
    section.append(el("label", "Channel"), el("span", "Class 4 Learning"));
    section.append(el("p", "Privacy: unlisted · Made for kids: yes · Quota: 6/10 remaining"));
    const phrase = el("input"); phrase.placeholder = "UPLOAD 2 VIDEOS";
    section.append(el("label", "Type UPLOAD 2 VIDEOS", phrase));
    const start = el("button", "Start upload", "btn btn-primary");
    start.addEventListener("click", () => { publishState = "ready"; showView("publish"); });
    section.append(start);
  } else {
    const list = el("div", null, "publish-list");
    const eligible = el("div", null, "panel");
    eligible.append(el("h3", "Eligible (2)"), el("p", "lesson-04"), el("p", "lesson-05"));
    const ineligible = el("div", null, "panel");
    ineligible.append(el("h3", "Ineligible (1)"), el("p", "lesson-06 — preview-only render"));
    list.append(eligible, ineligible);
    section.append(el("p", "Channel: Class 4 Learning · Privacy: unlisted · Made for kids: yes · Quota: 6 remaining"));
    section.append(el("p", "Rights reminder: textbook reuse terms are the user's responsibility.", "rights"));
    section.append(list);
    const preview = el("button", "Preview upload metadata", "btn");
    const confirm = el("button", "Continue to confirmation", "btn btn-primary");
    confirm.addEventListener("click", () => { publishState = "confirm"; showView("publish"); });
    const actions = el("div", null, "actions");
    actions.append(preview, confirm);
    section.append(actions);
  }
  return [section];
}

function showView(name) {
  document.querySelectorAll(".tab").forEach(tab => tab.classList.toggle("active", tab.dataset.view === name));
  content.replaceChildren();
  let nodes;
  if (name === "setup") nodes = setup();
  if (name === "sources") nodes = sources();
  if (name === "topics") nodes = topics();
  if (name === "queue") nodes = queue();
  if (name === "review") nodes = review();
  if (name === "publish") nodes = publish();
  content.append(...nodes);
  content.focus();
}

document.querySelectorAll(".tab").forEach(tab => {
  tab.addEventListener("click", () => {
    if (tab.dataset.view === "publish") publishState = publishEnabled ? "ready" : "disabled";
    showView(tab.dataset.view);
  });
});
document.querySelector("#refresh").addEventListener("click", () => {
  const active = document.querySelector(".tab.active");
  showView(active.dataset.view);
});

const initial = location.hash.replace("#", "");
if (initial === "publish-ready") {
  publishEnabled = true;
  publishState = "ready";
  showView("publish");
} else if (initial === "publish-confirm") {
  publishEnabled = true;
  publishState = "confirm";
  showView("publish");
} else if (initial === "publish-disabled") {
  publishEnabled = false;
  publishState = "disabled";
  showView("publish");
} else if (["setup", "sources", "topics", "queue", "review"].includes(initial)) {
  showView(initial);
} else {
  showView("setup");
}
