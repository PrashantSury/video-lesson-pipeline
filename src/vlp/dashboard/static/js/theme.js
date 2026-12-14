export function initTheme() {
  const select = document.getElementById("theme-select");
  const system = window.matchMedia("(prefers-color-scheme: dark)");
  function applyTheme() {
    const name = select.value;
    document.documentElement.dataset.theme = name === "system" ? (system.matches ? "dark" : "light") : name;
  }
  select.value = "dark";
  try {
    const saved = localStorage.getItem("vlp-theme");
    if (Array.from(select.options).some(option => option.value === saved)) select.value = saved;
  } catch { /* Storage is optional. */ }
  select.addEventListener("change", () => {
    applyTheme();
    try { localStorage.setItem("vlp-theme", select.value); } catch { /* Session only. */ }
  });
  system.addEventListener("change", applyTheme);
  applyTheme();
}
