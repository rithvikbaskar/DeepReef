/* News page: full headline feed, refresh button, auto-refresh. */
(function () {
  "use strict";
  const { api, $, escapeHtml, fmtTime } = window.DR;

  const TTL = 5 * 60 * 1000;
  let last = 0;
  let busy = false;

  function shortTitle(t) {
    const clean = String(t || "").replace(/\s+-\s+[^-]{2,40}$/, "").trim();
    return clean.length > 118 ? clean.slice(0, 115).trimEnd() + "…" : clean;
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

  async function load(force) {
    if (busy) return;
    busy = true;
    const btn = $("#refreshNews");
    if (btn) btn.classList.add("spinning");
    const list = $("#newsList");
    const stamp = $("#newsStamp");
    try {
      const res = await api("/api/news" + (force ? "?fresh=1&t=" + Date.now() : ""));
      if (!res.ok || !res.items || !res.items.length) {
        list.innerHTML = '<li><p class="muted" style="margin:0">Headlines are unavailable right now.</p></li>';
        stamp.textContent = "Unavailable";
        return;
      }
      list.innerHTML = res.items.slice(0, 12).map((n) =>
        '<li><span class="bullet"></span><div>' +
          '<a class="title" href="' + escapeHtml(n.link) + '" target="_blank" rel="noopener">' +
            escapeHtml(shortTitle(n.title)) + "</a>" +
          '<div class="meta">' + escapeHtml(n.source || "News") +
            (n.published ? " · " + escapeHtml(ago(n.published)) : "") + "</div>" +
        "</div></li>").join("");
      stamp.textContent = "Updated " + fmtTime(res.fetched_at);
      last = Date.now();
    } catch (e) {
      list.innerHTML = '<li><p class="muted" style="margin:0">News could not be loaded.</p></li>';
      stamp.textContent = "Unavailable";
    } finally {
      busy = false;
      if (btn) btn.classList.remove("spinning");
    }
  }

  const btn = $("#refreshNews");
  if (btn) btn.addEventListener("click", () => load(true));

  load(true);

  setInterval(() => {
    if (!document.hidden && Date.now() - last > TTL) load(false);
  }, 60 * 1000);

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && Date.now() - last > TTL) load(false);
  });
})();
