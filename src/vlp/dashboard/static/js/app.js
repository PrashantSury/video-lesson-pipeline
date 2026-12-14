import { initTheme } from "./theme.js";

const titles = {
  board: "Pipeline Board",
  chunks: "Chunks QA",
  approval: "Approval Gate",
  quota: "YouTube Quota",
  health: "Health & Doctor",
};

const STAGES = ["planned", "scripted", "reviewed", "rendered", "qa_passed", "approved", "uploaded"];

function stagePill(state, stage) {
  if (!state) return "—";
  const reached = STAGES.indexOf(state) >= STAGES.indexOf(stage);
  if (reached) return `<span class="pill pill-success">✓</span>`;
  return "—";
}

function escapeHtml(value) {
  const span = document.createElement("span");
  span.textContent = String(value);
  return span.innerHTML;
}

function renderBoard(container, data) {
  const episodes = data?.episodes || [];
  const stats = {
    total: episodes.length,
    progress: episodes.filter(e => !["qa_passed","approved","uploaded"].includes(e.state)).length,
    ready: episodes.filter(e => e.state === "qa_passed").length,
    approved: episodes.filter(e => e.state === "approved").length,
    uploaded: episodes.filter(e => e.state === "uploaded").length,
  };

  container.innerHTML = `
    <div class="board-view">
      <div class="stats-strip">
        <div class="stat-card"><div class="stat-label">Total</div><div class="stat-value">${stats.total}</div></div>
        <div class="stat-card"><div class="stat-label">In Progress</div><div class="stat-value">${stats.progress}</div></div>
        <div class="stat-card"><div class="stat-label">Ready</div><div class="stat-value">${stats.ready}</div></div>
        <div class="stat-card"><div class="stat-label">Approved</div><div class="stat-value">${stats.approved}</div></div>
        <div class="stat-card"><div class="stat-label">Uploaded</div><div class="stat-value">${stats.uploaded}</div></div>
      </div>
      <div class="table-wrapper">
        <table class="dense-table">
          <thead>
            <tr>
              <th>Episode</th><th>Title</th>
              <th class="col-stage">Planned</th><th class="col-stage">Scripted</th>
              <th class="col-stage">Reviewed</th><th class="col-stage">Rendered</th>
              <th class="col-stage">QA</th><th class="col-stage">Approved</th>
              <th class="col-stage">Uploaded</th><th>Hash</th><th>Video</th>
            </tr>
          </thead>
          <tbody id="episode-tbody"></tbody>
        </table>
      </div>
    </div>`;

  const tbody = document.getElementById("episode-tbody");
  if (!episodes.length) {
    tbody.innerHTML = `<tr><td colspan="11" class="placeholder">No episodes found. Run <code>vlp plan</code> first.</td></tr>`;
    return;
  }

  tbody.innerHTML = episodes.map(ep => `
    <tr>
      <td class="mono">${escapeHtml(ep.id)}<br><small>${escapeHtml(ep.series || "")}</small></td>
      <td>${escapeHtml(ep.topic || ep.id)} <span class="lang-badge">${escapeHtml(ep.language || "en")}</span></td>
      <td>${stagePill(ep.state, "planned")}</td>
      <td>${stagePill(ep.state, "scripted")}</td>
      <td>${stagePill(ep.state, "reviewed")}${ep.open_review ? ` <span class="pill pill-warning">${Number(ep.open_review)}</span>` : ""}</td>
      <td>${stagePill(ep.state, "rendered")}</td>
      <td>${stagePill(ep.state, "qa_passed")}</td>
      <td>${stagePill(ep.state, "approved")}</td>
      <td>${stagePill(ep.state, "uploaded")}</td>
      <td class="mono">${ep.hash ? escapeHtml(String(ep.hash).slice(0,8)) + "…" : "—"}${ep.drift ? ' <span class="drift">drift</span>' : ""}</td>
      <td>${ep.preview ? '<button class="btn preview">Preview</button>' : "—"}</td>
    </tr>`).join("");
  episodes.forEach((ep, i) => {
    tbody.rows[i].querySelector(".preview")?.addEventListener("click", () => {
      selectedMedia = mediaKey(ep);
      switchView("approval");
    });
  });
}

const samples = [
  { title: "Equal parts", narration: "Divide a whole into four equal parts.", flag: "None" },
  { title: "One quarter", narration: "Shade one of the four parts.", flag: "Check highlight" },
  { title: "Two quarters", narration: "Two quarters make one half.", flag: "Check timing" },
];

