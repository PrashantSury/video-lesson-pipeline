import { mediaKey, save, saved, setRoute, setupNavigation } from "./navigation.js";
import { istTime, batchRun, screenReads } from "./navigation.js";
let activeReads;
let studioSession;
let stopBatch = () => {};
import { showPrep } from "./prep.js";
import { initTheme } from "./theme.js";

const titles = {
  studio: "VLP Lesson Studio",
  board: "Pipeline Board",
  chunks: "Chunks QA",
  approval: "Approval Gate",
  quota: "YouTube Quota",
  health: "Health & Doctor",
  prep: "Lesson Prep",
  planner: "Lesson Planner",
  batch: "Batch",
  sources: "Examination Resource Library",
};

function escapeHtml(value) {
  const span = document.createElement("span");
  span.textContent = String(value);
  return span.innerHTML;
}

let selectedRun = "";
let selectedMedia = "";
let liveTimer = null;
let liveDelay = 30000;
let notified = new Set();

async function loadHumanReview(key, panel) {
  panel.textContent = "Loading human review summary…";
  try {
    const response = await fetch("/api/review/" + key);
    if (!response.ok) throw new Error();
    const data = await response.json();
    panel.innerHTML = `
      <span class="pill pill-${data.ready ? "success" : "warning"}">${data.ready ? "Ready for human signoff" : "Blocked for human review"}</span>
      ${data.blocked.length ? "<ul>" + data.blocked.map(item => "<li>" + escapeHtml(item) + "</li>").join("") + "</ul>" : ""}
      ${data.metadata.title ? "<p><strong>Title:</strong> " + escapeHtml(data.metadata.title) + "</p>" : ""}
      <p>Media: ${data.media.length ? data.media.map(escapeHtml).join(", ") : "unavailable"}</p>
      <p>Captions: ${data.captions ? "present" : "missing or unavailable"} · Rights: ${escapeHtml(data.rights)}</p>
      ${data.figures.length ? "<p>Figure checks: " + data.figures.map(escapeHtml).join("; ") + "</p>" : ""}
      <strong>What to do next</strong>
      <ol>${data.next_steps.map(item => "<li>" + escapeHtml(item) + "</li>").join("")}</ol>
      <p>No approval, verification or upload action is available here.</p>`;
  } catch {
    panel.textContent = "Human review summary unavailable.";
  }
}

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

async function renderApproval(container, data, request) {
  const [{setupReview, timeline}, {applyPlaybackSpeed, bindPlaybackSpeed}] = await Promise.all([
    import("./review.js"), import("./playback-speed.js"),
  ]);
  if (request !== revision) return;
  const episodes = data.episodes.filter(ep => ep.preview);
  if (!episodes.length) {
    container.textContent =
      "No rendered videos available. Check the episode output and refresh.";
    return;
  }
  container.innerHTML = `
    <div class="review-bar">
      <button class="btn" id="prev-episode" title="Previous episode [">Previous</button>
      <button class="btn" id="next-episode" title="Next episode ]">Next</button>
      <label class="playback-speed">Playback speed <select class="select" id="speed" aria-label="Playback speed"></select></label>
      <label class="size-control">Inspector <input id="inspector-size" type="range" min="25" max="52" step="1"></label>
      <button class="btn" id="wide">Wide view</button>
    </div>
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
        <h3>Slide timeline</h3>
        <div id="timeline" role="group" aria-label="Seek to slide"></div>
      </section>
      <aside>
        <section class="stat-card">
          <strong>QA checklist</strong>
          <p id="media-state"></p>
          <div id="qa-results" aria-live="polite"></div>
        </section>
        <section class="stat-card">
          <strong>Signoff &amp; approval</strong>
          <p>Only you can sign off and then approve a video. Nothing is approved automatically.</p>
          <button class="btn" disabled>Signoff</button>
          <button class="btn" disabled>Approve (after signoff)</button>
        </section>
        <section class="stat-card">
          <strong>Human review summary</strong>
          <div id="human-review" aria-live="polite"></div>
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
  const speed = container.querySelector("#speed");
  const syncTools = setupReview(container, select, speed);
  function showEpisode(initial = false) {
    syncTools();
    container.querySelector("#timeline").replaceChildren();
    releasePlayer(container);
    selectedMedia = select.value;
    setRoute("approval", selectedMedia, initial);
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
    loadHumanReview(selectedMedia, container.querySelector("#human-review"));
    const base = "/api/preview/" + selectedMedia + "/";
    const video = document.createElement("video");
    video.controls = true;
    // Native playbackRate on the muxed MP4 keeps picture and narration on one media clock.
    bindPlaybackSpeed(video);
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
      applyPlaybackSpeed(video);
      message.textContent = "";
      update();
    });
    video.addEventListener("error", () => {
      if (video.isConnected) message.textContent = "Video missing or unsupported. Check final.mp4 and refresh.";
    });
    container.querySelector(".output-preview").append(video);
    link.href = base + "final.mp4";
    video.src = link.href;
    timeline(container, selectedMedia, video, clockTime);
  }
  select.addEventListener("change", () => showEpisode());
  showEpisode(true);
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
      <p>Refresh to check again.</p>
    </section>`;
}

