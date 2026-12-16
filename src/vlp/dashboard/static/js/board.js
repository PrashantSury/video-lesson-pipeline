import { showDetails } from "./views.js";
import { mediaKey, save, saved } from "./navigation.js";

const stages = ["planned", "scripted", "reviewed", "rendered", "qa_passed", "approved", "uploaded"];
const names = ["Planned", "Scripted", "Reviewed", "Rendered", "QA passed", "Approved", "Uploaded"];
const columns = { id: "Episode", topic: "Title", state: "Stage", open_review: "Review", hash: "Hash" };
const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });

export function boardPage(episodes, prefs) {
  const query = prefs.query.trim().toLocaleLowerCase();
  const rows = episodes.filter(ep =>
    (!prefs.series || ep.series === prefs.series) &&
    (!prefs.stage || ep.state === prefs.stage) &&
    (!query || [ep.id, ep.topic, ep.series, ep.language].some(v => String(v ?? "").toLocaleLowerCase().includes(query))));
  const field = prefs.sort;
  const order = prefs.desc ? -1 : 1;
  const value = ep => field === "state" ? stages.indexOf(ep.state) : ep[field] ?? "";
  rows.sort((a, b) => {
    const primary = collator.compare(String(value(a)), String(value(b)));
    if (primary) return order * primary;
    return collator.compare(a.series + "/" + a.id, b.series + "/" + b.id);
  });
  const pages = Math.max(1, Math.ceil(rows.length / prefs.size));
  const page = Math.max(1, Math.min(prefs.page, pages));
  const start = (page - 1) * prefs.size;
  return { total: rows.length, pages, page, start, items: rows.slice(start, start + prefs.size),
    counts: ["qa_passed", "approved", "uploaded"].map(state => rows.filter(e => e.state === state).length) };
}

