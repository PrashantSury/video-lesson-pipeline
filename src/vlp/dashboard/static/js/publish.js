// Guarded publishing panel. The server decides eligibility; this module only renders text nodes.
const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};

const RISK = "Publishing sends approved videos to your YouTube channel. Enable it only while you are uploading; "
  + "any local program that can read this page can use its token.";

function csrfToken() {
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content;
  return csrf && csrf !== "__VLP_CSRF_TOKEN__" ? csrf : "";
}

async function readJson(response) {
  const text = await response.text();
  let data = {};
  try { data = JSON.parse(text); } catch { data = {}; }
  return {ok: response.ok, status: response.status, data};
}

async function post(path, fields) {
  const csrf = csrfToken();
  if (!csrf) throw new Error("Reload the dashboard to refresh its security token.");
  const response = await fetch(path, {
    method: "POST",
    headers: {"Content-Type": "application/x-www-form-urlencoded"},
    body: new URLSearchParams({token: csrf, ...fields}),
  });
  const result = await readJson(response);
  if (!result.ok) throw new Error(result.data.error || "Publishing request failed.");
  return result.data;
}

function settingsLines(info) {
  const lines = [];
  const channel = info.channel || {};
  lines.push("Channel: " + (channel.handle || channel.channel_id || "not set"));
  lines.push("Audience: " + (info.made_for_kids ? "made for kids" : "not made for kids"));
  if (info.privacy) lines.push("Privacy: " + info.privacy);
  else if (info.default_privacy) lines.push("Default privacy: " + info.default_privacy);
  lines.push("Playlist: " + (info.playlist ? (info.playlist.title || info.playlist.id) : "none"));
  const quota = info.quota;
  if (quota) {
    let text = `Quota today (${quota.day}, Pacific): ${quota.units_used}/${quota.unit_limit} units, `
      + `${quota.inserts_used}/${quota.insert_limit} uploads`;
    if (quota.estimated_units != null) text += ` · this upload about ${quota.estimated_units} units`;
    lines.push(text);
  }
  return lines;
}