// The placeholder belongs to one load. A late response cannot overwrite a new view.
async function previewEpisodes(container, view, choice) {
  const placeholder = container.firstElementChild;
  if (!placeholder) return;
  try {
    const response = await fetch("/api/episode-index?view=" + view, {signal: choice.reads.signal});
    if (!response.ok) return;
    const {episodes} = await response.json();
    if (choice.reads.signal.aborted || placeholder.parentElement !== container || !episodes?.length) return;
    const panel = document.createElement("section");
    panel.className = "stat-card";
    const heading = document.createElement("strong");
    heading.textContent = titles[view] + " - Episode preview";
    const list = document.createElement("ul");
    const series = document.createElement("select");
    series.className = "select";
    series.setAttribute("aria-label", "Choose a series while details load");
    series.add(new Option("All series", ""));
    for (const key of new Set(episodes.map(row => row.series))) series.add(new Option(key, key));
    const draw = () => {
      list.replaceChildren();
      for (const row of episodes.filter(row => !choice.series || row.series === choice.series)) {
        const item = document.createElement("li");
        item.textContent = [row.series, row.episode, row.topic, row.state].filter(Boolean).join(" / ");
        list.append(item);
      }
    };
    series.onchange = () => {
      choice.series = series.value;
      draw();
    };
    draw();
    panel.append(heading, series, list);
    placeholder.replaceWith(panel);
  } catch { /* The full request owns error handling. */ }
}

