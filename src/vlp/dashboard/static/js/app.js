import { showChunks, showDetails, showQuota } from "./views.js";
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
              <th class="col-stage">Uploaded</th><th>Hash</th><th>Actions</th>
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
      <td><button class="btn details" title="Inspect episode history and files">Details</button> ${ep.preview ? '<button class="btn preview" title="Review video and QA results">Preview</button>' : "—"}</td>
    </tr>`).join("");
  episodes.forEach((ep, i) => {
    tbody.rows[i].querySelector(".details").onclick = () => showDetails(ep, mediaKey(ep));
    tbody.rows[i].querySelector(".preview")?.addEventListener("click", () => {
      selectedMedia = mediaKey(ep);
      switchView("approval");
    });
  });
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
  if (!episodes.length) {
    container.textContent =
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

function renderHealth(container, checks) {
  function tone(status) {
    if (["Found", "Installed", "Readable", "Active", "Valid", "Available"].includes(status)) return "success";
    if (["Missing", "Unavailable", "Stale", "Low", "Check config"].includes(status)) return "danger";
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
    return null;
  }
}

function viewMessage(container, message, error = false) {
  const box = document.createElement("div");
  box.className = "stat-card view-message";
  box.setAttribute("role", error ? "alert" : "status");
  box.textContent = message;
  if (error) {
    const retry = document.createElement("button");
    retry.className = "btn";
    retry.textContent = "Retry";
    retry.onclick = () => switchView(currentView);
    box.append(retry);
  }
  container.replaceChildren(box);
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
  document.querySelectorAll(".nav-item").forEach(el => {
    const active = el.dataset.view === view;
    el.classList.toggle("active", active);
    if (active) el.setAttribute("aria-current", "page");
    else el.removeAttribute("aria-current");
  });
  document.getElementById("view-title").textContent = titles[view] || view;
  const container = document.getElementById("view-container");

  releasePlayer(container);
  if (["board", "approval", "chunks"].includes(view)) {
    status.textContent = "Loading...";
    viewMessage(container, "Loading " + titles[view] + "…");
    const data = await loadSnapshot();
    if (request !== revision) return;
    if (!data) {
      status.textContent = "Unavailable";
      viewMessage(container, "Cannot read the local snapshot. Check the dashboard server.", true);
      return;
    }
    status.textContent =
      data.skipped_series ? `Local data - ${data.skipped_series} series unavailable` : "Local snapshot";
    status.classList.add("live-indicator");
    if (view === "approval") {
      renderApproval(container, data);
      return;
    }
    if (view === "chunks") {
      showChunks(container, data.episodes.filter(ep => ep.preview), selectedMedia, mediaKey, key => selectedMedia = key);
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
  } else if (view === "health" || view === "quota") {
    viewMessage(container, "Loading " + titles[view] + "…");
    status.textContent = "Checking...";
    try {
      const response = await fetch("/api/" + view);
      if (!response.ok) throw new Error();
      const checks = await response.json();
      if (request !== revision) return;
      if (view === "health") renderHealth(container, checks);
      else showQuota(container, checks);
      status.textContent = "Checked " + new Date().toLocaleTimeString();
      status.classList.add("live-indicator");
    } catch {
      if (request !== revision) return;
      status.textContent = "Unavailable";
      viewMessage(container, "Could not load " + titles[view] + ". Check the dashboard server.", true);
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
