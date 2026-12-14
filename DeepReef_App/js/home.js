/* Home: live reef pulse, short news that refreshes itself, quick stats. */
(function () {
  "use strict";
  const { api, $, escapeHtml, fmtTime, animateNumber } = window.DR;

  function setText(sel, value) {
    const el = $(sel);
    if (el) el.textContent = value;
  }

  const NEWS_TTL = 5 * 60 * 1000;      /* refresh headlines every 5 minutes */
  let lastNews = 0;
  let loadingNews = false;

  /* ---------------- helpers ---------------- */
  function shortTitle(t) {
    const clean = String(t || "").replace(/\s+-\s+[^-]{2,40}$/, "").trim();
    return clean.length > 96 ? clean.slice(0, 93).trimEnd() + "…" : clean;
  }
  function ago(pub) {
    const d = new Date(pub);
    if (isNaN(d)) return "";
    const mins = Math.round((Date.now() - d.getTime()) / 60000);
    if (mins < 60) return Math.max(1, mins) + " min ago";
    const hrs = Math.round(mins / 60);
    if (hrs < 24) return hrs + " h ago";
    const days = Math.round(hrs / 24);
    if (days < 7) return days + " d ago";
    return d.toLocaleDateString("en-IN", { day: "2-digit", month: "short" });
  }

  /* ---------------- live sea conditions ---------------- */
  function condCard(site, data) {
    const live = data && data.ok;
    const stress = live ? data.stress : "No live reading";
    const tone = live ? data.tone : "neutral";
    const meta = live
      ? data.mean7.toFixed(1) + "° avg · " + data.peak7.toFixed(1) + "° peak · ref " + data.mmm + "°"
      : "Reference summer maximum " + site.mmm + "°C";
    return (
      '<div class="card cond">' +
        '<div class="site">' + escapeHtml(site.name) + "</div>" +
        '<div class="region">' + escapeHtml(site.region) + "</div>" +
        (live
          ? '<div class="temp">' + data.sst.toFixed(1) + ' <span>°C</span></div>'
          : '<div class="temp">' + site.mmm.toFixed(1) + ' <span>°C (ref)</span></div>') +
        '<div class="meta">' + escapeHtml(meta) + "</div>" +
        '<div class="foot"><span class="badge ' + tone + '">' + escapeHtml(stress) + "</span></div>" +
      "</div>"
    );
  }

  async function loadConditions() {
    const grid = $("#condGrid");
    const stamp = $("#condStamp");
    try {
      const res = await api("/api/sites");
      const sites = res.sites || [];
      grid.innerHTML = sites.map((s) =>
        '<div class="card cond"><div class="skeleton">' + escapeHtml(s.name) + "…</div></div>").join("");

      const results = await Promise.all(
        sites.map((s) => api("/api/sst?site=" + encodeURIComponent(s.id)).catch(() => null)));

      grid.innerHTML = sites.map((s, i) => condCard(s, results[i])).join("");

      const live = results.filter((r) => r && r.ok);
      if (live.length) {
        const warm = live.reduce((a, b) => (b.sst > a.sst ? b : a));
        setText("#chipTemp", warm.sst.toFixed(1) + "°C");
        stamp.textContent = "Live · " + fmtTime(live[0].fetched_at);
      } else {
        setText("#chipTemp", "—");
        stamp.textContent = "Live service unreachable";
      }
    } catch (e) {
      grid.innerHTML = '<div class="card"><p>Live conditions could not be loaded.</p></div>';
      stamp.textContent = "Unavailable";
    }
  }

  /* ---------------- statistics ---------------- */
  async function loadStats() {
    try {
      const s = await api("/api/stats");
      if (!s.ok) return;
      animateNumber($("#statTotal"), s.total);
      animateNumber($("#statVerified"), s.verified);
      animateNumber($("#statUsers"), s.users);
      animateNumber($("#statSites"), s.sites);
      setText("#chipSightings", s.total);
      setText("#chipVerified", s.verified);
    } catch (e) { /* keep dashes */ }
  }

  /* ---------------- news ---------------- */
  async function loadNews(force) {
    if (loadingNews) return;
    loadingNews = true;
    const list = $("#newsList");
    const stamp = $("#newsStamp");
    const btn = $("#refreshNews");
    if (btn) btn.classList.add("spinning");

    try {
      const res = await api("/api/news" + (force ? "?fresh=1&t=" + Date.now() : ""));
      if (!res.ok || !res.items || !res.items.length) {
        list.innerHTML = '<li><p class="muted" style="margin:0">Headlines are unavailable right now — ' +
          "the science pages below still work offline.</p></li>";
        stamp.textContent = "Unavailable";
        return;
      }
      const items = res.items.slice(0, 6);
      list.innerHTML = items.map((n) =>
        '<li><span class="bullet"></span><div>' +
          '<a class="title" href="' + escapeHtml(n.link) + '" target="_blank" rel="noopener">' +
            escapeHtml(shortTitle(n.title)) + "</a>" +
          '<div class="meta">' + escapeHtml(n.source || "News") +
            (n.published ? " · " + escapeHtml(ago(n.published)) : "") + "</div>" +
        "</div></li>").join("");

      const ticker = $("#tickerText");
      if (ticker) {
        ticker.textContent = shortTitle(items[0].title) + "   •   " +
          (items[1] ? shortTitle(items[1].title) : "DeepReef live reef monitor");
      }
      stamp.textContent = "Updated " + fmtTime(res.fetched_at);
      lastNews = Date.now();
    } catch (e) {
      list.innerHTML = '<li><p class="muted" style="margin:0">News could not be loaded.</p></li>';
      stamp.textContent = "Unavailable";
    } finally {
      loadingNews = false;
      if (btn) btn.classList.remove("spinning");
    }
  }

  const refreshBtn = $("#refreshNews");
  if (refreshBtn) refreshBtn.addEventListener("click", () => loadNews(true));

  /* ---------------- boot + auto refresh ---------------- */
  loadConditions();
  loadStats();
  loadNews(true);

  setInterval(() => {
    if (document.hidden) return;
    loadConditions();
    loadStats();
    if (Date.now() - lastNews > NEWS_TTL) loadNews(false);
  }, 60 * 1000);

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && Date.now() - lastNews > NEWS_TTL) loadNews(false);
  });
})();
