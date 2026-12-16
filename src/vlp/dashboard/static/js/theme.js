// Theme toggle button. The initial theme is applied before paint by js/theme-init.js.
const KEY = "vlp-theme";

function matches(query) {
  try { return window.matchMedia(query); } catch { return null; }
}

function savedChoice() {
  try {
    const saved = localStorage.getItem(KEY);
    return saved === "light" || saved === "dark" ? saved : null;
  } catch { return null; }
}

export function initTheme() {
  const button = document.getElementById("theme-toggle");
  const dark = matches("(prefers-color-scheme: dark)");
  const contrast = matches("(prefers-contrast: more)");
  const forced = matches("(forced-colors: active)");
  const highContrast = () => Boolean((contrast && contrast.matches) || (forced && forced.matches));

  function preferred() {
    return savedChoice() || (dark && dark.matches ? "dark" : "light");
  }

  function apply() {
    const choice = preferred();
    const theme = highContrast() ? "high-contrast" : choice;
    document.documentElement.dataset.theme = theme;
    if (!button) return;
    const next = choice === "dark" ? "light" : "dark";
    const label = highContrast()
      ? "High contrast follows your system setting (saved theme: " + choice + ")"
      : "Switch to " + next + " theme";
    button.setAttribute("aria-label", label);
    button.title = label;
    button.dataset.choice = choice;
  }

  button?.addEventListener("click", () => {
    const next = preferred() === "dark" ? "light" : "dark";
    try { localStorage.setItem(KEY, next); } catch { /* Session only. */ }
    apply();
  });
  for (const query of [dark, contrast, forced]) query?.addEventListener?.("change", apply);
  apply();
}