function renderChunks(container) {
  container.innerHTML = `
    <div class="chunks-view">
      <section><h3>Contact Sheet</h3>
        <div id="contact-grid">${samples.map((slide, i) => `
          <button class="stat-card slide" aria-pressed="false">
            Slide ${i+1}<strong>${slide.title}</strong>
          </button>`).join("")}</div>
      </section>
      <aside class="inspector">
        <h3>Slide Inspector</h3>
        <h4 id="slide-title"></h4>
        <p id="narration"></p><p id="flags"></p>
        <label for="override">Theme override (preview only)</label>
        <select class="select" id="override">
          <option>chai_hybrid</option><option>masterji</option>
          <option>chalkboard</option><option>whiteboard</option>
        </select>
      </aside>
    </div>`;
  const buttons = container.querySelectorAll(".slide");
  const override = container.querySelector("#override");
  let selected = 0;
  function inspect(i) {
    selected = i;
    buttons.forEach((button, j) => button.setAttribute("aria-pressed", String(i === j)));
    const slide = samples[i];
    container.querySelector("#slide-title").textContent = slide.title;
    container.querySelector("#narration").textContent = slide.narration;
    container.querySelector("#flags").textContent = "Flags: " + slide.flag;
    override.value = slide.theme || "chai_hybrid";
  }
  buttons.forEach((button, i) => button.addEventListener("click", () => inspect(i)));
  override.addEventListener("change", () => {
    samples[selected].theme = override.value;
    buttons[selected].dataset.preview = override.value;
  });
  samples.forEach((slide, i) => buttons[i].dataset.preview = slide.theme || "chai_hybrid");
  inspect(0);
}

let selectedMedia = "";
const mediaKey = ep => [ep.series, ep.id].map(encodeURIComponent).join("/");

function releasePlayer(container) {
  const video = container.querySelector("video");
  if (!video) return;
  video.pause();
  video.removeAttribute("src");
  video.load();
  video.remove();
}

function clockTime(seconds) {
  if (!Number.isFinite(seconds)) return "--:--";
  const minutes = Math.floor(seconds / 60);
  return minutes + ":" + String(Math.floor(seconds % 60)).padStart(2, "0");
}

async function loadQA(panel, key, drift) {
  panel.textContent = "Loading recorded checks…";
  try {
    const response = await fetch("/api/qa/" + key);
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (!panel.isConnected) return;
    const labels = {
      missing: "QA report missing",
      invalid: "QA report unreadable or inconsistent",
      stale: "Previous report · run QA again",
      failed: "Recorded QA failed",
      recorded: "Recorded QA passed",
    };
    const status = drift ? "stale" : data.status;
    const tone = status === "recorded" ? "success" : status === "failed" ? "danger" : "warning";
    const failed = data.checks.filter(check => !check.passed).length;
    const group = (title, entries) => entries.length ? `
      <details open><summary>${title} (${entries.length})</summary>
        <ul>${entries.map(entry => `<li>${escapeHtml(entry)}</li>`).join("")}</ul>
      </details>` : "";
    const layout = typeof data.layout === "string" ? escapeHtml(data.layout) :
      Object.entries(data.layout).map(([name, value]) =>
        `${escapeHtml(name.replaceAll("_", " "))}: ${escapeHtml(value === null ? "unknown" : value || "none")}`
      ).join("<br>");
    panel.innerHTML = `
      <span class="pill pill-${tone}">${labels[status]}</span>
      ${group("Human review", data.review)}
      ${group("Warnings", data.warnings)}
      ${data.checks.length ? `<details ${failed ? "open" : ""}>
        <summary>Recorded checks · ${data.checks.length - failed}/${data.checks.length} passed</summary>
        ${data.checks.map(check => `<div class="check-row">
          <div>${escapeHtml(check.name.replaceAll("_", " "))}
            <small>${escapeHtml(check.value)}</small></div>
          <span class="pill pill-${check.passed ? "success" : "danger"}">${check.passed ? "PASS" : "FAIL"}</span>
        </div>`).join("")}
      </details>` : ""}
      <details><summary>Layout</summary>${layout}</details>
      <p>Saved results only. Refresh reads the files again without running QA.</p>`;
  } catch {
    if (panel.isConnected) panel.textContent = "QA unavailable. Refresh to retry.";
  }
}