export function publishPanel(series, selectedEpisodes) {
  const section = el("section", null, "planner-publish");
  section.id = "planner-publish";
  section.setAttribute("aria-labelledby", "planner-publish-heading");
  const heading = el("h2", "Publish to YouTube");
  heading.id = "planner-publish-heading";
  const state = el("p", "Checking whether publishing is enabled…", "publish-state");
  state.setAttribute("role", "status");
  const policy = el("p", "Only videos a human approved in a terminal can be uploaded, as private or unlisted. "
    + "Approval, signoff, figure checks and YouTube sign-in stay in the terminal.", "publish-policy");
  const settingsBox = el("div", null, "publish-settings");
  const rights = el("p", "", "publish-rights");

  const form = document.createElement("form");
  form.className = "publish-form";
  form.id = "publish-form";
  const privacyLabel = el("label", "Privacy");
  privacyLabel.htmlFor = "publish-privacy";
  const privacy = document.createElement("select");
  privacy.id = "publish-privacy";
  privacy.className = "select";
  privacyLabel.append(privacy);
  const many = el("button", "Upload selected approved videos", "btn btn-primary");
  many.type = "submit";
  many.id = "publish-preview-selected";
  const one = el("button", "Upload one approved video", "btn");
  one.type = "button";
  one.id = "publish-preview-one";
  const inspect = el("button", "Inspect results", "btn");
  inspect.type = "button";
  inspect.id = "publish-inspect";
  form.append(privacyLabel, many, one, inspect);

  const preview = el("div", null, "publish-preview");
  preview.id = "publish-preview";
  const jobs = el("div", null, "publish-jobs");
  jobs.id = "publish-jobs";
  section.append(heading, state, policy, settingsBox, rights, form, preview, jobs);

  const controls = [privacy, many, one, inspect];
  let enabled = false;
  let pollTimer = null;

  function setDisabled(disabled) {
    for (const control of controls) control.disabled = disabled;
  }

  function showError(message) {
    state.textContent = message;
    state.setAttribute("role", "alert");
  }

  function renderSettings(info) {
    settingsBox.replaceChildren(...settingsLines(info).map(line => el("p", line)));
    rights.textContent = (info.rights_reminder || "Textbook reuse terms are your responsibility.")
      + (info.rights_licence_no ? ` Rights licence: ${info.rights_licence_no}.` : "");
  }

  function renderJobs(list) {
    jobs.replaceChildren();
    if (!list.length) {
      jobs.append(el("p", "No dashboard uploads yet.", "planner-empty"));
      return;
    }
    let active = false;
    for (const job of list) {
      active = active || job.status === "queued" || job.status === "running";
      const card = el("section", null, "publish-job");
      card.append(el("strong", `Upload job · ${job.privacy} · ${job.status}`));
      for (const result of job.results || []) {
        const line = el("small", `${result.episode}: ${result.status}` + (result.message ? ` · ${result.message}` : ""));
        if (result.url) {
          line.append(document.createTextNode(" · "));
          const link = el("a", "View on YouTube");
          link.href = result.url;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          line.append(link);
        }
        card.append(line);
        if (result.terminal_command && result.status === "interrupted") {
          card.append(el("code", result.terminal_command, "publish-command"));
        }
      }
      if (job.retry_possible) {
        const retry = el("button", "Retry eligible failed uploads", "btn");
        retry.type = "button";
        retry.dataset.job = job.id;
        retry.disabled = !enabled;
        retry.addEventListener("click", () => void runPreview("/api/publish/retry", {job: job.id}));
        card.append(retry);
      }
      jobs.append(card);
    }
    if (active && section.isConnected) {
      if (pollTimer !== null) window.clearTimeout(pollTimer);
      pollTimer = window.setTimeout(() => { pollTimer = null; void refresh(); }, 10000);
    }
  }

  function renderPreview(report) {
    preview.replaceChildren();
    preview.append(el("h3", "Upload metadata preview"));
    for (const line of settingsLines(report)) preview.append(el("p", line));
    preview.append(el("p", report.rights_reminder
      + (report.rights_licence_no ? ` Rights licence: ${report.rights_licence_no}.` : ""), "publish-rights"));
    const good = el("ul", null, "publish-eligible");
    for (const item of report.eligible) good.append(el("li", `${item.episode}: ${item.title || "(untitled)"}`));
    const bad = el("ul", null, "publish-ineligible");
    for (const item of report.ineligible) {
      const row = el("li", `${item.episode}: ` + item.reasons.join(" "));
      bad.append(row);
    }
    preview.append(el("p", `Eligible: ${report.eligible.length} · Not eligible: ${report.ineligible.length}`));
    if (report.eligible.length) preview.append(good);
    if (report.ineligible.length) preview.append(bad);
    if (!report.nonce) {
      preview.append(el("p", "Nothing selected can be uploaded. Fix the reasons above in a terminal, then preview again."));
      return;
    }
    const confirm = document.createElement("form");
    confirm.className = "publish-confirm";
    confirm.id = "publish-confirm";
    const label = el("label", `Type ${report.confirmation_phrase} to confirm`);
    label.htmlFor = "publish-confirmation";
    const input = document.createElement("input");
    input.id = "publish-confirmation";
    input.autocomplete = "off";
    input.maxLength = 40;
    label.append(input);
    const submit = el("button", "Confirm upload", "btn btn-primary");
    submit.type = "submit";
    submit.disabled = true;
    input.addEventListener("input", () => { submit.disabled = input.value.trim() !== report.confirmation_phrase; });
    confirm.append(label, submit, el("small", `This confirmation expires in ${Math.round(report.expires_in / 60)} minutes and works once.`));
    confirm.addEventListener("submit", async event => {
      event.preventDefault();
      submit.disabled = true;
      try {
        const result = await post("/api/publish/start", {nonce: report.nonce, confirmation: input.value.trim()});
        state.textContent = `Upload job ${result.id} queued.`;
        state.setAttribute("role", "status");
        preview.replaceChildren();
        await refresh();
      } catch (error) {
        showError(error.message || "Upload could not start. Preview again.");
      }
    });
    preview.append(confirm);
    input.focus?.();
  }

  async function runPreview(path, fields) {
    if (!enabled) return;
    state.textContent = "Checking eligibility (dry run, nothing is uploaded)…";
    state.setAttribute("role", "status");
    try {
      const report = await post(path, fields);
      renderPreview(report);
      state.textContent = "Review the preview, then type the confirmation.";
    } catch (error) {
      preview.replaceChildren();
      showError(error.message || "Preview failed.");
    }
  }

  function previewSelected(onlyOne) {
    const episodes = selectedEpisodes();
    if (!episodes.length) {
      showError("Select approved episodes in the production order first.");
      return;
    }
    if (onlyOne && episodes.length !== 1) {
      showError("Select exactly one episode to upload one video.");
      return;
    }
    void runPreview("/api/publish/preview", {series, episodes: JSON.stringify(episodes), privacy: privacy.value});
  }

  async function refresh() {
    try {
      const response = await fetch("/api/publish/status?series=" + encodeURIComponent(series));
      const result = await readJson(response);
      if (!section.isConnected) return;
      if (result.status === 403 && result.data.enabled === false) {
        enabled = false;
        section.classList.add("publish-disabled");
        state.textContent = (result.data.error || "Publishing is disabled.") + " " + RISK;
        setDisabled(true);
        return;
      }
      if (!result.ok) throw new Error(result.data.error || "Publishing status unavailable.");
      enabled = true;
      section.classList.remove("publish-disabled");
      setDisabled(false);
      if (!privacy.options.length) {
        for (const value of result.data.privacy_options || []) {
          const option = el("option", value);
          option.value = value;
          option.selected = value === result.data.default_privacy;
          privacy.append(option);
        }
      }
      renderSettings(result.data);
      renderJobs(result.data.jobs || []);
      if (state.textContent.startsWith("Checking whether")) {
        state.textContent = "Publishing is enabled. Select approved episodes, then preview.";
      }
    } catch (error) {
      showError(error.message || "Publishing status unavailable.");
    }
  }

  setDisabled(true);
  form.addEventListener("submit", event => {
    event.preventDefault();
    previewSelected(false);
  });
  one.addEventListener("click", () => previewSelected(true));
  inspect.addEventListener("click", () => void refresh());
  void refresh();
  return section;
}
