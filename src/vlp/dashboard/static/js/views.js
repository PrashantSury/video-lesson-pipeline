import { listControls, listState, selectionMap } from "./list-controls.js";
import { bindPlaybackSpeed, playbackSpeedControl } from "./playback-speed.js";

const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};

const link = (label, href) => {
  const a = el("a", label);
  a.href = href;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  return a;
};

async function read(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error();
  return res.json();
}

export async function showDetails(ep, key) {
  const drawer = el("dialog", null, "episode-drawer");
  const close = el("button", "Close", "btn");
  close.onclick = () => drawer.close();
  drawer.onclose = () => drawer.remove();
  const body = el("section", "Loading details…");
  drawer.setAttribute("aria-label", "Episode details");
  drawer.append(close, el("h2", ep.topic), el("code", ep.series + " / " + ep.id), body);
  document.body.append(drawer);
  drawer.showModal();
  try {
    const data = await read("/api/details/" + key);
    body.replaceChildren(el("h3", (data.imported ? "Imported · " : "") + data.state));
    body.append(el("p", ep.drift ? "Lesson changed since scripting." :
      ep.drift === false ? "Lesson matches the recorded hash." : "Lesson comparison unavailable."));
    if (data.error) body.append(el("p", "Workflow error: " + data.error, "drift"));
    for (const [label, values] of [["Metadata", data.metadata], ["Recorded hashes", data.hashes]]) {
      body.append(el("h3", label));
      if (!Object.keys(values).length) body.append(el("p", "Unavailable"));
      for (const [name, value] of Object.entries(values)) body.append(el("p", name + " · " + value));
    }
    body.append(el("h3", "Available files"));
    if (!data.assets.length) body.append(el("p", "No preview files available."));
    for (const name of data.assets) body.append(link(name, "/api/preview/" + key + "/" + encodeURIComponent(name)));
    body.append(el("h3", "Open review items · " + data.review.length));
    for (const item of data.review) body.append(el("p", item));
    body.append(el("h3", "State history"));
    for (const h of data.history.slice().reverse()) body.append(el("p", h.at + " · " + (h.from || "New") + " → " + h.to));
  } catch {
    body.textContent = "Details unavailable. Refresh the Board and retry.";
  }
}

