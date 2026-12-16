const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};

const content = document.querySelector("#content");

function labelled(text, control) {
  const label = el("label", text);
  label.append(control);
  return label;
}

function commandLine(command) {
  const wrap = el("span", null, "command");
  wrap.append(el("code", command));
  const copy = el("button", "Copy", "btn btn-copy");
  copy.setAttribute("aria-label", `Copy command: ${command}`);
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(command);
      copy.textContent = "Copied";
    } catch {
      copy.textContent = "Select and copy";
    }
  });
  wrap.append(copy);
  return wrap;
}

function panel(title, subtitle) {
  const section = el("section", null, "panel");
  section.append(el("h2", title));
  if (subtitle) section.append(el("p", subtitle));
  return section;
}

function setup() {
  const section = el("section", null, "grid");
  const bulk = el("button", null, "btn mode-card selected");
  bulk.setAttribute("aria-pressed", "true");
  bulk.append(el("h2", "Bulk videos"), el("p", "Create several episodes from a paper or topic list."));
  const single = el("button", null, "btn mode-card");
  single.setAttribute("aria-pressed", "false");
  single.append(el("h2", "Single video"), el("p", "Create one episode in an existing series."));
  bulk.addEventListener("click", () => {
    bulk.classList.add("selected"); single.classList.remove("selected");
    bulk.setAttribute("aria-pressed", "true"); single.setAttribute("aria-pressed", "false");
    mode = "bulk";
  });
  single.addEventListener("click", () => {
    single.classList.add("selected"); bulk.classList.remove("selected");
    single.setAttribute("aria-pressed", "true"); bulk.setAttribute("aria-pressed", "false");
    mode = "single";
  });
  bulk.classList.toggle("selected", mode === "bulk"); single.classList.toggle("selected", mode === "single");
  bulk.setAttribute("aria-pressed", String(mode === "bulk")); single.setAttribute("aria-pressed", String(mode === "single"));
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
  const picker = el("input");
  picker.type = "file"; picker.accept = "application/pdf,.pdf"; picker.multiple = true;
  const drop = el("div", null, "drop");
  drop.append(labelled("Drop PDF files here or choose PDFs", picker));
  section.append(kind, drop);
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
  const figures = el("p", "Figure preparation and verification remain terminal-only:");
  ["vlp sources crop", "vlp sources figures list", "vlp sources figures preview"].forEach((c, i) => figures.append(i ? ", " : " ", el("code", c)));
  section.append(figures);
  return [section];
}

function topics() {
  const single = mode === "single";
  const section = single
    ? panel("Single topic entry", "One topic, one video, in the selected series. The ID is editable before submit.")
    : panel("Bulk topic entry", "One topic per line. IDs are editable before submit.");
  const all = [[1, "Fractions: parts of a whole", "lesson-01"], [2, "Decimals: tenths and hundredths", "lesson-02"], [3, "Word problems with units", "lesson-03"]];
  const chosen = single ? all.slice(0, 1) : all;
  let input;
  if (single) {
    input = el("input");
    input.value = chosen[0][1];
    section.append(labelled("Topic", input));
    const audience = el("input");
    audience.value = "Class 4";
    section.append(labelled("Audience (optional)", audience));
  } else {
    input = el("textarea");
    input.value = all.map(row => row[1]).join("\n");
    section.append(labelled("Topics", input));
  }
  const rows = el("div");
  for (const [number, topic, id] of chosen) {
    const row = el("div", null, "topic-row");
    row.append(el("span", String(number)), el("span", topic), el("input"));
    row.lastElementChild.value = id;
    row.lastElementChild.setAttribute("aria-label", `Episode ID for ${topic}`);
    rows.append(row);
  }
  const count = `${chosen.length} episode${chosen.length === 1 ? "" : "s"}`;
  section.append(rows, el("p", `${count} will be created.`));
  const add = el("button", single ? "Preview and add episode" : "Preview and add episodes", "btn btn-primary");
  add.addEventListener("click", () => { add.textContent = `${count} ready`; });
  section.append(add);
  return [section];
}