async function loadSnapshot(refresh, reads) {
  async function decode(res) {
    if (!res.ok) throw new Error("no snapshot endpoint yet");
    const data = await res.json();
    if (!Array.isArray(data?.episodes)) throw new Error("Invalid snapshot");
    return data;
  }
  try {
    if (reads) return await reads.read("/api/snapshot?view=board" + (refresh ? "&refresh=1" : ""), decode);
    return await decode(await fetch("/api/snapshot"));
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
function navigate(view, key, replace = false) {
  if (view === "batch") selectedRun = batchRun(key);
  else if (key !== undefined) selectedMedia = key;
  const target = view === "batch" ? selectedRun : ["approval", "chunks", "prep"].includes(view) ? selectedMedia : "";
  setRoute(view, target, replace);
  document.querySelector(".episode-drawer[open]")?.close();
  switchView(view);
  if (!replace) document.querySelector("#view-title").focus();
}

async function switchView(view, refresh = false) {
  activeReads?.cancel();
  studioSession?.abort();
  const pending = revision + 1;
  try {
    await loadView(view, refresh);
  } catch (error) {
    if (pending !== revision) return;
    console.error(error);
    viewMessage(document.getElementById("view-container"), "View unavailable. Retry the local dashboard.", true);
  } finally {
    if (pending === revision) activeReads?.cancel();
  }
}

async function loadView(view, refresh) {
  document.body.classList.toggle("studio-mode", view === "studio");
  stopBatch();
  currentView = view;
  const request = ++revision;
  const status = document.querySelector(".demo-label");
  document.getElementById("topbar-center")?.replaceChildren();
  const filter = document.getElementById("series-filter");
  filter.onchange = null;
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

  activeReads = ["board", "studio", "planner"].includes(view) ? screenReads(container) : null;
  const choice = {refresh, reads: activeReads};
  releasePlayer(container);
  if (["board", "approval", "chunks"].includes(view)) {
    status.textContent = "Loading...";
    viewMessage(container, "Loading " + titles[view] + "…");
    if (view === "board") void previewEpisodes(container, view, choice);
    const data = await loadSnapshot(refresh, choice.reads);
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
      await renderApproval(container, data, request);
      return;
    }
    if (view === "chunks") {
      const {showChunks} = await import("./views.js");
      if (request !== revision) return;
      const playable = data.episodes.filter(ep => ep.preview);
      if (selectedMedia && !playable.some(ep => mediaKey(ep) === selectedMedia)) {
        container.textContent = "Episode unavailable. Choose another from the Board.";
        return;
      }
      let initial = true;
      showChunks(container, playable, selectedMedia, mediaKey, key => {
        selectedMedia = key;
        setRoute("chunks", key, initial);
        initial = false;
      });
      return;
    }
    const {renderBoard} = await import("./board.js");
    if (request === revision) {
      if (choice.series !== undefined) save("series", choice.series);
      renderBoard(container, data.episodes, navigate);
    }
  } else if (view === "health" || view === "quota") {
    viewMessage(container, "Loading " + titles[view] + "…");
    status.textContent = "Checking...";
    try {
      const response = await fetch("/api/" + view);
      if (!response.ok) throw new Error();
      const checks = await response.json();
      if (request !== revision) return;
      if (view === "health") renderHealth(container, checks);
      else {
        const {showQuota} = await import("./views.js");
        if (request !== revision) return;
        showQuota(container, checks);
      }
      status.textContent = "Checked " + istTime(Date.now() / 1000);
      status.classList.add("live-indicator");
    } catch {
      if (request !== revision) return;
      status.textContent = "Unavailable";
      viewMessage(container, "Could not load " + titles[view] + ". Check the dashboard server.", true);
    }
  } else if (view === "sources") {
    viewMessage(container, "Loading " + titles[view] + "…");
    const { showLibrary } = await import("./library.js");
    if (request !== revision) return;
    status.textContent = "Local sources";
    await showLibrary(container, () => request === revision && currentView === "sources");
  } else if (view === "batch") {
    viewMessage(container, "Loading " + titles[view] + "…");
    const { batchWorkspace } = await import("./batch-history.js");
    if (request !== revision) return;
    const planner = await import("./planner.js");
    if (request !== revision) return;
    stopBatch = planner.stopBatch;
    status.textContent = "Local batch";
    container.replaceChildren(batchWorkspace(selectedRun, () => request === revision));
  } else if (view === "studio") {
    viewMessage(container, "Loading " + titles[view] + "…");
    const { showStudio } = await import("./studio.js");
    if (request !== revision) return;
    status.textContent = "Lesson Studio";
    studioSession = new AbortController();
    const studioLoad = showStudio(container, {
      signal: studioSession.signal,
      choice,
      openAdmin: (target, targetKey = "") => navigate(target || "board", targetKey),
      isActive: () => request === revision && currentView === "studio",
    });
    void previewEpisodes(container, view, choice);
    await studioLoad;
  } else if (view === "prep") {
    status.textContent = "Lesson prep";
    await showPrep(container, () => request === revision && currentView === "prep", selectedMedia);
  } else if (view === "planner") {
    viewMessage(container, "Loading " + titles[view] + "…");
    const planner = await import("./planner.js");
    if (request !== revision) return;
    stopBatch = planner.stopBatch;
    status.textContent = "Loading...";
    const plannerLoad = planner.showPlanner(container, "", () => request === revision && currentView === "planner", false, choice);
    void previewEpisodes(container, view, choice);
    await plannerLoad;
    if (request === revision) status.textContent = container.querySelector('[role="alert"]')
      ? "Unavailable" : "Local planner";
  } else {
    container.innerHTML = `<p class="placeholder">${titles[view]} — coming in a later phase</p>`;
  }
}

function init() {
  initTheme();
  document.querySelector(".skip-link").onclick = event => {
    event.preventDefault();
    document.querySelector("#view-container").focus();
  };
  document.getElementById("refresh-btn").addEventListener("click", () => switchView(currentView, true));
  const notify = document.getElementById("notify-btn");
  try {
    const stored = JSON.parse(saved("notification-seen", "[]"));
    if (Array.isArray(stored)) notified = new Set(stored.filter(key => typeof key === "string"));
  } catch {
    notified = new Set();
  }
  notify.setAttribute("aria-pressed", String(saved("notifications") === "enabled"));
  notify.textContent = notify.getAttribute("aria-pressed") === "true" ? "Notify on" : "Notify";
  notify.onclick = async () => {
    if (!("Notification" in window)) return;
    const enabled = saved("notifications") === "enabled";
    if (enabled) {
      save("notifications", "disabled");
    } else {
      const permission = await Notification.requestPermission();
      save("notifications", permission === "granted" ? "enabled" : "disabled");
    }
    const on = saved("notifications") === "enabled";
    notify.setAttribute("aria-pressed", String(on));
    notify.textContent = on ? "Notify on" : "Notify";
    if (on) poll();
    else window.clearTimeout(liveTimer);
  };
  function poll() {
    if (saved("notifications") !== "enabled" || !("Notification" in window) ||
        Notification.permission !== "granted") return;
    liveTimer = window.setTimeout(async () => {
      if (document.visibilityState === "hidden") {
        poll();
        return;
      }
      try {
        const response = await fetch("/api/snapshot");
        if (!response.ok) throw new Error();
        const data = await response.json();
        liveDelay = 30000;
        if (saved("notifications") === "enabled" && "Notification" in window &&
            Notification.permission === "granted") {
          const current = new Set();
          for (const ep of data.episodes) {
            if (!ep.open_review) continue;
            const key = ep.series + "/" + ep.id + ":" + ep.open_review;
            current.add(key);
            if (notified.has(key)) continue;
            notified.add(key);
            new Notification("Episode needs human review", {body: ep.topic || ep.id});
          }
          notified = new Set([...notified].filter(key => current.has(key)));
          save("notification-seen", JSON.stringify([...notified]));
        }
      } catch {
        liveDelay = Math.min(liveDelay * 2, 300000);
      }
      poll();
    }, liveDelay);
  }
  window.addEventListener("pagehide", () => window.clearTimeout(liveTimer), {once: true});
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") {
      window.clearTimeout(liveTimer);
      liveDelay = 30000;
      poll();
    }
  });
  poll();
  setupNavigation(navigate, () => currentView);
}
document.addEventListener("DOMContentLoaded", init);