export function showChunks(container, episodes, selected, keyOf, remember) {
  if (!episodes.length) {
    container.textContent = "No rendered episodes available.";
    return;
  }
  const select = el("select", null, "select");
  select.setAttribute("aria-label", "Rendered episode");
  for (const ep of episodes) select.add(new Option(ep.series + " / " + ep.id + " · " + ep.topic, keyOf(ep)));
  if (episodes.some(ep => keyOf(ep) === selected)) select.value = selected;
  const content = el("div");
  container.replaceChildren(select, content);
  select.onchange = async () => {
    const key = select.value;
    remember(key);
    const view = el("div", "Reading chunk manifest…");
    const old = content.querySelector("video");
    if (old) { old.pause(); old.removeAttribute("src"); old.load(); }
    content.replaceChildren(view);
    try {
      const data = await read("/api/chunks/" + key);
      if (!view.isConnected) return;
      view.replaceChildren();
      if (data.message) view.append(el("p", data.message));
      if (!data.slides.length) return;
      const base = "/api/preview/" + key + "/";
      const grid = el("div");
      grid.id = "contact-grid";
      const left = el("section");
      left.append(el("h3", "Contact sheet"), grid);
      const inspector = el("aside", null, "inspector");
      const video = el("video");
      video.controls = true;
      video.preload = "metadata";
      video.playsInline = true;
      bindPlaybackSpeed(video);
      video.src = base + "final.mp4";
      const speedControl = playbackSpeedControl(() => video);
      const title = el("h3"), flag = el("p"), script = el("p"), info = el("p");
      const theme = el("select", null, "select");
      for (const name of ["chai_hybrid", "masterji", "chalkboard", "whiteboard"]) theme.add(new Option(name, name));
      const label = el("label", "Slide card theme · preview only");
      label.append(theme);
      const themeBox = el("section", null, "theme-panel");
      themeBox.append(el("p", "Loading visual themes…"));
      const playback = el("p");
      video.onerror = () => playback.textContent = "Video unavailable. Refresh to retry.";
      inspector.append(video, speedControl.label, playback, title, info, flag, script, label, themeBox);
      const columns = el("div", null, "chunks-view");
      columns.append(left, inspector);
      view.append(columns);

      // Hydrate real registered themes, precedence, stale badge, and live gallery previews.
      const [seriesKey, epId] = key.split("/");
      void read("/api/themes?series=" + encodeURIComponent(seriesKey)).then(tdata => {
        if (!themeBox.isConnected) return;
        const catalog = Array.isArray(tdata.themes) ? tdata.themes : [];
        if (catalog.length) {
          theme.replaceChildren(...catalog.map(t => new Option(t.vibe ? `${t.name} — ${t.vibe}` : t.name, t.name)));
        }
        const epTheme = (tdata.episodes || []).find(item => item.episode === epId);
        const statusLine = el("p", null, "theme-status");
        const updateStatus = st => {
          if (!st) { statusLine.textContent = ""; return; }
          const bits = [
            `Selected: ${st.selected_theme} (${st.source})`,
            `Rendered: ${st.rendered_theme || "not recorded"}`,
          ];
          if (st.render_stale) bits.push("Stale render — re-render needed");
          if (st.needs_reapproval) bits.push("Reapproval required after re-render");
          statusLine.textContent = bits.join(" · ");
        };
        updateStatus(epTheme);
        const csrf = document.querySelector('meta[name="csrf-token"]')?.content || "";
        const postTheme = async (endpoint, payload) => {
          const res = await fetch(endpoint, {
            method: "POST",
            headers: {"Content-Type": "application/x-www-form-urlencoded"},
            body: new URLSearchParams({token: csrf, ...payload}),
          });
          const body = await res.json().catch(() => ({}));
          if (!res.ok) throw new Error(body.error || "Could not save theme.");
          return body;
        };
        const mkSelect = (placeholder, current) => {
          const sel = el("select", null, "select");
          sel.add(new Option(placeholder, ""));
          for (const t of catalog) sel.add(new Option(t.name, t.name));
          sel.value = current || "";
          return sel;
        };
        const msg = el("p", "", "theme-msg");
        msg.setAttribute("role", "status");
        const seriesSel = mkSelect("Inherit style default", tdata.series_theme);
        const seriesBtn = el("button", "Save series theme", "btn");
        seriesBtn.type = "button";
        seriesBtn.onclick = async () => {
          try {
            await postTheme("/api/themes/series", {series: seriesKey, theme: seriesSel.value});
            const fresh = await read("/api/themes?series=" + encodeURIComponent(seriesKey));
            updateStatus((fresh.episodes || []).find(item => item.episode === epId));
            msg.textContent = seriesSel.value ? `Series theme set to ${seriesSel.value}.` : "Series theme cleared.";
          } catch (err) { msg.textContent = err.message; }
        };
        const lessonSel = mkSelect("Inherit series/style", epTheme?.lesson_theme);
        const lessonBtn = el("button", "Save lesson theme", "btn");
        lessonBtn.type = "button";
        lessonBtn.onclick = async () => {
          try {
            const updated = await postTheme("/api/themes/lesson", {series: seriesKey, episode: epId, theme: lessonSel.value});
            updateStatus(updated);
            msg.textContent = lessonSel.value ? `Lesson override set to ${lessonSel.value}.` : "Lesson override cleared.";
          } catch (err) { msg.textContent = err.message; }
        };
        const gallery = el("div", null, "theme-gallery");
        for (const t of catalog) {
          const card = el("figure", null, "theme-card");
          const img = document.createElement("img");
          img.alt = `${t.name} preview`;
          img.loading = "lazy";
          img.width = 240;
          img.height = 135;
          img.src = "/api/themes/preview/" + encodeURIComponent(t.name) + "?scene=hook";
          card.append(img, el("figcaption", t.vibe ? `${t.name} · ${t.vibe}` : t.name));
          gallery.append(card);
        }
        const seriesRow = el("label", "Series theme ");
        seriesRow.append(seriesSel, seriesBtn);
        const lessonRow = el("label", "Lesson override ");
        lessonRow.append(lessonSel, lessonBtn);
        themeBox.replaceChildren(
          el("h4", "Theme management"),
          statusLine,
          seriesRow,
          lessonRow,
          msg,
          gallery,
        );
      }).catch(() => {
        if (themeBox.isConnected) themeBox.replaceChildren(el("p", "Theme settings unavailable."));
      });
      let active = 0;
      const inspect = i => {
        active = i;
        const slide = data.slides[i];
        Array.from(grid.children).forEach((btn, j) => btn.setAttribute("aria-pressed", String(i === j)));
        title.textContent = slide.title || slide.id;
        info.textContent = slide.id + " · " + slide.kind + " · " + slide.duration + " s";
        flag.textContent = slide.flags.length ? "Layout: " + slide.flags.join(", ") : "";
        script.textContent = slide.custom ? "Custom clip. Narration unavailable." : slide.narration || "No recorded narration.";
        theme.value = grid.children[i].dataset.preview || "chai_hybrid";
        if (slide.start != null && video.readyState >= 1) video.currentTime = slide.start;
      };
      video.onloadedmetadata = () => inspect(active);
      theme.onchange = () => grid.children[active].dataset.preview = theme.value;
      const sheet = new Image();
      for (const [i, slide] of data.slides.entries()) {
        const button = el("button", null, "stat-card slide");
        const canvas = el("canvas");
        canvas.width = 320;
        canvas.height = 180;
        canvas.hidden = true;
        button.append(canvas, el("strong", (i + 1) + " · " + (slide.title || slide.id)),
          el("span", (slide.start == null ? "Unaligned" : slide.start + " s") + " · " +
            (slide.custom && slide.status !== "custom" ? "custom · " : "") + slide.status));
        button.onclick = () => inspect(i);
        grid.append(button);
      }
      inspect(0);
      if (!data.sheet) {
        left.prepend(el("p", "Contact sheet unavailable."));
        return;
      }
      // qa.contact_sheet writes four 480×270 frames per row with 40 px captions.
      sheet.onload = () => {
        data.slides.forEach((slide, i) => {
          const canvas = grid.children[i].querySelector("canvas");
          const y = Math.floor(slide.cell / 4) * 310;
          if (sheet.width !== 1920 || y + 270 > sheet.height) return;
          canvas.getContext("2d").drawImage(sheet, slide.cell % 4 * 480, y, 480, 270, 0, 0, 320, 180);
          canvas.hidden = false;
        });
      };
      sheet.onerror = () => left.prepend(el("p", "Contact sheet unavailable."));
      sheet.src = base + "contact-sheet.png";
      left.append(link("Open full sheet including answer reveals", sheet.src));
    } catch {
      view.textContent = "Chunk data unavailable. Check the render and refresh.";
    }
  };
  select.onchange();
}

