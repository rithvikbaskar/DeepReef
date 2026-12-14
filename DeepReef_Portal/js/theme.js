/* Light / dark theme toggle. The initial theme is set inline in <head>. */
(function () {
  "use strict";
  const root = document.documentElement;
  const btn = document.getElementById("themeToggle");

  function label(theme) {
    if (!btn) return;
    btn.setAttribute("aria-label", theme === "dark" ? "Switch to light theme" : "Switch to dark theme");
    btn.title = theme === "dark" ? "Light mode" : "Dark mode";
  }

  function apply(theme) {
    root.setAttribute("data-theme", theme);
    try { localStorage.setItem("dr_theme", theme); } catch (e) { /* ignore */ }
    label(theme);
  }

  label(root.getAttribute("data-theme") || "light");

  if (btn) {
    btn.addEventListener("click", () => {
      apply(root.getAttribute("data-theme") === "dark" ? "light" : "dark");
    });
  }

  /* follow the OS only while the user has not chosen */
  if (window.matchMedia) {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = (e) => {
      let chosen = null;
      try { chosen = localStorage.getItem("dr_theme"); } catch (err) { /* ignore */ }
      if (!chosen) apply(e.matches ? "dark" : "light");
    };
    if (mq.addEventListener) mq.addEventListener("change", onChange);
  }
})();
