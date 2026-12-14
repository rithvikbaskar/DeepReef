/* ============================================================
   DeepReef Portal - shared client code
   Header drawer, session state, small helpers.
   ============================================================ */
(function () {
  "use strict";

  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));

  /* ---------- API helper ---------- */
  async function api(path, options) {
    const opts = Object.assign({ headers: {} }, options || {});
    if (opts.body && typeof opts.body !== "string") {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(opts.body);
    }
    const res = await fetch(path, Object.assign({ credentials: "same-origin" }, opts));
    let data = {};
    try { data = await res.json(); } catch (e) { data = { ok: false, error: "Unexpected server response." }; }
    data._status = res.status;
    return data;
  }

  /* ---------- drawer ---------- */
  const drawer = $("#drawer");
  const scrim = $("#scrim");
  const menuBtn = $("#menuBtn");

  function setDrawer(open) {
    if (!drawer) return;
    drawer.classList.toggle("open", open);
    drawer.setAttribute("aria-hidden", open ? "false" : "true");
    if (scrim) scrim.classList.toggle("show", open);
    if (menuBtn) {
      menuBtn.classList.toggle("open", open);
      menuBtn.setAttribute("aria-expanded", open ? "true" : "false");
    }
  }
  if (menuBtn) menuBtn.addEventListener("click", () => setDrawer(!drawer.classList.contains("open")));
  const closeBtn = $("#drawerClose");
  if (closeBtn) closeBtn.addEventListener("click", () => setDrawer(false));
  if (scrim) scrim.addEventListener("click", () => setDrawer(false));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") setDrawer(false); });

  /* ---------- active link ---------- */
  const here = location.pathname.split("/").pop() || "index.html";
  const params = new URLSearchParams(location.search);
  $$(".drawer-nav a").forEach((a) => {
    const href = a.getAttribute("href") || "";
    const file = href.split("?")[0];
    let match = file === here && !href.includes("role=");
    if (href.includes("role=")) {
      const role = new URLSearchParams(href.split("?")[1]).get("role");
      match = here === "login.html" && params.get("role") === role;
    }
    if (match) a.classList.add("active");
  });

  /* ---------- session ---------- */
  const state = { user: null };

  function paintUser() {
    const logout = $("#logoutLink");
    const foot = $("#drawerUser");
    if (state.user) {
      if (logout) logout.classList.remove("hidden");
      if (foot) {
        foot.innerHTML =
          '<span class="who">' + escapeHtml(state.user.username) + "</span>" +
          "Signed in as <strong>" + escapeHtml(state.user.role) + "</strong>";
      }
    } else {
      if (logout) logout.classList.add("hidden");
      if (foot) foot.innerHTML = "Not signed in. <a href=\"login.html?role=diver\">Sign in</a> or <a href=\"signup.html\">create an account</a>.";
    }
  }

  function escapeHtml(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
    ));
  }

  const logout = $("#logoutLink");
  if (logout) {
    logout.addEventListener("click", async (e) => {
      e.preventDefault();
      await api("/api/logout", { method: "POST" });
      location.href = "index.html";
    });
  }

  const ready = api("/api/me").then((r) => {
    state.user = r.ok ? r.user : null;
    paintUser();
    return state.user;
  }).catch(() => { state.user = null; paintUser(); return null; });

  document.addEventListener("DOMContentLoaded", initReveal);

  /* ---------- page guards ---------- */
  async function requireRole(role) {
    const user = await ready;
    if (window.__PREVIEW__) return user;          /* preview shows every page */
    if (!user) {
      location.href = "login.html?role=" + role + "&next=" + encodeURIComponent(location.pathname.split("/").pop());
      return null;
    }
    if (role && user.role !== role) {
      const box = $("#guardMsg") || $("#guardMsgDash");
      const own = user.role === "researcher" ? "dashboard.html" : "report.html";
      const ownLabel = user.role === "researcher" ? "Researcher Dashboard" : "Report a Sighting";
      if (box) {
        box.className = "msg error";
        box.innerHTML = "This page is for " + role + "s only. You are signed in as a " +
          escapeHtml(user.role) + '. <a href="' + own + '">Go to your ' + ownLabel + "</a>.";
        box.classList.remove("hidden");
      }
      return null;
    }
    return user;
  }

  /* ---------- small formatting helpers ---------- */
  function fmtDate(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (isNaN(d)) return iso;
    return d.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
  }
  function fmtTime(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (isNaN(d)) return "";
    return d.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });
  }


  /* ---------- scroll reveal ---------- */
  function initReveal() {
    const targets = $$(".card, .stat, .article h2, .section-head, .news li");
    if (!("IntersectionObserver" in window) || document.documentElement.classList.contains("motion-off")) {
      targets.forEach((el) => el.classList.add("reveal", "in"));
      return;
    }
    const io = new IntersectionObserver((entries) => {
      entries.forEach((en) => {
        if (en.isIntersecting) {
          en.target.classList.add("in");
          io.unobserve(en.target);
        }
      });
    }, { threshold: 0.12, rootMargin: "0px 0px -40px 0px" });
    targets.forEach((el) => {
      el.classList.add("reveal");
      io.observe(el);
    });
    /* failsafe: never leave content hidden, whatever the observer does */
    setTimeout(() => targets.forEach((el) => el.classList.add("in")), 1200);
    window.addEventListener("load", () => {
      setTimeout(() => targets.forEach((el) => el.classList.add("in")), 400);
    });
  }

  /* ---------- animated numbers ---------- */
  function animateNumber(el, value, ms) {
    if (!el) return;
    const target = Number(value) || 0;
    const duration = ms || 750;
    if (document.documentElement.classList.contains("motion-off") || duration <= 0) {
      el.textContent = target;
      return;
    }
    const start = performance.now();
    function frame(now) {
      const p = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = Math.round(target * eased);
      if (p < 1) requestAnimationFrame(frame);
      else el.textContent = target;
    }
    requestAnimationFrame(frame);
  }

  window.DR = {
    api: api,
    $: $,
    $$: $$,
    ready: ready,
    state: state,
    requireRole: requireRole,
    escapeHtml: escapeHtml,
    fmtDate: fmtDate,
    fmtTime: fmtTime,
    closeDrawer: () => setDrawer(false),
    animateNumber: animateNumber
  };
})();