const QUOTA_SORTS = {
  episode: "Episode",
  title: "Title",
  status: "State",
  privacy: "Privacy",
  at: "Last transition",
};

function rowKey(row) {
  return `${row.series}/${row.id}`;
}

export function showQuota(container, data) {
  const root = el("section", null, "quota-view");
  root.append(el("h3", "Local upload usage"));
  if (data.message) root.append(el("p", data.message));
  if (data.usage) {
    const u = data.usage;
    root.append(el("p", u.day + " · Pacific time · Uploads outside this project are excluded."));
    for (const [name, used, limit] of [["API units", u.units, u.unit_limit], ["Video inserts", u.inserts, u.insert_limit]]) {
      const box = el("section", null, "stat-card");
      box.append(el("strong", name + " · " + used + " / " + limit + " · " + Math.max(0, limit - used) + " remaining"));
      if (limit > 0) {
        const bar = el("progress");
        bar.max = limit;
        bar.value = used;
        bar.setAttribute("aria-label", name);
        box.append(bar);
      }
      root.append(box);
    }
  }
  const channel = data.channel;
  if (channel) root.append(el("p", "Current defaults · " + channel.privacy + " · Made for kids: " + (channel.kids ? "Yes" : "No")));
  if (data.skipped) root.append(el("p", "Unavailable series: " + data.skipped));
  root.append(el("h3", "Upload queue and history"), el("p", "QA passed episodes still require human approval. No uploads are scheduled here."));

  const allRows = Array.isArray(data.rows) ? data.rows : [];
  if (!allRows.length) {
    root.append(el("p", "No eligible episodes or recorded uploads."));
    container.replaceChildren(root);
    return;
  }

  // Pre-pagination counts across the full queue.
  const counts = el("p", null, "quota-counts");
  const countOf = fn => allRows.filter(fn).length;
  counts.setAttribute("role", "status");
  counts.textContent = [
    `Total: ${allRows.length}`,
    `Approved: ${countOf(r => r.status === "approved")}`,
    `Uploaded: ${countOf(r => r.status === "uploaded")}`,
    `Partial: ${countOf(r => r.status === "partial")}`,
    `Outcome uncertain: ${countOf(r => r.outcome_uncertain)}`,
  ].join(" · ");
  root.append(counts);

  const controlsHost = el("div");
  const tableHost = el("div");
  const selectedBar = el("p", "", "quota-selection");
  selectedBar.setAttribute("role", "status");
  root.append(controlsHost, selectedBar, tableHost);

  const stateKey = "vlp.quota.list";
  const selection = selectionMap("vlp.quota.selected", allRows.filter(r => r.eligible).map(rowKey));
  const statuses = [...new Set(allRows.map(r => r.status).filter(Boolean))].sort();
  let state = listState(stateKey, QUOTA_SORTS);

  const updateSelectedLabel = () => {
    selectedBar.textContent = selection.selected.size
      ? `${selection.selected.size} eligible episode${selection.selected.size === 1 ? "" : "s"} selected across pages.`
      : "";
  };

  const renderPage = () => {
    const query = state.search.toLowerCase();
    const filtered = allRows.filter(row => {
      if (state.status && row.status !== state.status) return false;
      if (!query) return true;
      return [row.series, row.id, row.title, row.status, row.privacy || ""]
        .some(v => String(v || "").toLowerCase().includes(query));
    });

    const dir = state.direction === "desc" ? -1 : 1;
    const sorted = filtered.slice().sort((a, b) => {
      const val = r => state.sort === "episode" ? rowKey(r) : String(r[state.sort] || "");
      const cmp = val(a).localeCompare(val(b));
      return (cmp !== 0 ? cmp : rowKey(a).localeCompare(rowKey(b))) * dir;
    });

    const totalElements = sorted.length;
    const totalPages = Math.max(1, Math.ceil(totalElements / state.size));
    const page = Math.min(Math.max(0, state.page), totalPages - 1);
    state = {...state, page};
    const start = page * state.size;
    const slice = sorted.slice(start, start + state.size);

    controlsHost.replaceChildren(listControls({
      key: stateKey,
      state,
      sorts: QUOTA_SORTS,
      statuses,
      result: {page, totalElements, totalPages, rows: slice},
      onChange(next) { state = next; renderPage(); },
    }));
    updateSelectedLabel();

    if (!slice.length) {
      tableHost.replaceChildren(el("p", "No episodes match the current filters."));
      return;
    }
    const wrapper = el("div", null, "table-wrapper");
    const table = el("table", null, "dense-table");
    const header = table.createTHead().insertRow();
    for (const title of ["Select", "Episode", "Title", "State", "Recorded privacy", "Last transition", "Video"]) {
      header.append(el("th", title));
    }
    const body = table.createTBody();
    for (const row of slice) {
      const tr = body.insertRow();
      const selectCell = tr.insertCell();
      if (row.eligible) {
        const key = rowKey(row);
        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.checked = selection.selected.has(key);
        cb.setAttribute("aria-label", `Select ${key}`);
        cb.addEventListener("change", () => {
          selection.toggle(key, cb.checked);
          updateSelectedLabel();
        });
        selectCell.append(cb);
      } else {
        selectCell.textContent = "—";
      }
      const stateLabel = row.outcome_uncertain ? `${row.status} (check YouTube Studio)` : row.status;
      for (const v of [rowKey(row), row.title, stateLabel, row.privacy || "Unknown", row.at || "—"]) {
        tr.insertCell().textContent = v;
      }
      const cell = tr.insertCell();
      if (row.video) cell.append(link("YouTube", "https://www.youtube.com/watch?v=" + encodeURIComponent(row.video)));
      else cell.textContent = "—";
    }
    wrapper.append(table);
    tableHost.replaceChildren(wrapper);
  };

  renderPage();
  container.replaceChildren(root);
}