export function renderBoard(container, episodes, navigate) {
  const p = {
    series: saved("series"), query: saved("query"), stage: saved("stage"),
    sort: saved("sort", "id"), desc: saved("desc") === "true",
    size: Number(saved("size", "25")), page: Number(saved("page", "1")),
    compact: saved("compact") === "true", hidden: new Set(saved("hidden").split(",").filter(Boolean))
  };
  if (!Object.hasOwn(columns, p.sort)) p.sort = "id";
  if (!stages.includes(p.stage)) p.stage = "";
  if (![10, 25, 50, 100].includes(p.size)) p.size = 25;
  if (!Number.isSafeInteger(p.page)) p.page = 1;
  const series = document.querySelector("#series-filter");
  series.replaceChildren(new Option("All series", ""));
  const keys = [...new Set(episodes.map(ep => ep.series))].sort(collator.compare);
  for (const key of keys) series.add(new Option(key, key));
  if (!keys.includes(p.series)) p.series = "";
  series.value = p.series;
  container.innerHTML = `
    <div class="board-view">
      <div class="stats-strip">${["Total", "In progress", "QA passed", "Approved", "Uploaded"].map(label =>
        `<div class="stat-card"><div class="stat-label">${label}</div><div class="stat-value"></div></div>`).join("")}</div>
      <div class="board-tools">
        <input id="search" class="select" type="search" aria-label="Search episodes" placeholder="Search title, ID, series or language" maxlength="160">
        <select id="stage" class="select" aria-label="Filter by stage"><option value="">All stages</option></select>
        <button class="btn" id="reset">Clear filters</button>
        <button class="btn" id="compact">Compact</button>
        <details id="columns"><summary class="btn">Columns</summary><div class="column-list"></div></details>
      </div>
      <div class="table-wrapper" tabindex="0" role="region" aria-label="Episode results, scroll for more columns">
        <table class="dense-table"><thead><tr></tr></thead><tbody></tbody></table>
      </div>
      <div class="pages">
        <span role="status" id="result-count"></span>
        <label>Rows <select class="select" id="page-size"></select></label>
        <button id="prev-page" class="btn">Previous</button><button id="next-page" class="btn">Next</button>
      </div>
    </div>`;
  const find = sel => container.querySelector(sel);
  const search = find("#search"), stage = find("#stage"), size = find("#page-size");
  const table = find("table"), body = find("tbody"), wrapper = find(".table-wrapper");
  stages.forEach((key, i) => stage.add(new Option(names[i], key)));
  [10, 25, 50, 100].forEach(n => size.add(new Option(n, n)));
  search.value = p.query;
  stage.value = p.stage;
  size.value = p.size;
  for (const [field, name] of Object.entries(columns)) {
    const th = document.createElement("th");
    th.scope = "col";
    th.dataset.field = field;
    const sort = document.createElement("button");
    sort.type = "button";
    sort.onclick = () => {
      p.desc = p.sort === field && !p.desc;
      p.sort = field;
      draw(true);
    };
    th.append(sort);
    find("thead tr").append(th);
    if (field === "id") continue;
    const label = document.createElement("label");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = !p.hidden.has(field);
    box.onchange = () => {
      if (box.checked) p.hidden.delete(field);
      else p.hidden.add(field);
      if (p.hidden.has(p.sort)) { p.sort = "id"; p.desc = false; }
      draw();
    };
    label.append(box, " " + name);
    find(".column-list").append(label);
  }
  const actions = document.createElement("th");
  actions.scope = "col";
  actions.textContent = "Actions";
  find("thead tr").append(actions);

  function draw(reset = false) {
    if (reset) p.page = 1;
    const result = boardPage(episodes, p);
    p.page = result.page;
    for (const [name, value] of Object.entries(p)) save(name, name === "hidden" ? [...value].join(",") : value);
    const counts = [result.total, result.total - result.counts.reduce((a, b) => a + b, 0), ...result.counts];
    container.querySelectorAll(".stat-value").forEach((node, i) => node.textContent = counts[i]);
    table.classList.toggle("compact", p.compact);
    find("#compact").setAttribute("aria-pressed", String(p.compact));
    for (const th of table.querySelectorAll("th[data-field]")) {
      const field = th.dataset.field, sorted = field === p.sort;
      th.hidden = field !== "id" && p.hidden.has(field);
      th.setAttribute("aria-sort", sorted ? (p.desc ? "descending" : "ascending") : "none");
      th.firstChild.textContent = columns[field] + (sorted ? (p.desc ? " ↓" : " ↑") : "");
    }
    body.replaceChildren();
    for (const ep of result.items) {
      const row = body.insertRow();
      const cell = field => {
        const td = row.insertCell();
        td.hidden = field !== "id" && p.hidden.has(field);
        return td;
      };
      const id = cell("id");
      id.className = "mono";
      const small = document.createElement("small");
      small.textContent = ep.series;
      id.append(ep.id, small);
      const title = cell("topic");
      const lang = document.createElement("span");
      lang.className = "lang-badge";
      lang.textContent = ep.language;
      title.append(ep.topic, lang);
      const phase = cell("state"), index = stages.indexOf(ep.state);
      const badge = document.createElement("span");
      const derived = ep.display_status || names[index] || ep.state;
      badge.className = "pill pill-" + (
        derived.startsWith("Approved") || derived === "Uploaded" ? "success" :
          derived === "Failed or action required" ? "danger" :
            derived.startsWith("Needs") || derived === "Sources processing" ? "warning" : "info"
      );
      badge.textContent = derived;
      phase.append(badge);
      const track = document.createElement("div");
      track.className = "stage-track";
      track.setAttribute("aria-hidden", "true");
      names.forEach((label, i) => {
        const dot = document.createElement("span");
        dot.title = label;
        if (i <= index) dot.className = "reached";
        track.append(dot);
      });
      phase.append(track);
      const review = cell("open_review");
      review.textContent = ep.open_review ? ep.open_review + " open" : "None";
      if (ep.open_review) review.className = "needs-review";
      const hash = cell("hash");
      hash.className = "mono";
      hash.textContent = ep.hash ? ep.hash.slice(0, 8) : "—";
      if (ep.drift) hash.append(Object.assign(document.createElement("strong"), {className:"drift", textContent:"drift"}));
      const tools = row.insertCell();
      const button = (text, action) => {
        const btn = document.createElement("button");
        btn.textContent = text;
        btn.className = "btn " + text.toLowerCase();
        btn.setAttribute("aria-label", text + " · " + ep.series + " / " + ep.id);
        btn.onclick = action;
        tools.append(btn);
      };
      button("Details", () => showDetails(ep, mediaKey(ep)));
      if (ep.preview) {
        button("Preview", () => navigate("approval", mediaKey(ep)));
        button("Chunks", () => navigate("chunks", mediaKey(ep)));
      }
    }
    if (!result.total) {
      const empty = body.insertRow().insertCell();
      empty.colSpan = 6;
      empty.className = "placeholder";
      empty.textContent = episodes.length ? "No matches. Try Clear filters." : "No recorded episodes. Open the lesson planner to get started.";
    }
    find("#result-count").textContent = result.total ?
      `${result.start + 1}–${result.start + result.items.length} of ${result.total} · Page ${p.page} of ${result.pages}` : "0 episodes";
    find("#prev-page").disabled = p.page === 1;
    find("#next-page").disabled = p.page === result.pages;
    wrapper.scrollTop = 0;
  }
  search.oninput = () => { p.query = search.value; draw(true); };
  stage.onchange = () => { p.stage = stage.value; draw(true); };
  series.onchange = () => { p.series = series.value; draw(true); };
  size.onchange = () => { p.size = Number(size.value); draw(true); };
  find("#compact").onclick = () => { p.compact = !p.compact; draw(); };
  find("#prev-page").onclick = () => { p.page--; draw(); };
  find("#next-page").onclick = () => { p.page++; draw(); };
  find("#reset").onclick = () => {
    search.value = stage.value = series.value = p.query = p.stage = p.series = "";
    draw(true);
    search.focus();
  };
  draw();
}
