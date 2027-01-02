/* VLP Lesson Studio — Unified 3-Stage Minimal UI */
import { rememberRun } from "./planner.js";

function esc(value) {
  const span = document.createElement("span");
  span.textContent = value == null ? "" : String(value);
  return span.innerHTML;
}

function csrfToken() {
  return document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";
}

async function apiGet(url) {
  return decodeGet(await fetch(url, { headers: { Accept: "application/json" } }));
}

async function decodeGet(res) {
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || "Request failed");
  return data;
}

async function apiPost(url, payload) {
  const res = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-VLP-Token": csrfToken(),
      Accept: "application/json",
    },
    body: JSON.stringify(payload),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || "Action failed");
  return data;
}

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || "");
      const idx = result.indexOf(",");
      resolve(idx >= 0 ? result.slice(idx + 1) : result);
    };
    reader.onerror = () => reject(new Error("Could not read " + file.name));
    reader.readAsDataURL(file);
  });
}

export async function showStudio(container, options = {}) {
  const openAdmin = typeof options.openAdmin === "function" ? options.openAdmin : () => {};
  const isActive = typeof options.isActive === "function" ? options.isActive : () => true;

  const state = {
    stage: 1, // 1 | 2 | 3
    seriesList: [],
    teachingStyles: [],
    languages: [
      { key: "mr", label: "Marathi" },
      { key: "en", label: "English" },
      { key: "hi", label: "Hindi" },
    ],
    selectedSeriesKey: "",
    selectedEpisode: "",
    searchQuery: "",
    statusFilter: "all", // "all" | "rendered" | "ready" | "not_started"
    topicStatus: null,
    publishPreview: null,
    ollama: { available: false, models: [], catalog: [], recommended_model: "" },
    cloud: { providers: {} },
    visualEngines: { engines: {} },
    pullingModel: "",
    pullMessage: "",
    settings: {
      aiProvider: "ollama", // "ollama" | "gemini" | "groq" | "openrouter"
      autoFillProvider: "auto", // "auto" | "ollama" | "gemini" | "groq" | "openrouter"
      cloudConsent: false,
      visualEngine: "auto", // "auto" | "pillow_ffmpeg" | "hyperframes" | "manim"
      useOllama: true,
      ollamaModel: "",
      cloudModel: "",
      teachingStyle: "",
    },
    settingsOpen: false,
    busy: false,
    banner: null, // { type: "info"|"success"|"error", text: "" }
    pollTimer: null,
  };

  function clearPoll() {
    if (state.pollTimer) {
      clearTimeout(state.pollTimer);
      state.pollTimer = null;
    }
  }

  function currentSeries() {
    return state.seriesList.find(s => s.series === state.selectedSeriesKey) || state.seriesList[0] || null;
  }

  function currentTopic() {
    const s = currentSeries();
    if (!s) return null;
    return (s.topics || []).find(t => t.episode === state.selectedEpisode) || (s.topics || [])[0] || null;
  }

  // QA belongs to the selected video, never to a cached series summary.
  let qaTopic;
  let qaRequest;
  options.signal?.addEventListener("abort", () => qaRequest?.abort(), {once: true});

  function qaLabel(topic) {
    if (topic?.qa_passed) return "PASS \u00b7 Ready";
    if (topic?.qa_pending) return "Checking QA...";
    return topic?.has_video ? "Check QA" : "Pending render";
  }

  function syncSelectedQA() {
    const topic = state.stage === 1 ? currentTopic() : null;
    if (topic === qaTopic) return;
    qaRequest?.abort();
    qaTopic = topic;
    if (!topic?.has_video) return;
    const series = currentSeries().series;
    const controller = new AbortController();
    qaRequest = controller;
    const timer = setTimeout(() => controller.abort(), 30000);
    const url = "/api/qa/" + encodeURIComponent(series) + "/" + encodeURIComponent(topic.episode);
    void fetch(url, {signal: controller.signal})
      .then(response => response.ok ? response.json() : null)
      .catch(() => null)
      .then(report => {
        if (!isActive() || options.signal?.aborted || qaRequest !== controller ||
            state.stage !== 1 || currentTopic() !== topic) return;
        topic.qa_passed = !controller.signal.aborted && report?.status === "recorded";
        topic.qa_pending = false;
        const label = container.querySelector("[data-selected-qa]");
        if (label) {
          label.textContent = qaLabel(topic);
          label.classList.toggle("is-pass", topic.qa_passed);
          label.classList.toggle("is-warn", !topic.qa_passed);
        }
        const badge = container.querySelector(".studio-topic-row.is-selected [data-qa-badge]");
        if (badge && topic.qa_passed) {
          badge.className = "studio-badge studio-badge-rendered";
          badge.textContent = "QA Passed";
        }
      })
      .finally(() => clearTimeout(timer));
  }

  function setBanner(text, type = "info", linkHref = null, linkLabel = null) {
    state.banner = text ? { text, type, linkHref, linkLabel } : null;
  }

  async function refreshSeries(preserveSelection = true, forceRefresh = false, reads = null) {
    const url = forceRefresh ? "/api/studio/series?refresh=1" : "/api/studio/series";
    const data = reads ? await reads.read(url, async response => {
      const catalog = await decodeGet(response);
      if (!Array.isArray(catalog?.series)) throw new Error("Invalid series catalog");
      return catalog;
    }) : await apiGet(url);
    if (!isActive()) return;
    state.seriesList = Array.isArray(data.series) ? data.series : [];
    state.teachingStyles = Array.isArray(data.teaching_styles) ? data.teaching_styles : [];
    if (Array.isArray(data.languages) && data.languages.length) {
      state.languages = data.languages;
    }
    if (!preserveSelection || !state.seriesList.some(s => s.series === state.selectedSeriesKey)) {
      const chosen = state.seriesList.find(s => s.series === options.choice?.series);
      state.selectedSeriesKey = chosen?.series || state.seriesList[0]?.series || "";
    }
    const ser = currentSeries();
    if (ser) {
      if (!state.settings.teachingStyle) {
        state.settings.teachingStyle = ser.recommended_teaching_style || "";
      }
      if (!preserveSelection || !(ser.topics || []).some(t => t.episode === state.selectedEpisode)) {
        state.selectedEpisode = ser.topics?.[0]?.episode || "";
      }
    }
  }

  let checkedProviders = false;
  async function refreshOllama() {
    checkedProviders = true;
    try {
      const data = await apiGet("/api/ai/status");
      if (!isActive()) return;
      const ol = data.ollama || {};
      state.ollama = {
        available: Boolean(ol.available),
        models: Array.isArray(ol.models) ? ol.models : [],
        catalog: Array.isArray(ol.catalog) ? ol.catalog : [],
        recommended_model: String(ol.recommended_model || ""),
      };
      state.cloud = data.cloud && typeof data.cloud === "object" ? data.cloud : { providers: {} };
      let savedProvider = "";
      try {
        const v = localStorage.getItem("vlp-ai-provider");
        if (v === "groq" || v === "gemini" || v === "openrouter" || v === "ollama") savedProvider = v;
      } catch { /* Session only. */ }
      if (savedProvider) {
        state.settings.aiProvider = savedProvider;
      } else if (state.settings.aiProvider === "ollama") {
        if (state.cloud?.providers?.groq?.configured) state.settings.aiProvider = "groq";
        else if (state.cloud?.providers?.gemini?.configured) state.settings.aiProvider = "gemini";
        else if (state.cloud?.providers?.openrouter?.configured) state.settings.aiProvider = "openrouter";
      }
      if (!state.settings.ollamaModel && state.ollama.recommended_model) {
        state.settings.ollamaModel = state.ollama.recommended_model;
      }
    } catch {
      try {
        const data = await apiGet("/api/ollama/status");
        if (!isActive()) return;
        state.ollama = {
          available: Boolean(data.available),
          models: Array.isArray(data.models) ? data.models : [],
          catalog: Array.isArray(data.catalog) ? data.catalog : [],
          recommended_model: String(data.recommended_model || ""),
        };
        if (!state.settings.ollamaModel && state.ollama.recommended_model) {
          state.settings.ollamaModel = state.ollama.recommended_model;
        }
      } catch {
        state.ollama = { available: false, models: [], catalog: [], recommended_model: "" };
      }
    }
  }

  async function loadTopicStatus(seriesKey, episodeId) {
    const url = `/api/studio/topics/status?series=${encodeURIComponent(seriesKey)}&episode=${encodeURIComponent(episodeId)}`;
    const data = await apiGet(url);
    if (!isActive()) return;
    const wasRunning = Boolean(state.topicStatus?.pipeline_running || state.activeRunId);
    state.topicStatus = data;
    const activeStep = (data.steps || []).find(step => step.status === "running");
    const isRunning = Boolean(data.pipeline_running || activeStep);
    const runId = data.run_id || state.activeRunId || null;
    const batchHref = runId ? `#batch/${encodeURIComponent(runId)}` : null;
    if (isRunning) {
      const stepLabel = activeStep ? `Live: ${activeStep.label || activeStep.id || "Working"}…` : "Video generation in progress…";
      setBanner(stepLabel, "info", batchHref, batchHref ? "Open Active Batch →" : null);
    } else if (wasRunning && !isRunning) {
      state.activeRunId = null;
      const issue = data.steps?.find(step => step.status === "attention");
      if (issue) {
        setBanner(issue.note || "Generation paused — check details.", "error", batchHref, batchHref ? "View Batch →" : null);
      } else if (data.has_video) {
        setBanner("Video ready — preview updated below.", "success", batchHref, batchHref ? "View Batch →" : null);
      } else {
        setBanner("Lesson content is ready — click Regenerate Video to render the MP4.", "info", batchHref, batchHref ? "View Batch →" : null);
      }
    }
    clearPoll();
    if (isRunning && state.stage === 2) {
      state.pollTimer = setTimeout(async () => {
        if (!isActive() || state.stage !== 2) return;
        try {
          await loadTopicStatus(seriesKey, episodeId);
          render();
        } catch {
          // Stop polling silently on transient failure
        }
      }, 3000);
    }
  }

  async function loadPublishPreview(seriesKey, episodeId) {
    const url = `/api/studio/topics/publish-preview?series=${encodeURIComponent(seriesKey)}&episode=${encodeURIComponent(episodeId)}`;
    const data = await apiGet(url);
    if (!isActive()) return;
    state.publishPreview = data;
  }

  async function openStage2(seriesKey, episodeId, { runMode = null } = {}) {
    state.selectedSeriesKey = seriesKey;
    state.selectedEpisode = episodeId;
    state.stage = 2;
    setBanner(null);
    render();

    if (runMode) {
      state.busy = true;
      const startMsg = runMode === "render_only"
        ? "Rendering video using your current lesson content (reusing unchanged chunks)…"
        : runMode === "regenerate"
          ? "Backing up previous version and rebuilding lesson from sources…"
          : "Running unified VLP pipeline…";
      setBanner(startMsg, "info");
      render();
      try {
        const res = await apiPost("/api/studio/topics/run", {
          series: seriesKey,
          episode: episodeId,
          mode: runMode,
          teaching_style: state.settings.teachingStyle || undefined,
          use_ollama: state.settings.useOllama,
          ollama_model: state.settings.ollamaModel || undefined,
          ai_provider: state.settings.autoFillProvider || "auto",
          cloud_consent: Boolean(state.settings.cloudConsent),
          cloud_model: state.settings.cloudModel || undefined,
        });
        if (!isActive()) return;
        state.topicStatus = res.topic || state.topicStatus;
        if (Array.isArray(res.steps) && state.topicStatus) {
          state.topicStatus.steps = res.steps;
        }
        if (res.status === "queued" || res.status === "running") {
          state.unresolvedFields = [];
          state.activeRunId = res.run_id || null;
          if (res.run_id) rememberRun(res.run_id, seriesKey);
          setBanner(
            res.run_id
              ? `Video generation started (batch ${res.run_id}). Live progress updates automatically every 3s.`
              : "Video generation started. Live progress updates automatically every 3s.",
            "success",
            res.run_id ? `#batch/${encodeURIComponent(res.run_id)}` : null,
            res.run_id ? "Open Active Batch →" : null,
          );
          clearPoll();
          state.pollTimer = setTimeout(() => loadTopicStatus(seriesKey, episodeId).then(render), 3000);
        } else if (res.status === "needs_content") {
          state.unresolvedFields = Array.isArray(res.unresolved_fields) ? res.unresolved_fields : [];
          const rawMissing = Array.isArray(res.blocking_fields) && res.blocking_fields.length
            ? res.blocking_fields
            : (Array.isArray(res.missing_fields) && res.missing_fields.length
              ? res.missing_fields
              : (Array.isArray(state.topicStatus?.blocking_fields) ? state.topicStatus.blocking_fields : []));
          const msg = state.unresolvedFields.length
            ? `${state.unresolvedFields.length} item(s) could not be auto-fixed. Update them inline below and click Save & Regenerate.`
            : rawMissing.length
              ? `Still missing required fields: ${rawMissing.join(", ")}. Retry with Auto-Fill or fix inline below.`
              : "A few required fields still need input. Retry with Auto-Fill or update them inline below.";
          setBanner(msg, "info");
        } else if (res.status === "busy") {
          const stepNote = Array.isArray(res.steps) ? String(res.steps[3]?.note || "").trim() : "";
          setBanner(
            stepNote || res.message || "Another video render is already running. Wait a moment and try Regenerate Video.",
            "error",
          );
        } else {
          setBanner("Lesson rebuilt and ready.", "success");
        }
      } catch (err) {
        setBanner(err.message || "Could not run lesson pipeline.", "error");
      } finally {
        state.busy = false;
      }
    }

    try {
      await loadTopicStatus(seriesKey, episodeId);
    } catch (err) {
      setBanner(err.message || "Could not load topic status.", "error");
    }
    render();
  }

  async function openStage3() {
    const ser = currentSeries();
    const top = currentTopic();
    if (!ser || !top) return;
    clearPoll();
    state.stage = 3;
    setBanner(null);
    render();
    try {
      await loadPublishPreview(ser.series, top.episode);
    } catch (err) {
      setBanner(err.message || "Could not load publish preview.", "error");
    }
    render();
  }

  function renderHeader() {
    const aiProvider = state.settings.aiProvider || "ollama";
    const cloudMap = state.cloud?.providers || {};
    const cloudMeta = aiProvider !== "ollama" ? cloudMap[aiProvider] : null;
    const isAiReady = aiProvider === "ollama" ? state.ollama.available : Boolean(cloudMeta?.configured);
    const ollamaLabel = aiProvider === "ollama"
      ? (state.ollama.available
        ? `Ollama Local Ready${state.settings.ollamaModel || state.ollama.recommended_model ? " (" + (state.settings.ollamaModel || state.ollama.recommended_model) + ")" : ""}`
        : "Ollama Off")
      : (cloudMeta?.configured
        ? `${aiProvider === "gemini" ? "Gemini Free" : (aiProvider === "openrouter" ? "OpenRouter Free" : "Groq Free")} (Cloud)`
        : `${aiProvider === "gemini" ? "Gemini" : (aiProvider === "openrouter" ? "OpenRouter" : "Groq")} Key Missing`);

    const styleOptions = state.teachingStyles.map(st => {
      const sid = st.style_id || st.id || "";
      const sname = st.label || st.name || sid;
      const sel = sid === state.settings.teachingStyle ? " selected" : "";
      return `<option value="${esc(sid)}"${sel}>${esc(sname)}</option>`;
    }).join("");

    const catalog = state.ollama.catalog.length
      ? state.ollama.catalog
      : (state.ollama.models.length ? state.ollama.models : [state.settings.ollamaModel || "gemma3:12b"])
        .filter(Boolean)
        .map(m => ({ name: m, label: m, size_hint: "", best_for: "", installed: state.ollama.models.includes(m) }));
    const activeModel = state.settings.ollamaModel || state.ollama.recommended_model || catalog[0]?.name || "";
    const activeMeta = catalog.find(item => item.name === activeModel) || null;
    const modelOptions = catalog.map(item => {
      const suffix = item.installed
        ? " (Installed)"
        : ` (Not installed${item.size_hint ? " · " + item.size_hint : ""})`;
      const sel = item.name === activeModel ? " selected" : "";
      return `<option value="${esc(item.name)}"${sel}>${esc((item.label || item.name) + suffix)}</option>`;
    }).join("");
    const installHintHtml = activeMeta && !activeMeta.installed && state.ollama.available
      ? `<div style="margin-top:8px;display:flex;flex-direction:column;gap:6px">
           <span style="font-size:12px;color:var(--text-muted)">${esc(activeMeta.best_for || "Not yet installed on this PC.")}</span>
           <button type="button" class="studio-btn studio-btn-primary" id="studio-install-model-btn"${state.pullingModel ? " disabled" : ""}>
             ${state.pullingModel ? "Downloading " + esc(state.pullingModel) + "…" : "Download & Install " + esc(activeMeta.name) + (activeMeta.size_hint ? " (" + esc(activeMeta.size_hint) + ")" : "")}
           </button>
         </div>`
      : (activeMeta && activeMeta.best_for
        ? `<span style="margin-top:4px;font-size:11.5px;color:var(--text-subtle)">${esc(activeMeta.best_for)}</span>`
        : "");
    const pullStatusHtml = state.pullMessage
      ? `<div style="margin-top:6px;font-size:12px;color:var(--text-muted)">${esc(state.pullMessage)}</div>`
      : "";

    const currentTheme = document.documentElement.dataset.theme === "dark" ? "dark" : "light";
    const nextThemeLabel = currentTheme === "dark" ? "Light" : "Dark";
    const iconSvg = (paths) =>
      `<svg class="studio-btn-icon" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${paths}</svg>`;
    const themeIcon = currentTheme === "dark"
      ? iconSvg(`<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>`)
      : iconSvg(`<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>`);
    const aiIcon = iconSvg(`<path d="M12 3l1.6 4.4L18 9l-4.4 1.6L12 15l-1.6-4.4L6 9l4.4-1.6z"/>`);
    const settingsIcon = iconSvg(`<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.08a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.08a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>`);
    const adminIcon = iconSvg(`<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>`);
    const chevronIcon = iconSvg(`<path d="M6 9l6 6 6-6"/>`);

    return `
      <header class="studio-header">
        <div class="studio-brand">
          <span class="studio-logo" aria-hidden="true">V</span>
          <span class="studio-brand-name">VLP Lesson Studio</span>
          <span class="studio-mode-pill">3-Step Mode</span>
        </div>
        <div class="studio-header-right">
          <button type="button" class="studio-ollama-pill ${isAiReady ? "is-ready" : ""}" id="studio-ollama-pill">
            <span class="studio-ollama-dot" aria-hidden="true"></span>
            ${aiIcon}
            <span>${checkedProviders ? esc(ollamaLabel) : "Check AI providers"}</span>
          </button>
          <button type="button" class="studio-btn studio-btn-subtle" id="studio-theme-toggle" aria-label="Switch to ${nextThemeLabel.toLowerCase()} theme">${themeIcon}<span>${nextThemeLabel} theme</span></button>
          <button type="button" class="studio-btn studio-btn-subtle" id="studio-settings-btn" aria-expanded="${state.settingsOpen}">${settingsIcon}<span>Settings</span></button>
          <button type="button" class="studio-btn" id="studio-admin-btn">${adminIcon}<span>Admin</span>${chevronIcon}</button>

          <div class="studio-settings-popover" id="studio-settings-popover" ${state.settingsOpen ? "" : "hidden"}>
            <h3>Studio Defaults</h3>
            <div class="studio-field">
              <label for="studio-style-select">Teaching Style</label>
              <select class="studio-select" id="studio-style-select">
                <option value="">Auto (Recommended for subject)</option>
                ${styleOptions}
              </select>
            </div>
            <div class="studio-field">
              <label for="studio-visual-engine">Visual Engine</label>
              <select class="studio-select" id="studio-visual-engine">
                <option value="auto"${state.settings.visualEngine === "auto" ? " selected" : ""}>Auto (Best for subject)</option>
                <option value="pillow_ffmpeg"${state.settings.visualEngine === "pillow_ffmpeg" ? " selected" : ""}>Illustrated Slides (Standard · Ready)</option>
                <option value="hyperframes"${state.settings.visualEngine === "hyperframes" ? " selected" : ""}>HyperFrames (HTML/CSS/SVG · ${state.visualEngines?.engines?.hyperframes?.available ? "Ready" : "Fallback → Pillow"})</option>
                <option value="manim"${state.settings.visualEngine === "manim" ? " selected" : ""}>Manim CE (Math/Motion · ${state.visualEngines?.engines?.manim?.available ? "Ready" : "Fallback → Pillow"})</option>
              </select>
              ${(() => {
                const ve = state.settings.visualEngine;
                const info = state.visualEngines?.engines?.[ve];
                return info && !info.available && info.unavailable_reason
                  ? `<span style="font-size:11.5px;color:var(--warning)">${esc(info.unavailable_reason)} Auto-fallback to Standard Illustrated.</span>`
                  : "";
              })()}
            </div>
            <div class="studio-field">
              <label for="studio-ai-provider">AI Explanation Drafter</label>
              <select class="studio-select" id="studio-ai-provider">
                <option value="ollama"${aiProvider === "ollama" ? " selected" : ""}>Local Ollama (Default · Offline)</option>
                <option value="gemini"${aiProvider === "gemini" ? " selected" : ""}>Google Gemini Free Tier (Cloud · ${cloudMap.gemini?.configured ? "Key Set" : "Key Missing"})</option>
                <option value="groq"${aiProvider === "groq" ? " selected" : ""}>Groq Free Tier (Cloud · ${cloudMap.groq?.configured ? "Key Set" : "Key Missing"})</option>
                <option value="openrouter"${aiProvider === "openrouter" ? " selected" : ""}>OpenRouter Free Tier (Cloud · ${cloudMap.openrouter?.configured ? "Key Set" : "Key Missing"})</option>
              </select>
              ${cloudMeta && !cloudMeta.configured ? `<span style="font-size:11.5px;color:var(--warning)">${esc(cloudMeta.signup_hint || "")}</span>` : ""}
            </div>
            <div class="studio-field">
              <label>Auto-fill Missing Explanations</label>
              <div class="studio-toggle-row">
                <span>Fill only empty/MISSING fields</span>
                <input type="checkbox" id="studio-ollama-toggle" ${state.settings.useOllama ? "checked" : ""}>
              </div>
            </div>
            <div class="studio-field">
              <label for="studio-model-select">Ollama Model</label>
              <select class="studio-select" id="studio-model-select">${modelOptions}</select>
              ${installHintHtml}
              ${pullStatusHtml}
            </div>
          </div>
        </div>
      </header>
    `;
  }

  function renderStepper() {
    const s1 = state.stage === 1 ? "is-active" : "is-done";
    const s2 = state.stage === 2 ? "is-active" : (state.stage > 2 ? "is-done" : "");
    const s3 = state.stage === 3 ? "is-active" : "";
    const n1 = state.stage > 1 ? "✓" : "1";
    const n2 = state.stage > 2 ? "✓" : "2";
    return `
      <nav class="studio-stepper" aria-label="Lesson Studio Steps">
        <button type="button" class="studio-step-btn ${s1}" data-step="1">
          <span class="studio-step-num">${n1}</span> 1. Select Lesson
        </button>
        <span class="studio-step-line ${state.stage > 1 ? "is-done" : ""}" aria-hidden="true"></span>
        <button type="button" class="studio-step-btn ${s2}" data-step="2">
          <span class="studio-step-num">${n2}</span> 2. Generate &amp; Preview Video
        </button>
        <span class="studio-step-line ${state.stage > 2 ? "is-done" : ""}" aria-hidden="true"></span>
        <button type="button" class="studio-step-btn ${s3}" data-step="3">
          <span class="studio-step-num">3</span> 3. Review &amp; Publish
        </button>
      </nav>
    `;
  }

  function renderProgressRing(done, total) {
    const pct = total > 0 ? Math.max(0, Math.min(100, Math.round((done / total) * 100))) : 0;
    const r = 14;
    const c = 2 * Math.PI * r;
    const dash = (pct / 100) * c;
    return `
      <span class="bento-ring" aria-label="${pct}% rendered">
        <svg viewBox="0 0 36 36" width="36" height="36">
          <circle class="bento-ring-track" cx="18" cy="18" r="${r}" />
          <circle class="bento-ring-fill" cx="18" cy="18" r="${r}"
            stroke-dasharray="${dash.toFixed(1)} ${c.toFixed(1)}" transform="rotate(-90 18 18)" />
        </svg>
        <span class="bento-ring-label">${pct}%</span>
      </span>
    `;
  }

  function renderStage1() {
    const ser = currentSeries();
    const top = currentTopic();
    const seriesHtml = state.seriesList.length
      ? state.seriesList.map(s => {
          const active = ser && s.series === ser.series ? " is-selected" : "";
          return `
            <button type="button" class="bento-series-card${active}" data-series="${esc(s.series)}">
              ${renderProgressRing(s.rendered_count || 0, s.topic_count || 0)}
              <span class="bento-series-text">
                <span class="studio-series-name">${esc(s.title)}</span>
                <span class="studio-series-meta">${s.rendered_count || 0}/${s.topic_count || 0} rendered · ${esc(s.language_label)}</span>
              </span>
            </button>
          `;
        }).join("")
      : `<div class="studio-empty">No syllabus series found yet. Click <strong>+ New Series</strong> to upload your PDFs.</div>`;

    const allTopics = ser?.topics || [];
    const q = (state.searchQuery || "").trim().toLowerCase();
    const filter = state.statusFilter || "all";
    const topics = allTopics.filter(t => {
      if (filter !== "all" && t.status !== filter) return false;
      if (!q) return true;
      const hay = `${t.code || ""} ${t.title || ""} ${t.unit || ""}`.toLowerCase();
      return hay.includes(q);
    });

    const filterCounts = {
      all: allTopics.length,
      rendered: allTopics.filter(t => t.status === "rendered").length,
      ready: allTopics.filter(t => t.status === "ready").length,
      not_started: allTopics.filter(t => t.status === "not_started").length,
    };
    const filterPills = ["all", "rendered", "ready", "not_started"].map(key => {
      const labelMap = { all: "All", rendered: "Rendered", ready: "Ready", not_started: "Not started" };
      const act = filter === key ? " is-active" : "";
      return `<button type="button" class="bento-filter-pill${act}" data-topic-filter="${key}">${labelMap[key]} <span>${filterCounts[key]}</span></button>`;
    }).join("");

    const topicsHtml = !ser
      ? `<div class="studio-empty">Select or create a series to view its syllabus topics.</div>`
      : topics.length
        ? topics.map(t => {
            const isSel = top && t.episode === top.episode ? " is-selected" : "";
            const btnLabel = t.has_video ? "Open →" : "Generate →";
            const btnClass = t.has_video ? "studio-btn" : "studio-btn studio-btn-primary";
            return `
              <div class="studio-topic-row${isSel}" data-select-topic="${esc(t.episode)}">
                <div class="studio-topic-info">
                  <div class="studio-topic-title">${esc(t.code && t.code !== t.title ? t.code + " — " + t.title : t.title)}</div>
                  <div class="studio-topic-meta">
                    <span class="studio-badge studio-badge-${esc(t.status)}">${esc(t.status_label)}</span>
                    ${isSel && t.has_video ? `<span data-qa-badge class="${t.qa_passed ? "studio-badge studio-badge-rendered" : ""}">${t.qa_passed ? "QA Passed" : ""}</span>` : ""}
                    ${t.unit ? `<span>${esc(t.unit)}</span>` : ""}
                  </div>
                </div>
                <button type="button" class="${btnClass}" data-run-topic="${esc(t.episode)}" data-has-video="${t.has_video ? "1" : "0"}">${btnLabel}</button>
              </div>
            `;
          }).join("")
        : `<div class="studio-empty">No topics match this filter.</div>`;

    const styleObj = state.teachingStyles.find(st => (st.style_id || st.id) === (state.settings.teachingStyle || ser?.recommended_teaching_style));
    const activeStyleLabel = styleObj ? (styleObj.label || styleObj.style_id) : "Auto (Recommended)";
    const qaTone = top?.qa_passed ? "is-pass" : (top?.has_video ? "is-warn" : "");
    const thumbUrl = ser && top && top.has_video
      ? (top.thumbnail_url || `/api/preview/${encodeURIComponent(ser.series)}/${encodeURIComponent(top.episode)}/thumbnail.png`)
      : "";

    return `
      <div class="bento-grid">
        <div class="bento-col-left">
          <section class="studio-card bento-tile" aria-label="Syllabus Series">
            <div class="studio-card-head">
              <div>
                <h2 class="studio-card-title">Educational Series</h2>
                <div class="studio-card-sub">Cached for instant loading</div>
              </div>
              <div class="studio-action-row">
                <button type="button" class="studio-btn studio-btn-subtle" id="studio-refresh-btn" title="Re-scan sources/">Refresh</button>
                <button type="button" class="studio-btn studio-btn-primary" id="studio-new-series-btn">+ New Series</button>
              </div>
            </div>
            <div class="bento-series-grid">${seriesHtml}</div>
          </section>

          <section class="studio-card bento-tile" aria-label="Topic Queue">
            <div class="studio-card-head">
              <div>
                <h2 class="studio-card-title">${ser ? esc(ser.title) : "Topic Queue"}</h2>
                <div class="studio-card-sub">${topics.length} of ${allTopics.length} topics shown</div>
              </div>
            </div>
            <div class="bento-toolbar">
              <input type="search" class="studio-input bento-search" id="studio-topic-search" placeholder="Search topics or units…" value="${esc(state.searchQuery)}" />
              <div class="bento-filters">${filterPills}</div>
            </div>
            <div class="studio-topic-list bento-topic-scroll">${topicsHtml}</div>
          </section>
        </div>

        <div class="bento-col-right">
          <section class="studio-card bento-tile bento-preview-tile" aria-label="Selected Lesson Preview">
            <div class="studio-card-head">
              <div>
                <h2 class="studio-card-title">${top ? esc(top.title) : "Lesson Preview"}</h2>
                <div class="studio-card-sub">${top ? esc(top.unit || ser?.title || "") : "Select a topic"}</div>
              </div>
              ${top?.has_video ? '<span class="studio-badge studio-badge-rendered">Rendered</span>' : '<span class="studio-badge studio-badge-not_started">Preview</span>'}
            </div>
            <div class="bento-preview-frame">
              ${thumbUrl
                ? `<img src="${thumbUrl}" alt="Thumbnail for ${esc(top.title)}" class="bento-preview-img" onerror="this.style.display='none'" />`
                : `<div class="studio-video-empty"><strong>${top ? esc(top.title) : "Select a topic"}</strong><span>Click Generate to build the 6-slide lesson, voiceover &amp; QA.</span></div>`}
            </div>
          </section>

          <div class="bento-metrics-row">
            <section class="studio-card bento-tile bento-metric">
              <div class="bento-metric-label">QA Health</div>
              <div data-selected-qa class="bento-metric-value ${qaTone}">${esc(qaLabel(top))}</div>
              <div class="studio-card-sub">Automated visual &amp; pronunciation checks</div>
            </section>
            <section class="studio-card bento-tile bento-metric">
              <div class="bento-metric-label">Teaching Style</div>
              <div class="bento-metric-value">${esc(activeStyleLabel)}</div>
              <div class="studio-card-sub">Change anytime in Settings</div>
            </section>
          </div>

          <section class="studio-card bento-tile bento-cta-tile">
            <div>
              <div class="bento-metric-label">Next Action</div>
              <div class="bento-cta-title">${top ? (top.has_video ? "Preview, tweak style, or publish" : "Generate video for this topic") : "Choose a topic to begin"}</div>
            </div>
            <button type="button" class="studio-btn studio-btn-primary bento-cta-btn"${ser && top ? ` data-run-topic="${esc(top.episode)}" data-has-video="${top.has_video ? "1" : "0"}"` : " disabled"}>
              ${top?.has_video ? "Open in Studio →" : "Generate Video →"}
            </button>
          </section>
        </div>
      </div>
    `;
  }

  function renderStage2() {
    const ser = currentSeries();
    const top = currentTopic();
    const st = state.topicStatus;
    const title = st?.title || top?.title || "Selected Topic";
    const code = st?.code || top?.code || "";
    const hasVideo = Boolean(st?.has_video ?? top?.has_video);
    const videoUrl = st?.video_url || top?.video_url;
    const steps = st?.steps || [
      { id: "prepare", label: "1. Preparing lesson content", status: "pending", note: "Ready" },
      { id: "ollama", label: "2. Auto-filling explanations", status: "pending", note: "Uses local Ollama if missing" },
      { id: "rebuild", label: "3. Selecting visuals & building slides", status: "pending", note: "Visuals, icons & animations" },
      { id: "render", label: "4. Generating voiceover & video", status: "pending", note: "1080p MP4 render" },
      { id: "qa", label: "5. Automated quality check", status: "pending", note: "Audio, sync & practice timer" },
    ];

    const statusText = s => (
      s === "done" ? "✓ Done" :
      s === "running" ? "Running…" :
      s === "attention" ? "Needs attention" : "Pending"
    );

    const review = st?.source_review;
    const exceptions = review?.findings?.length || 0;
    const qaPassed = Boolean(st?.qa?.passed);
    const qaSummary = st?.qa?.summary || (qaPassed ? "Audio loudness, voice-to-slide sync, and Practice timer verified." : "Run video generation to complete automated quality checks.");

    return `
      <div class="studio-grid studio-grid-even">
        <section class="studio-card" aria-label="Video Preview">
          <div class="studio-card-head">
            <div>
              <h2 class="studio-card-title">Video Preview — ${esc(title)}${code ? ` (${esc(code)})` : ""}</h2>
              <div class="studio-card-sub">${ser ? esc(ser.title) : ""}</div>
            </div>
          </div>

          <div class="studio-video-frame">
            ${hasVideo && videoUrl
              ? `<video controls playsinline preload="metadata" src="${esc(videoUrl)}"></video>`
              : `<div class="studio-video-empty">
                  <strong>${state.busy ? "Generating preview video…" : "No rendered preview yet"}</strong>
                  <span>Click <strong>Regenerate Video</strong> to run the unified VLP pipeline, or <strong>Edit Text / Tweak Style</strong> to adjust explanations first.</span>
                </div>`}
          </div>

          <div class="studio-action-row">
            <button type="button" class="studio-btn" id="studio-edit-drawer-btn" title="Edit explanations, slide text, or teaching style before rendering." ${state.busy ? "disabled" : ""}>Edit Text / Tweak Style</button>
            <button type="button" class="studio-btn studio-btn-primary" id="studio-regenerate-btn" title="Automatically preserves your complete lesson content (questions, answers &amp; edits), reuses unchanged cached chunks, and builds/renders only what is needed." ${state.busy ? "disabled" : ""}>${hasVideo ? "Regenerate Video" : "Generate Video"}</button>
          </div>
          ${Array.isArray(st?.unverified_mcqs) && st.unverified_mcqs.length ? `
            <div class="studio-inline-fix studio-mcq-verify" id="studio-mcq-verify">
              <div class="studio-inline-fix-head">
                <strong>Confirm MCQ Answer${st.unverified_mcqs.length > 1 ? `s (${st.unverified_mcqs.length})` : ""} before rendering</strong>
                <span class="studio-card-sub">Check each AI-drafted question below. Fix the option if needed, enter your name, then click Confirm &amp; Render.</span>
              </div>
              ${st.unverified_mcqs.map(mcq => `
                <div class="studio-mcq-card" data-mcq-index="${esc(mcq.index)}">
                  <label class="studio-mcq-q" for="studio-mcq-q-${esc(mcq.index)}"><strong>Q${Number(mcq.index) + 1}.</strong> Edit wording if needed:</label>
                  <textarea class="studio-textarea" rows="4" id="studio-mcq-q-${esc(mcq.index)}" data-mcq-q="true" ${state.busy ? "disabled" : ""}>${esc(mcq.q)}</textarea>
                  <div class="studio-mcq-opts">
                    ${(mcq.options || []).map((opt, optIdx) => {
                      const val = optIdx + 1;
                      const checked = Number(mcq.answer) === val ? " checked" : "";
                      return `<label class="studio-mcq-opt${checked ? " is-selected" : ""}">
                        <input type="radio" name="studio-mcq-ans-${esc(mcq.index)}" value="${val}"${checked} ${state.busy ? "disabled" : ""}>
                        <span>(${val}) ${esc(opt)}</span>
                      </label>`;
                    }).join("")}
                  </div>
                  ${mcq.why_right ? `<div class="studio-card-sub studio-mcq-why"><strong>Why right:</strong> ${esc(mcq.why_right)}</div>` : ""}
                </div>
              `).join("")}
              <div class="studio-mcq-confirm-bar">
                <input type="text" class="studio-input" id="studio-mcq-verifier" placeholder="Verified by (your name)" aria-label="Verified by" value="${esc(state.verifierName || "")}" ${state.busy ? "disabled" : ""}>
                <button type="button" class="studio-btn studio-btn-primary" id="studio-mcq-confirm-btn" ${state.busy ? "disabled" : ""}>Confirm Answer${st.unverified_mcqs.length > 1 ? "s" : ""} &amp; Render Video</button>
              </div>
            </div>
          ` : ""}
          ${Array.isArray(state.unresolvedFields) && state.unresolvedFields.length ? `
            <div class="studio-inline-fix" id="studio-inline-fix">
              <div class="studio-inline-fix-head">
                <strong>Quick Fix (${state.unresolvedFields.length}) — stay in Studio</strong>
                <span class="studio-card-sub">Only unresolved items are shown. Everything else was auto-repaired.</span>
              </div>
              ${state.unresolvedFields.map((item, idx) => `
                <div class="studio-field">
                  <label for="studio-fix-${idx}">${esc(item.field)} <span class="studio-card-sub">· ${esc(item.message || item.code || "")}</span></label>
                  <textarea class="studio-textarea" rows="2" id="studio-fix-${idx}" data-fix-field="${esc(item.field)}" placeholder="Enter value to resolve…">${esc(item.current || "")}</textarea>
                </div>
              `).join("")}
              <div class="studio-action-row">
                <button type="button" class="studio-btn studio-btn-primary" id="studio-fix-save-btn" ${state.busy ? "disabled" : ""}>Save &amp; Regenerate Video</button>
                <button type="button" class="studio-btn" id="studio-fix-retry-ai-btn" ${state.busy ? "disabled" : ""}>Auto-Retry with AI</button>
              </div>
            </div>
          ` : ""}
        </section>

        <section class="studio-card" aria-label="Generation Pipeline">
          <div class="studio-card-head">
            <h2 class="studio-card-title">Generation Pipeline</h2>
            <span class="studio-card-sub">${state.busy || st?.pipeline_running ? "Running…" :
              steps.some(step => step.status === "attention") ? "Needs attention" :
              hasVideo && qaPassed ? "Completed" : "Ready"}</span>
          </div>

          <div class="studio-pipeline-list">
            ${steps.map(step => {
              const showAutoFill = step.id === "ollama" && step.status === "attention";
              const afProvider = state.settings.autoFillProvider || "auto";
              const afNeedsConsent = afProvider !== "ollama";
              const cloudMap = state.cloud?.providers || {};
              return `
              <div class="studio-pipe-step${showAutoFill ? " has-autofill" : ""}">
                <div>
                  <div class="studio-pipe-label">${esc(step.label)}</div>
                  <div class="studio-pipe-note">${esc(step.note)}</div>
                  ${showAutoFill ? `
                    <div class="studio-autofill-bar">
                      <select id="studio-autofill-provider" class="studio-select studio-autofill-select" aria-label="AI Auto-fill Provider" ${state.busy ? "disabled" : ""}>
                        <option value="auto"${afProvider === "auto" ? " selected" : ""}>Auto (Ollama → Gemini → Groq → OpenRouter)</option>
                        <option value="ollama"${afProvider === "ollama" ? " selected" : ""}>Ollama (local${state.ollama?.available ? " · Ready" : " · Offline"})</option>
                        <option value="gemini"${afProvider === "gemini" ? " selected" : ""}>Gemini (free${cloudMap.gemini?.configured ? "" : " · Key missing"})</option>
                        <option value="groq"${afProvider === "groq" ? " selected" : ""}>Groq (free${cloudMap.groq?.configured ? "" : " · Key missing"})</option>
                        <option value="openrouter"${afProvider === "openrouter" ? " selected" : ""}>OpenRouter (:free${cloudMap.openrouter?.configured ? "" : " · Key missing"})</option>
                      </select>
                      ${afNeedsConsent ? `
                        <label class="studio-autofill-consent">
                          <input type="checkbox" id="studio-autofill-consent"${state.settings.cloudConsent ? " checked" : ""}${state.busy ? " disabled" : ""}>
                          Allow sending lesson text to selected free cloud AI
                        </label>
                      ` : ""}
                      <button type="button" class="studio-btn studio-btn-primary studio-autofill-btn" id="studio-autofill-run-btn" ${state.busy ? "disabled" : ""}>Auto-fill &amp; Generate</button>
                    </div>
                  ` : ""}
                </div>
                <span class="studio-pipe-status is-${esc(step.status)}">${statusText(step.status)}</span>
              </div>
            `;
            }).join("")}
          </div>

          <div class="studio-qa-banner ${qaPassed ? "" : "is-warn"}">
            <strong>${qaPassed ? "✓ Video QA passed" : "Quality Check Status"}</strong>
            <p>${esc(qaSummary)}</p>
          </div>

          ${review ? `<div class="studio-qa-banner ${exceptions || review.decision !== "checks_passed" ? "is-warn" : ""}">
            <strong>Last source review · ${esc(review.decision.replaceAll("_", " "))}</strong>
            <p>${exceptions} exceptions · ${esc(review.mode || "Rebuild to refresh")}</p>
            <button type="button" id="studio-review-findings" class="studio-btn">Open Advanced Content Editor</button>
          </div>` : ""}
          <button type="button" class="studio-btn studio-btn-primary" id="studio-to-stage3-btn" style="width:100%">
            Continue to Review &amp; Publish →
          </button>
        </section>
      </div>
    `;
  }

  function renderStage3() {
    const pv = state.publishPreview;
    const ser = currentSeries();
    const top = currentTopic();
    const title = pv?.title || top?.title || "";
    const description = pv?.description || "";
    const visibility = pv?.visibility || "unlisted";
    const playlist = pv?.playlist || ser?.title || "";
    const thumbUrl = pv?.thumbnail_url || top?.thumbnail_url;
    const checklist = pv?.checklist || [
      { label: "Preview video rendered", passed: Boolean(top?.has_video) },
      { label: "Video QA passed (audio, sync, visuals)", passed: Boolean(top?.qa_passed) },
      { label: "Syllabus objective & MCQ order verified", passed: true },
    ];
    const lockNotice = pv?.lock_notice || "Approve & Publish stay locked until you explicitly enable publishing. Nothing uploads automatically.";

    return `
      <div class="studio-grid studio-grid-even">
        <section class="studio-card" aria-label="YouTube Publish Details">
          <div class="studio-card-head">
            <h2 class="studio-card-title">YouTube Publish Details</h2>
            <span class="studio-card-sub">Auto-generated · Editable</span>
          </div>

          <div class="studio-field">
            <label for="studio-yt-title">Video Title</label>
            <input type="text" class="studio-input" id="studio-yt-title" value="${esc(title)}">
          </div>

          <div class="studio-field">
            <label for="studio-yt-desc">Description</label>
            <textarea class="studio-textarea" id="studio-yt-desc" rows="7">${esc(description)}</textarea>
          </div>

          <div class="studio-field">
            <label for="studio-yt-visibility">Visibility &amp; Playlist</label>
            <select class="studio-select" id="studio-yt-visibility">
              <option value="unlisted"${visibility === "unlisted" ? " selected" : ""}>Unlisted (Review First) · ${esc(playlist)}</option>
              <option value="private"${visibility === "private" ? " selected" : ""}>Private · ${esc(playlist)}</option>
            </select>
          </div>
        </section>

        <section class="studio-card" aria-label="Thumbnail &amp; Signoff">
          <div class="studio-card-head">
            <h2 class="studio-card-title">Thumbnail &amp; Signoff</h2>
            <span class="studio-card-sub">Ready for your review</span>
          </div>

          <div class="studio-thumb-box ${thumbUrl ? "has-img" : ""}">
            ${thumbUrl
              ? `<img src="${esc(thumbUrl)}" alt="Video thumbnail preview">`
              : `<span class="studio-thumb-chip">${esc((ser?.class_label || "Scholarship") + " · " + (ser?.subject || "Lesson"))}</span>
                 <div class="studio-thumb-title">${esc(pv?.topic_title || top?.title || "Lesson Preview")}</div>
                 <div class="studio-thumb-foot">Topic ${esc(pv?.code || top?.code || "")} · Concept + Exam MCQs</div>`}
          </div>

          <ul class="studio-checklist">
            ${checklist.map(item => `
              <li>
                <span class="studio-check-icon ${item.passed ? "is-pass" : "is-wait"}">${item.passed ? "✓" : "○"}</span>
                <span>${esc(item.label)}</span>
              </li>
            `).join("")}
          </ul>

          <div class="studio-lock-box" id="studio-lock-notice">
            🔒 ${esc(lockNotice)}
          </div>

          <div class="studio-locked-actions">
            <button type="button" class="studio-btn" id="studio-approve-btn" disabled title="Locked until publishing is enabled">Approve &amp; Signoff (Locked)</button>
            <button type="button" class="studio-btn" id="studio-publish-btn" disabled title="Locked until publishing is enabled">Publish to YouTube</button>
          </div>
        </section>
      </div>
    `;
  }

  function renderDialogs() {
    const langOpts = state.languages.map(l => `<option value="${esc(l.key)}">${esc(l.label)}</option>`).join("");
    return `
      <dialog class="studio-dialog" id="studio-new-series-dialog" aria-labelledby="studio-new-series-title">
        <div class="studio-dialog-head">
          <h2 id="studio-new-series-title">+ New Syllabus Series</h2>
          <button type="button" class="studio-btn studio-btn-subtle" id="studio-close-series-dialog">Close</button>
        </div>
        <form id="studio-new-series-form">
          <div class="studio-form-grid">
            <div class="studio-field">
              <label for="ns-exam">Exam Name</label>
              <input class="studio-input" id="ns-exam" name="exam" placeholder="MSCE Scholarship" required>
            </div>
            <div class="studio-field">
              <label for="ns-class">Class</label>
              <input class="studio-input" id="ns-class" name="class" placeholder="Class 4" required>
            </div>
            <div class="studio-field">
              <label for="ns-paper">Paper</label>
              <input class="studio-input" id="ns-paper" name="paper" value="Paper 1" required>
            </div>
            <div class="studio-field">
              <label for="ns-subject">Subject</label>
              <input class="studio-input" id="ns-subject" name="subject" placeholder="Marathi" required>
            </div>
          </div>
          <div class="studio-field" style="margin-top:12px">
            <label for="ns-language">Language</label>
            <select class="studio-select" id="ns-language" name="language">${langOpts}</select>
          </div>
          <div class="studio-field">
            <label for="ns-syllabus">Official Syllabus PDF (optional)</label>
            <input class="studio-input" id="ns-syllabus" type="file" accept=".pdf,.txt">
          </div>
          <div class="studio-field">
            <label for="ns-textbook">Textbook PDF (optional)</label>
            <input class="studio-input" id="ns-textbook" type="file" accept=".pdf">
          </div>
          <div class="studio-field">
            <label for="ns-practice">Practice / Previous Papers PDF (optional)</label>
            <input class="studio-input" id="ns-practice" type="file" accept=".pdf" multiple>
          </div>
          <div id="ns-error" class="studio-banner is-error" hidden></div>
          <div class="studio-action-row" style="margin-top:14px;justify-content:flex-end">
            <button type="button" class="studio-btn studio-btn-subtle" id="studio-cancel-series-dialog">Cancel</button>
            <button type="submit" class="studio-btn studio-btn-primary" id="ns-submit-btn">Create Series &amp; Load Topics</button>
          </div>
        </form>
      </dialog>

      <dialog class="studio-dialog" id="studio-edit-dialog" aria-labelledby="studio-edit-title">
        <div class="studio-dialog-head">
          <h2 id="studio-edit-title">Edit Text / Tweak Style</h2>
          <button type="button" class="studio-btn studio-btn-subtle" id="studio-close-edit-dialog">Close</button>
        </div>
        <div id="studio-edit-body">Loading lesson fields…</div>
      </dialog>
    `;
  }

  async function openEditDialog() {
    const ser = currentSeries();
    const top = currentTopic();
    if (!ser || !top) return;
    const dlg = container.querySelector("#studio-edit-dialog");
    const body = container.querySelector("#studio-edit-body");
    if (!dlg || !body) return;
    body.innerHTML = "<p>Loading lesson explanations…</p>";
    dlg.showModal();

    try {
      const obj = await apiGet(`/api/v2/prep/objective?series=${encodeURIComponent(ser.series)}&episode=${encodeURIComponent(top.episode)}`);
      const tpl = obj.template || {};
      const concept = typeof tpl.concept?.explanation === "string"
        ? tpl.concept.explanation
        : (typeof tpl.concept_explanation === "string" ? tpl.concept_explanation : "");
      const mistake = typeof tpl.common_mistake?.explanation === "string"
        ? tpl.common_mistake.explanation
        : (typeof tpl.common_mistake === "string" ? tpl.common_mistake : "");
      const styleOpts = state.teachingStyles.map(st => {
        const sid = st.style_id || st.id || "";
        const sname = st.label || st.name || sid;
        return `<option value="${esc(sid)}"${sid === state.settings.teachingStyle ? " selected" : ""}>${esc(sname)}</option>`;
      }).join("");

      const aiProvider = state.settings.aiProvider || "ollama";
      const aiLabel = aiProvider === "groq" ? "Groq" : (aiProvider === "gemini" ? "Gemini" : (aiProvider === "openrouter" ? "OpenRouter" : "Ollama"));
      const aiReady = aiProvider === "ollama"
        ? Boolean(state.ollama.available)
        : Boolean(state.cloud?.providers?.[aiProvider]?.configured);
      body.innerHTML = `
        <div class="studio-field">
          <label for="ed-style">Teaching Style</label>
          <select class="studio-select" id="ed-style">
            <option value="">Auto (Recommended)</option>
            ${styleOpts}
          </select>
        </div>
        <div class="studio-field">
          <label for="ed-concept">Concept Explanation</label>
          <textarea class="studio-textarea" id="ed-concept" rows="4">${esc(concept)}</textarea>
        </div>
        <div class="studio-field">
          <label for="ed-mistake">Common Exam Mistake</label>
          <textarea class="studio-textarea" id="ed-mistake" rows="3">${esc(mistake)}</textarea>
        </div>
        <div id="ed-msg" class="studio-banner" hidden></div>
        <div class="studio-action-row" style="margin-top:12px;justify-content:space-between">
          <button type="button" class="studio-btn" id="ed-ollama-btn" ${aiReady ? "" : "disabled"}>Auto-fill with ${aiLabel}</button>
          <div class="studio-action-row">
            <button type="button" class="studio-btn studio-btn-subtle" id="ed-open-admin-prep">Full Editor (Admin)</button>
            <button type="button" class="studio-btn studio-btn-primary" id="ed-save-btn">Save &amp; Regenerate</button>
          </div>
        </div>
      `;

      body.querySelector("#ed-open-admin-prep")?.addEventListener("click", () => {
        dlg.close();
        const key = `${encodeURIComponent(ser.series)}/${encodeURIComponent(top.episode)}`;
        openAdmin("prep", key);
      });

      body.querySelector("#ed-ollama-btn")?.addEventListener("click", async () => {
        const msg = body.querySelector("#ed-msg");
        const provider = state.settings.aiProvider || "ollama";
        if (provider !== "ollama") {
          const pname = provider === "gemini" ? "Google Gemini (Free Tier)" : (provider === "openrouter" ? "OpenRouter (Free Tier)" : "Groq (Free Tier)");
          const ok = window.confirm(
            `Send this topic's prompt to ${pname} to draft missing explanations?\nDrafted text will stay marked 'Needs teacher review'.`
          );
          if (!ok) return;
        }
        msg.hidden = false;
        msg.className = "studio-banner is-info";
        msg.textContent = provider === "ollama"
          ? "Drafting missing explanations with local Ollama…"
          : `Drafting missing explanations with ${provider === "gemini" ? "Gemini Free Tier" : (provider === "openrouter" ? "OpenRouter Free Tier" : "Groq Free Tier")}…`;
        try {
          const filled = provider === "ollama"
            ? await apiPost("/api/v2/prep/ollama-fill", {
              series: ser.series,
              episode: top.episode,
              model: state.settings.ollamaModel || undefined,
            })
            : await apiPost("/api/v2/prep/cloud-fill", {
              series: ser.series,
              episode: top.episode,
              provider,
              consent: true,
            });
          const nt = filled.template || {};
          const nc = typeof nt.concept?.explanation === "string"
            ? nt.concept.explanation
            : (typeof nt.concept_explanation === "string" ? nt.concept_explanation : "");
          const nm = typeof nt.common_mistake?.explanation === "string"
            ? nt.common_mistake.explanation
            : (typeof nt.common_mistake === "string" ? nt.common_mistake : "");
          if (nc) body.querySelector("#ed-concept").value = nc;
          if (nm) body.querySelector("#ed-mistake").value = nm;
          msg.className = "studio-banner is-success";
          msg.textContent = `Drafted missing fields with ${aiLabel}. Review and click Save & Regenerate.`;
        } catch (err) {
          msg.className = "studio-banner is-error";
          msg.textContent = err.message || `${aiLabel} auto-fill failed.`;
        }
      });

      body.querySelector("#ed-save-btn")?.addEventListener("click", async () => {
        const msg = body.querySelector("#ed-msg");
        state.settings.teachingStyle = body.querySelector("#ed-style").value;
        const edits = {};
        const cVal = body.querySelector("#ed-concept").value.trim();
        const mVal = body.querySelector("#ed-mistake").value.trim();
        if (cVal) edits["concept.explanation"] = cVal;
        if (mVal) edits["common_mistake.explanation"] = mVal;
        try {
          if (Object.keys(edits).length) {
            await apiPost("/api/v2/prep/edits", { series: ser.series, episode: top.episode, edits });
          }
          dlg.close();
          await openStage2(ser.series, top.episode, { runMode: "regenerate" });
        } catch (err) {
          msg.hidden = false;
          msg.className = "studio-banner is-error";
          msg.textContent = err.message || "Could not save edits.";
        }
      });
    } catch (err) {
      body.innerHTML = `<div class="studio-banner is-error">${esc(err.message || "Could not load topic.")}</div>`;
    }
  }

  function bindEvents() {
    container.querySelector("#studio-theme-toggle")?.addEventListener("click", () => {
      const adminToggle = document.getElementById("theme-toggle");
      if (adminToggle) {
        adminToggle.click();
      } else {
        const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
        document.documentElement.dataset.theme = next;
        try { localStorage.setItem("vlp-theme", next); } catch { /* Session only. */ }
      }
      render();
    });

    container.querySelector("#studio-refresh-btn")?.addEventListener("click", async () => {
      const btn = container.querySelector("#studio-refresh-btn");
      if (btn) { btn.disabled = true; btn.textContent = "Scanning…"; }
      try {
        await refreshSeries(true, true);
        setBanner("Sources re-scanned and cache refreshed.", "success");
      } catch (err) {
        setBanner(err?.message || "Refresh failed.", "error");
      }
      render();
    });

    container.querySelector("#studio-topic-search")?.addEventListener("input", e => {
      state.searchQuery = e.target.value;
      const pos = e.target.selectionStart;
      render();
      const input = container.querySelector("#studio-topic-search");
      if (input) {
        input.focus();
        if (typeof pos === "number") input.setSelectionRange(pos, pos);
      }
    });

    container.querySelectorAll("[data-topic-filter]").forEach(btn => {
      btn.addEventListener("click", () => {
        state.statusFilter = btn.dataset.topicFilter || "all";
        render();
      });
    });

    container.querySelectorAll("[data-select-topic]").forEach(row => {
      row.addEventListener("click", e => {
        if (e.target.closest("[data-run-topic]")) return;
        state.selectedEpisode = row.dataset.selectTopic || "";
        render();
      });
    });

    container.querySelector("#studio-admin-btn")?.addEventListener("click", () => {
      clearPoll();
      openAdmin("board");
    });

    container.querySelector("#studio-ollama-pill")?.addEventListener("click", async event => {
      event.currentTarget.disabled = true;
      await refreshOllama();
      if (isActive()) render();
    });
    container.querySelector("#studio-settings-btn")?.addEventListener("click", () => {
      state.settingsOpen = !state.settingsOpen;
      const pop = container.querySelector("#studio-settings-popover");
      const btn = container.querySelector("#studio-settings-btn");
      if (pop) pop.hidden = !state.settingsOpen;
      if (btn) btn.setAttribute("aria-expanded", String(state.settingsOpen));
    });

    container.querySelector("#studio-style-select")?.addEventListener("change", e => {
      state.settings.teachingStyle = e.target.value;
    });

    container.querySelector("#studio-visual-engine")?.addEventListener("change", e => {
      state.settings.visualEngine = e.target.value;
      try { localStorage.setItem("vlp-visual-engine", e.target.value); } catch { /* Session only. */ }
      render();
    });

    container.querySelector("#studio-ai-provider")?.addEventListener("change", e => {
      state.settings.aiProvider = e.target.value;
      try { localStorage.setItem("vlp-ai-provider", e.target.value); } catch { /* Session only. */ }
      render();
    });

    container.querySelector("#studio-ollama-toggle")?.addEventListener("change", e => {
      state.settings.useOllama = Boolean(e.target.checked);
    });

    container.querySelector("#studio-model-select")?.addEventListener("change", e => {
      state.settings.ollamaModel = e.target.value;
      state.pullMessage = "";
      render();
    });

    container.querySelector("#studio-install-model-btn")?.addEventListener("click", async () => {
      const model = state.settings.ollamaModel || state.ollama.recommended_model || "";
      const meta = state.ollama.catalog.find(item => item.name === model);
      if (!model || state.pullingModel) return;
      const sizeText = meta?.size_hint ? ` (${meta.size_hint})` : "";
      const ok = window.confirm(
        `Download and install local Ollama model '${model}'${sizeText} on this computer?`
      );
      if (!ok) return;
      state.pullingModel = model;
      state.pullMessage = `Downloading '${model}' via local Ollama… this may take a few minutes.`;
      render();
      try {
        const res = await apiPost("/api/ollama/pull", { model, consent: true });
        state.pullMessage = res.message || `Model '${model}' installed.`;
        if (res.ollama) {
          state.ollama = {
            available: Boolean(res.ollama.available),
            models: Array.isArray(res.ollama.models) ? res.ollama.models : [],
            catalog: Array.isArray(res.ollama.catalog) ? res.ollama.catalog : [],
            recommended_model: String(res.ollama.recommended_model || ""),
          };
        } else {
          await refreshOllama();
        }
        state.settings.ollamaModel = model;
      } catch (err) {
        state.pullMessage = err?.message || `Could not install '${model}'.`;
      } finally {
        state.pullingModel = "";
        render();
      }
    });

    container.querySelector("#studio-mcq-verifier")?.addEventListener("input", e => {
      state.verifierName = e.target.value || "";
    });

    container.querySelector("#studio-mcq-confirm-btn")?.addEventListener("click", async () => {
      const ser = currentSeries();
      const top = currentTopic();
      if (!ser || !top) return;
      const verifier = String(container.querySelector("#studio-mcq-verifier")?.value || "").trim();
      if (!verifier) {
        setBanner("Enter your name in 'Verified by' to confirm the MCQ answer(s).", "info");
        render();
        return;
      }
      state.verifierName = verifier;
      const confirmations = [];
      container.querySelectorAll("[data-mcq-index]").forEach(card => {
        const idx = Number(card.dataset.mcqIndex);
        const checked = card.querySelector("input[type='radio']:checked");
        const qEl = card.querySelector("textarea[data-mcq-q]");
        if (Number.isInteger(idx) && checked) {
          const entry = { index: idx, answer: Number(checked.value) };
          if (qEl && String(qEl.value || "").trim()) {
            entry.q = String(qEl.value).trim();
          }
          confirmations.push(entry);
        }
      });
      state.busy = true;
      setBanner("Saving confirmation and starting video render…", "info");
      render();
      try {
        const res = await apiPost("/api/studio/topics/confirm-mcqs", {
          series: ser.series,
          episode: top.episode,
          verified_by: verifier,
          confirmations,
        });
        if (!isActive()) return;
        if (res.topic) state.topicStatus = res.topic;
        state.busy = false;
        const mode = (state.topicStatus?.has_video ?? top.has_video) ? "regenerate" : "generate";
        openStage2(ser.series, top.episode, { runMode: mode });
      } catch (err) {
        state.busy = false;
        setBanner(err.message || "Could not confirm MCQ answers.", "error");
        render();
      }
    });

    container.querySelector("#studio-autofill-provider")?.addEventListener("change", e => {
      state.settings.autoFillProvider = e.target.value || "auto";
      render();
    });

    container.querySelector("#studio-autofill-consent")?.addEventListener("change", e => {
      state.settings.cloudConsent = Boolean(e.target.checked);
    });

    container.querySelector("#studio-autofill-run-btn")?.addEventListener("click", () => {
      const ser = currentSeries();
      const top = currentTopic();
      if (!ser || !top) return;
      const afProvider = state.settings.autoFillProvider || "auto";
      if (afProvider !== "ollama" && !state.settings.cloudConsent && afProvider !== "auto") {
        setBanner("Please check the consent box before sending lesson text to a cloud AI provider.", "info");
        render();
        return;
      }
      state.settings.useOllama = true;
      const mode = (state.topicStatus?.has_video ?? top.has_video) ? "regenerate" : "generate";
      openStage2(ser.series, top.episode, { runMode: mode });
    });

    container.querySelector("#studio-fix-retry-ai-btn")?.addEventListener("click", () => {
      const ser = currentSeries();
      const top = currentTopic();
      if (!ser || !top) return;
      state.settings.useOllama = true;
      openStage2(ser.series, top.episode, { runMode: "regenerate" });
    });

    container.querySelector("#studio-fix-save-btn")?.addEventListener("click", async () => {
      const ser = currentSeries();
      const top = currentTopic();
      if (!ser || !top) return;
      const edits = {};
      container.querySelectorAll("[data-fix-field]").forEach(el => {
        const key = el.dataset.fixField || "";
        const val = String(el.value || "").trim();
        if (!key || !val) return;
        edits[key] = /^\d+(?:\s*,\s*\d+)+$/.test(val)
          ? val.split(",").map(s => Number(s.trim()))
          : (/^\d+$/.test(val) && key.endsWith(".answer") ? Number(val) : val);
      });
      if (!Object.keys(edits).length) {
        setBanner("Enter a value for at least one unresolved field before saving.", "info");
        render();
        return;
      }
      try {
        await apiPost("/api/v2/prep/save", {
          series: ser.series,
          episode: top.episode,
          edits,
          reviewer: "studio",
        });
        state.unresolvedFields = [];
        openStage2(ser.series, top.episode, { runMode: "regenerate" });
      } catch (err) {
        setBanner(err?.message || "Could not save inline fix.", "error");
        render();
      }
    });

    container.querySelectorAll("[data-step]").forEach(btn => {
      btn.addEventListener("click", () => {
        const step = Number(btn.dataset.step);
        if (step === 1) {
          clearPoll();
          state.stage = 1;
          render();
        } else if (step === 2) {
          const ser = currentSeries();
          const top = currentTopic();
          if (ser && top) openStage2(ser.series, top.episode);
        } else if (step === 3) {
          openStage3();
        }
      });
    });

    container.querySelectorAll("[data-series]").forEach(btn => {
      btn.addEventListener("click", () => {
        state.selectedSeriesKey = btn.dataset.series || "";
        const ser = currentSeries();
        if (ser) {
          state.selectedEpisode = ser.topics?.[0]?.episode || "";
          if (!state.settings.teachingStyle) {
            state.settings.teachingStyle = ser.recommended_teaching_style || "";
          }
        }
        render();
      });
    });

    container.querySelectorAll("[data-run-topic]").forEach(btn => {
      btn.addEventListener("click", () => {
        const ser = currentSeries();
        if (!ser) return;
        const ep = btn.dataset.runTopic || "";
        const hasVid = btn.dataset.hasVideo === "1";
        openStage2(ser.series, ep, { runMode: hasVid ? null : "generate" });
      });
    });

    container.querySelector("#studio-new-series-btn")?.addEventListener("click", () => {
      container.querySelector("#studio-new-series-dialog")?.showModal();
    });

    const closeSeriesDlg = () => container.querySelector("#studio-new-series-dialog")?.close();
    container.querySelector("#studio-close-series-dialog")?.addEventListener("click", closeSeriesDlg);
    container.querySelector("#studio-cancel-series-dialog")?.addEventListener("click", closeSeriesDlg);
    container.querySelector("#studio-close-edit-dialog")?.addEventListener("click", () => {
      container.querySelector("#studio-edit-dialog")?.close();
    });

    container.querySelector("#studio-new-series-form")?.addEventListener("submit", async e => {
      e.preventDefault();
      const errBox = container.querySelector("#ns-error");
      const submitBtn = container.querySelector("#ns-submit-btn");
      errBox.hidden = true;
      submitBtn.disabled = true;
      submitBtn.textContent = "Creating series…";
      try {
        const files = [];
        const addFiles = async (inputId, kind) => {
          const input = container.querySelector(inputId);
          for (const file of (input?.files || [])) {
            files.push({
              kind,
              filename: file.name,
              content_base64: await fileToBase64(file),
            });
          }
        };
        await addFiles("#ns-syllabus", "syllabus");
        await addFiles("#ns-textbook", "textbook");
        await addFiles("#ns-practice", "practice-papers");

        const examName = container.querySelector("#ns-exam").value.trim();
        const res = await apiPost("/api/studio/series/create", {
          exam: examName,
          exam_name: examName,
          class: container.querySelector("#ns-class").value.trim(),
          paper: container.querySelector("#ns-paper").value.trim(),
          subject: container.querySelector("#ns-subject").value.trim(),
          language: container.querySelector("#ns-language").value,
          files,
        });
        closeSeriesDlg();
        await refreshSeries(false);
        if (res.series) state.selectedSeriesKey = res.series;
        setBanner(res.message || "Series created.", "success");
        render();
      } catch (err) {
        errBox.hidden = false;
        errBox.textContent = err.message || "Could not create series.";
      } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = "Create Series & Load Topics";
      }
    });

    container.querySelector("#studio-review-findings")?.addEventListener("click", () => {
      const ser = currentSeries(), top = currentTopic();
      if (ser && top) openAdmin("prep", ser.series + "/" + top.episode);
    });
    container.querySelector("#studio-edit-drawer-btn")?.addEventListener("click", openEditDialog);

    container.querySelector("#studio-regenerate-btn")?.addEventListener("click", () => {
      const ser = currentSeries();
      const top = currentTopic();
      if (ser && top) openStage2(ser.series, top.episode, { runMode: "regenerate" });
    });

    container.querySelector("#studio-to-stage3-btn")?.addEventListener("click", openStage3);
  }

  function render() {
    if (!isActive()) return;
    const bannerLink = state.banner?.linkHref && state.banner?.linkLabel
      ? ` <a class="studio-banner-link" href="${esc(state.banner.linkHref)}">${esc(state.banner.linkLabel)}</a>`
      : "";
    const bannerHtml = state.banner
      ? `<div class="studio-banner is-${esc(state.banner.type)}" role="status">${esc(state.banner.text)}${bannerLink}</div>`
      : "";
    const selected = currentTopic();
    if (state.stage === 1 && selected?.has_video && selected !== qaTopic) {
      selected.qa_passed = false;
      selected.qa_pending = true;
    }
    const stageHtml = state.stage === 1 ? renderStage1() : state.stage === 2 ? renderStage2() : renderStage3();
    container.innerHTML = `
      <div class="studio-shell" data-studio-stage="${state.stage}">
        ${renderHeader()}
        ${renderStepper()}
        <div class="studio-body">
          ${bannerHtml}
          ${stageHtml}
        </div>
        ${renderDialogs()}
      </div>
    `;
    bindEvents();
    syncSelectedQA();
  }

  // Initial load: never leave the UI stuck on "Loading…" if an endpoint fails or times out.
  async function loadInitial(reads) {
    container.innerHTML = '<div class="studio-shell"><div class="studio-body"><div class="studio-banner">Loading VLP Lesson Studio…</div></div></div>';
    try {
      await refreshSeries(false, !!options.choice?.refresh, reads);
    } catch (err) {
      if (!isActive()) return;
      const msg = esc(err?.message || "Could not load series from the local server.");
      container.innerHTML = `
        <div class="studio-shell">
          <div class="studio-body">
            <div class="studio-banner is-error" role="alert">
              <strong>Could not load VLP Lesson Studio:</strong> ${msg}
              <div style="margin-top:8px;font-size:13px;opacity:0.9">If you pulled new updates while VLP was running, stop and restart <code>vlp dashboard</code>.</div>
            </div>
            <button type="button" class="btn btn-primary" id="studio-retry-load">Retry</button>
          </div>
        </div>
      `;
      container.querySelector("#studio-retry-load")?.addEventListener("click", () => { void loadInitial(); });
      return;
    }
    if (!isActive()) return;
    render();
    void (async () => {
      try {
        const cap = await apiGet("/api/v2/capabilities");
        if (!isActive()) return;
        if (cap && cap.visual_engines) state.visualEngines = cap.visual_engines;
        const savedEngine = localStorage.getItem("vlp-visual-engine");
        if (savedEngine === "auto" || savedEngine === "pillow_ffmpeg" || savedEngine === "hyperframes" || savedEngine === "manim") {
          state.settings.visualEngine = savedEngine;
        }
        if (state.settingsOpen) render();
      } catch { /* Optional capability endpoint. */ }
    })();
  }

  await loadInitial(options.choice?.reads);
}
