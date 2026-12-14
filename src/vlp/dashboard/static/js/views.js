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
      video.src = base + "final.mp4";
      const title = el("h3"), flag = el("p"), script = el("p"), info = el("p");
      const theme = el("select", null, "select");
      for (const name of ["chai_hybrid", "masterji", "chalkboard", "whiteboard"]) theme.add(new Option(name, name));
      const label = el("label", "Slide card theme · preview only");
      label.append(theme);
      const playback = el("p");
      video.onerror = () => playback.textContent = "Video unavailable. Refresh to retry.";
      inspector.append(video, playback, title, info, flag, script, label);
      const columns = el("div", null, "chunks-view");
      columns.append(left, inspector);
      view.append(columns);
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
  const wrapper = el("div", null, "table-wrapper");
  const table = el("table", null, "dense-table");
  const header = table.createTHead().insertRow();
  for (const title of ["Episode", "Title", "State", "Recorded privacy", "Last transition", "Video"]) header.append(el("th", title));
  const body = table.createTBody();
  for (const row of data.rows) {
    const tr = body.insertRow();
    for (const v of [row.series + " / " + row.id, row.title, row.status, row.privacy || "Unknown", row.at || "—"]) {
      tr.insertCell().textContent = v;
    }
    const cell = tr.insertCell();
    if (row.video) cell.append(link("YouTube", "https://www.youtube.com/watch?v=" + encodeURIComponent(row.video)));
    else cell.textContent = "—";
  }
  wrapper.append(table);
  root.append(data.rows.length ? wrapper : el("p", "No eligible episodes or recorded uploads."));
  container.replaceChildren(root);
}
