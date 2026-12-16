/* Classic (non-module) script in <head>: applies the saved theme before first paint.
   High contrast follows the OS (prefers-contrast: more / forced-colors). Otherwise the saved
   light/dark choice wins; on a first visit the OS colour scheme decides. */
(function () {
  var root = document.documentElement;
  function matches(query) {
    try { return window.matchMedia(query).matches; } catch (e) { return false; }
  }
  var theme;
  if (matches("(forced-colors: active)") || matches("(prefers-contrast: more)")) {
    theme = "high-contrast";
  } else {
    var saved = null;
    try { saved = localStorage.getItem("vlp-theme"); } catch (e) { /* Storage is optional. */ }
    theme = saved === "light" || saved === "dark" ? saved : (matches("(prefers-color-scheme: dark)") ? "dark" : "light");
  }
  root.dataset.theme = theme;
})();