function renderApproval(container, data) {
  const episodes = data.episodes.filter(ep => ep.preview);
  if (data.demo || !episodes.length) {
    container.textContent = data.demo ? "Preview service unavailable. Refresh to retry." :
      "No rendered videos available. Check the episode output and refresh.";
    return;
  }
  container.innerHTML = `
    <div class="approval-view">
      <section class="review-media">
        <label for="media-select">Rendered episode</label>
        <select class="select" id="media-select"></select>
        <h3 id="media-heading"></h3>
        <div class="stat-card output-preview"></div>
        <div class="media-tools">
          <span class="mono" id="media-time"></span>
          <a target="_blank" rel="noopener noreferrer">Open video in new tab</a>
        </div>
        <p role="status" id="media-message"></p>
      </section>
      <aside>
        <section class="stat-card">
          <strong>QA checklist</strong>
          <p id="media-state"></p>
          <div id="qa-results" aria-live="polite"></div>
        </section>
        <section class="stat-card">
          <strong>Signoff &amp; approval</strong>
          <p>Only a person can sign off and then approve an episode in the terminal.</p>
          <button class="btn" disabled>Signoff</button>
          <button class="btn" disabled>Approve (after signoff)</button>
        </section>
      </aside>
    </div>`;
  const select = container.querySelector("#media-select");
  for (const ep of episodes) {
    select.add(new Option(`${ep.series} / ${ep.id} · ${ep.topic}`, mediaKey(ep)));
  }
  if (selectedMedia && !episodes.some(ep => mediaKey(ep) === selectedMedia)) {
    select.add(new Option("Previous video unavailable — choose an episode", ""), 0);
    select.value = "";
  } else if (selectedMedia) {
    select.value = selectedMedia;
  }
  function showEpisode() {
    releasePlayer(container);
    selectedMedia = select.value;
    const ep = episodes.find(item => mediaKey(item) === selectedMedia);
    const panel = document.createElement("div");
    container.querySelector("#qa-results").replaceChildren(panel);
    const message = container.querySelector("#media-message");
    const link = container.querySelector(".media-tools a");
    const time = container.querySelector("#media-time");
    link.hidden = !ep;
    time.textContent = "";
    container.querySelector("#media-heading").textContent = ep ? ep.topic : "";
    container.querySelector("#media-state").textContent = ep ?
      `Recorded state: ${ep.state}. Open review items: ${ep.open_review}.${ep.drift ? " Lesson changed since scripting." : ""}` : "";
    if (!ep) {
      message.textContent = "Choose an available episode.";
      return;
    }
    loadQA(panel, selectedMedia, ep.drift);
    const base = "/api/preview/" + selectedMedia + "/";
    const video = document.createElement("video");
    video.controls = true;
    video.playsInline = true;
    video.preload = "metadata";
    video.setAttribute("aria-label", ep.topic);
    if (ep.poster) video.poster = base + encodeURIComponent(ep.poster);
    message.textContent = "Loading video metadata…";
    const update = () => {
      if (video.isConnected) time.textContent = clockTime(video.currentTime) + " / " + clockTime(video.duration);
    };
    video.addEventListener("timeupdate", update);
    video.addEventListener("loadedmetadata", () => {
      if (!video.isConnected) return;
      message.textContent = "";
      update();
    });
    video.addEventListener("error", () => {
      if (video.isConnected) message.textContent = "Video missing or unsupported. Check final.mp4 and refresh.";
    });
    container.querySelector(".output-preview").append(video);
    link.href = base + "final.mp4";
    video.src = link.href;
  }
  select.addEventListener("change", showEpisode);
  showEpisode();
}

function renderQuota(container) {
  const limit = 6;
  const used = 2;
  container.innerHTML = `
    <section class="quota-view">
      <h3>Sample daily upload quota</h3>
      <div class="stats-strip">
        <div class="stat-card"><div class="stat-label">Daily limit</div><div class="stat-value">${limit}</div></div>
        <div class="stat-card"><div class="stat-label">Used today</div><div class="stat-value">${used}</div></div>
        <div class="stat-card"><div class="stat-label">Remaining</div><div class="stat-value">${limit - used}</div></div>
      </div>
      <progress aria-label="Sample uploads used" max="${limit}" value="${used}">${used} / ${limit}</progress>
      <h3>Sample upload queue</h3>
      <div class="table-wrapper">
        <table class="dense-table">
          <thead>
            <tr><th>Episode</th><th>Title</th><th>Status</th><th>made_for_kids</th><th>Scheduled</th></tr>
          </thead>
          <tbody>
            <tr><td class="mono">ex01</td><td>Fractions Basics</td><td><span class="pill pill-info">Queued</span></td><td>Yes</td><td>—</td></tr>
            <tr><td class="mono">ex03</td><td>Pythagoras Theorem</td><td><span class="pill pill-success">Uploaded</span></td><td>Yes</td><td>Today</td></tr>
          </tbody>
        </table>
      </div>
      <p>These examples do not reflect your channel usage or schedule uploads.</p>
    </section>`;
}