function queue() {
  const section = panel("Production queue", "Recorded state and derived next actions.");
  section.append(el("p", "Paid providers may incur cost. Web research sends topic text to search services only with opt-in.", "rights"));
  const episodes = [
    ["lesson-01", "Fractions", "Preview only", "Silent preview complete", "Needs approval", "vlp signoff --series msce-class4-paper1 lesson-01 --by NAME"],
    ["lesson-02", "Decimals", "Processing", "Script 60%", "In progress", null, "Wait for lesson generation"],
    ["lesson-03", "Word problems", "Ready", "Lesson draft", "Needs review", "vlp review --series msce-class4-paper1 lesson-03"],
  ];
  for (const [id, topic, source, lesson, status, action, note] of episodes) {
    const row = el("div", null, "queue-row");
    const details = el("span", null, "lines");
    details.append(el("span", topic), el("span", `Sources: ${source}`), el("span", lesson));
    row.append(el("strong", id), details, el("span", status, "badge badge-warn"), action ? commandLine(action) : el("span", note));
    section.append(row);
  }
  const progress = el("div", null, "progress");
  progress.append(el("span"));
  progress.firstElementChild.style.width = "60%";
  section.append(el("h3", "Generation progress"), progress);
  section.append(el("p", "Prepare lesson writes lesson JSON for the selected episodes. A manual draft still needs your content."));
  const controls = el("div", null, "actions");
  const prepare = el("button", "Prepare lesson", "btn btn-primary");
  const provider = document.createElement("select");
  for (const name of ["template (local)", "manual draft", "hybrid"]) {
    const option = el("option", name); provider.append(option);
  }
  const research = document.createElement("input");
  research.type = "checkbox";
  const researchLabel = labelled("Allow web research (off by default)", research);
  researchLabel.className = "check";
  controls.append(prepare, provider);
  section.append(controls, researchLabel);
  return [section];
}

function review() {
  const section = panel("Review, render, QA and approval", "Human approval actions remain in the terminal.");
  const state = el("div", null, "queue-row");
  const reviewDetails = el("span", null, "lines");
  reviewDetails.append(el("span", "QA passed"), el("span", "Silent preview"));
  state.append(el("strong", "lesson-01"), reviewDetails, el("span", "Needs approval", "badge badge-warn"), commandLine("vlp signoff --series msce-class4-paper1 lesson-01 --by NAME"));
  section.append(state);
  const approve = el("p", "After signoff, run in the terminal: ");
  approve.append(commandLine("vlp approve --series msce-class4-paper1 lesson-01 --by NAME"));
  section.append(approve);
  section.append(el("p", "Preview only — this render is not eligible for publishing.", "rights"));
  section.append(el("button", "Open review.md", "btn"));
  section.append(el("button", "Open contact sheet", "btn"));
  return [section];
}

let mode = "bulk";
let publishEnabled = false;
let publishState = "disabled";

function publish() {
  const section = panel("Publish approved videos", "Dashboard publishing is off by default.");
  const toggle = el("button", publishEnabled ? "Disable publishing flag (sample)" : "Enable publishing flag (sample)", "btn");
  toggle.addEventListener("click", () => { publishEnabled = !publishEnabled; publishState = publishEnabled ? "ready" : "disabled"; showView("publish"); });
  section.append(toggle);

  if (!publishEnabled) {
    const off = el("p", "Publishing is disabled. Start the server with ", "rights");
    off.append(el("code", "vlp autopilot dashboard --enable-publish"), "; default remains off.");
    section.append(off);
  } else if (publishState === "confirm") {
    section.append(el("p", "Confirm exact upload: 2 eligible (lesson-04, lesson-05), 1 ineligible."));
    section.append(el("span", "Channel: Class 4 Learning"));
    section.append(el("p", "Privacy: unlisted · Made for kids: yes · Quota: 6/10 remaining"));
    const phrase = el("input"); phrase.placeholder = "UPLOAD 2 VIDEOS";
    section.append(labelled("Type UPLOAD 2 VIDEOS", phrase));
    const start = el("button", "Start upload (sample, nothing is uploaded)", "btn btn-primary");
    const result = el("p", "", "rights hidden");
    result.setAttribute("role", "status");
    start.addEventListener("click", () => {
      result.classList.remove("hidden");
      result.textContent = phrase.value.trim() === "UPLOAD 2 VIDEOS"
        ? "Sample only: the phrase matched. The real dashboard would start the upload here."
        : "Type UPLOAD 2 VIDEOS exactly to confirm.";
    });
    section.append(start, result);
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
  content.focus({ preventScroll: true });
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
