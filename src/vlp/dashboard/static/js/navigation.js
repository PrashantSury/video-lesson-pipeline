const views = ["board", "chunks", "approval", "quota", "health", "prep", "planner", "sources", "batch", "studio"];
export const ident = /^[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}$/;
export const mediaKey = ep => [ep.series, ep.id].map(encodeURIComponent).join("/");

export function saved(key, fallback = "") {
  try { return localStorage.getItem("vlp.ui." + key) ?? fallback; }
  catch { return fallback; }
}

export function save(key, value) {
  try { localStorage.setItem("vlp.ui." + key, String(value)); }
  catch { /* Settings are optional on restricted browsers. */ }
}

export function parseRoute(hash) {
  const [view, series, episode, ...extra] = hash.replace(/^#/, "").split("/");
  if (views.includes(view) && series === undefined) return { view, key: "" };
  if (view === "batch" && series === "prep" && episode === undefined) return {view, key: "prep"};
  if (view === "batch" && series === "history" && !extra.length && ident.test(episode || "")) {
    return {view, key: "history/" + episode};
  }
  if (view === "batch") return {view, key: ident.test(series || "") && episode === undefined ? series : "!"};
  if (["approval", "chunks", "prep"].includes(view) && series && episode && !extra.length &&
      ident.test(series) && ident.test(episode)) return { view, key: series + "/" + episode };
  return { view: "board", key: "" };
}

export function setRoute(view, key, replace = false) {
  const hash = "#" + view + (key ? "/" + key : "");
  if (location.hash !== hash) history[replace ? "replaceState" : "pushState"](null, "", hash);
  save("route", hash);
  const trail = document.querySelector("#episode-trail");
  trail.textContent = key ? " / " + key.split("/").join(" / ") : "";
}

export function setupNavigation(open, current) {
  const sidebar = document.querySelector(".sidebar");
  const toggle = document.querySelector("#nav-toggle");
  function collapse(value) {
    sidebar.hidden = value;
    toggle.setAttribute("aria-expanded", String(!value));
    toggle.setAttribute("aria-label", value ? "Show navigation" : "Hide navigation");
    toggle.title = value ? "Show navigation" : "Hide navigation";
  }
  collapse(saved("collapsed") === "true");
  toggle.onclick = () => {
    collapse(!sidebar.hidden);
    save("collapsed", sidebar.hidden);
  };
  document.querySelectorAll("a[data-view], #home-link").forEach(a => {
    a.addEventListener("click", event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      open(a.dataset.view || "board");
    });
  });
  function restore() {
    const {view, key} = parseRoute(location.hash || saved("route", "#studio"));
    open(view, key, true);
  }
  window.addEventListener("popstate", restore);
  document.addEventListener("keydown", event => {
    if (event.defaultPrevented || event.isComposing || event.ctrlKey || event.metaKey || event.altKey ||
        document.querySelector("dialog[open]") || event.target.closest?.("input,select,textarea,video,[contenteditable=true]")) return;
    const key = event.key;
    if (key === "Escape" && document.querySelector("#columns[open]")) {
      const columns = document.querySelector("#columns");
      columns.open = false;
      columns.querySelector("summary").focus();
    } else if (key === "/" && current() === "board") {
      document.querySelector("#search")?.focus();
    } else if (key === "?") {
      document.querySelector("#shortcuts").showModal();
    } else if (key === "[" || key === "]") {
      document.querySelector(key === "[" ? "#prev-episode" : "#next-episode")?.click();
    } else if (key.toLowerCase() === "w" && current() === "approval") {
      document.querySelector("#wide")?.click();
    } else if (/^[1-9]$/.test(key) && Number(key) <= views.length) {
      open(views[Number(key) - 1]);
    } else return;
    event.preventDefault();
  });
  document.querySelector("#keys").onclick = () => document.querySelector("#shortcuts").showModal();
  restore();
}

const IST = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "numeric", minute: "2-digit", hour12: true,
});

const IST_WITH_YEAR = new Intl.DateTimeFormat("en-IN", {
  ...IST.resolvedOptions(), year: "numeric",
});

// Every time on the Planner is shown in India Standard Time. Accepts ISO text or epoch seconds.
export function istTime(value, withYear = false) {
  if (value == null || value === "" || typeof value === "boolean") return "";
  const date = typeof value === "number" ? new Date(value * 1000) : new Date(String(value));
  if (Number.isNaN(date.getTime())) return "";
  return (withYear ? IST_WITH_YEAR : IST).format(date).replace(/\b(am|pm)\b/, part => part.toUpperCase()) + " IST";
}

export function batchRun(key) {
  if (key?.startsWith("history/") && ident.test(key.slice(8))) return key;
  const run = key || saved("batch-run");
  return !run || ident.test(run) ? run : "!";
}


// One lifetime per screen load. Only the three initial GETs use retries.
// Keep the original promise pending during manual recovery so the preview,
// selected series and the screen's existing render guards survive a retry.
export function screenReads(container, {timeout = 30000, delay = 1000} = {}) {
  const scope = new AbortController();
  const {signal} = scope;
  const notice = document.createElement("div");
  notice.className = "stat-card view-message";
  notice.setAttribute("role", "status");

  function pause(message, automatic) {
    notice.textContent = message + (automatic ? " Retrying once..." : " ");
    container.prepend(notice);
    return new Promise((resolve, reject) => {
      let timer;
      function finish() {
        clearTimeout(timer);
        signal.removeEventListener("abort", finish);
        notice.remove();
        if (signal.aborted) reject(signal.reason);
        else resolve();
      }
      signal.addEventListener("abort", finish, {once: true});
      if (automatic) timer = setTimeout(finish, delay);
      else {
        const retry = document.createElement("button");
        retry.type = "button";
        retry.className = "btn";
        retry.textContent = "Retry";
        retry.addEventListener("click", finish, {once: true});
        notice.append(retry);
      }
    });
  }

  async function read(url, decode) {
    let automatic = true;
    while (true) {
      signal.throwIfAborted();
      const attempt = new AbortController();
      const cancel = () => attempt.abort();
      signal.addEventListener("abort", cancel, {once: true});
      const timer = setTimeout(cancel, automatic && url.startsWith("/api/studio/series") ? Math.min(timeout, 12000) : timeout);
      let permanent = false;
      let message;
      try {
        const response = await fetch(url, {signal: attempt.signal, headers: {Accept: "application/json"}});
        if (response.status >= 500 || response.status === 408) {
          response.body?.cancel().catch(() => {});
          throw new Error("Server unavailable");
        }
        permanent = !response.ok;
        const data = await decode(response);
        attempt.signal.throwIfAborted();
        return data;
      } catch (error) {
        signal.throwIfAborted();
        if (permanent && !attempt.signal.aborted) throw error;
        message = attempt.signal.aborted ? "Loading details timed out." : "Could not load details.";
      } finally {
        clearTimeout(timer);
        signal.removeEventListener("abort", cancel);
      }
      await pause(message, automatic);
      automatic = false;
    }
  }

  return {read, signal, cancel: () => scope.abort()};
}