function renderHealth(container, checks) {
  function tone(status) {
    if (["Found", "Installed", "Readable", "Active"].includes(status)) return "success";
    if (["Missing", "Unavailable", "Stale"].includes(status)) return "danger";
    return "info";
  }
  container.innerHTML = `
    <section class="health-view">
      <h3>System health</h3>
      <div class="stats-strip">${checks.map(check => `
        <div class="stat-card">
          <div class="stat-label">${escapeHtml(check.name)}</div>
          <span class="pill pill-${tone(check.status)}">${escapeHtml(check.status)}</span>
        </div>`).join("")}
      </div>
      <div class="table-wrapper">
        <table class="dense-table">
          <thead><tr><th>Component</th><th>Status</th><th>Detail</th></tr></thead>
          <tbody>${checks.map(check => `
            <tr><th scope="row">${escapeHtml(check.name)}</th>
              <td><span class="pill pill-${tone(check.status)}">${escapeHtml(check.status)}</span></td>
              <td>${escapeHtml(check.note)}</td></tr>`).join("")}</tbody>
        </table>
      </div>
      <p>Refresh to check again. Run <code>vlp doctor</code> for full diagnostics.</p>
    </section>`;
}

async function loadSnapshot() {
  try {
    const res = await fetch("/api/snapshot");
    if (!res.ok) throw new Error("no snapshot endpoint yet");
    const data = await res.json();
    if (!Array.isArray(data?.episodes)) throw new Error("Invalid snapshot");
    return data;
  } catch {
    // Phase 2 fallback demo data when backend is not wired
    return {
      demo: true, episodes: [
        { id: "ex01", topic: "Fractions Basics", language: "en", state: "reviewed", open_review: 2, hash: "a1b2c3d4", drift: true },
        { id: "ex02", topic: "Quadratic Equations", language: "mr", state: "scripted", open_review: 0, hash: null },
        { id: "ex03", topic: "Pythagoras Theorem", language: "en", state: "qa_passed", open_review: 0, hash: "e5f6g7h8" },
      ]
    };
  }
}

let currentView;
let revision = 0;
async function switchView(view) {
  currentView = view;
  const request = ++revision;
  const status = document.querySelector(".demo-label");
  const filter = document.getElementById("series-filter");
  filter.hidden = view !== "board";
  status.classList.remove("live-indicator");
  status.textContent = "";
  document.querySelectorAll(".nav-item").forEach(el => el.classList.remove("active"));
  document.querySelector(`[data-view="${view}"]`)?.classList.add("active");
  document.getElementById("view-title").textContent = titles[view] || view;
  const container = document.getElementById("view-container");

  releasePlayer(container);
  if (view === "board" || view === "approval") {
    status.textContent = "Loading...";
    container.replaceChildren();
    const data = await loadSnapshot();
    if (request !== revision) return;
    status.textContent = data.demo ? "API unavailable - sample data" :
      data.skipped_series ? `Local data - ${data.skipped_series} series unavailable` : "Local snapshot";
    if (!data.demo) status.classList.add("live-indicator");
    if (view === "approval") {
      if (data.demo) status.textContent = "Unavailable";
      renderApproval(container, data);
      return;
    }
    const previous = filter.value;
    const keys = new Set(data.episodes.map(ep => ep.series).filter(Boolean));
    filter.replaceChildren(new Option("All series", ""));
    for (const key of keys) filter.add(new Option(key, key));
    if (keys.has(previous)) filter.value = previous;
    filter.onchange = () => renderBoard(container, {
      episodes: data.episodes.filter(ep => !filter.value || ep.series === filter.value)
    });
    filter.onchange();
  } else if (view === "chunks") {
    status.textContent = "Sample slides";
    renderChunks(container);
  } else if (view === "quota") {
    status.textContent = "Sample data";
    renderQuota(container);
  } else if (view === "health") {
    container.replaceChildren();
    status.textContent = "Checking...";
    try {
      const response = await fetch("/api/health");
      if (!response.ok) throw new Error();
      const checks = await response.json();
      if (request !== revision) return;
      renderHealth(container, checks);
      status.textContent = "Checked " + new Date().toLocaleTimeString();
      status.classList.add("live-indicator");
    } catch {
      if (request !== revision) return;
      status.textContent = "Unavailable";
      container.textContent = "Local checks failed. Refresh or run vlp doctor.";
    }
  } else {
    container.innerHTML = `<p class="placeholder">${titles[view]} — coming in a later phase</p>`;
  }
}

function init() {
  initTheme();
  document.querySelectorAll(".nav-item").forEach(a => {
    a.addEventListener("click", e => { e.preventDefault(); switchView(a.dataset.view); });
  });
  document.getElementById("refresh-btn").addEventListener("click", () => switchView(currentView));
  switchView("board");
}
document.addEventListener("DOMContentLoaded", init);
