/* Researcher dashboard: statistics, records table, verification, map, CSV. */
(function () {
  "use strict";
  const { api, $, escapeHtml, fmtDate, requireRole, animateNumber } = window.DR;

  let map = null;
  let markers = null;
  let all = [];
  let user = null;

  const COLOURS = { Healthy: "#2f6b4f", Stressed: "#c08a2e", Bleached: "#8f2f2f", Unclassified: "#5c6a72" };

  /* ---------------- session ---------------- */
  requireRole("researcher").then((u) => {
    user = u;
    if (!u) return;                        // redirected to login
    $("#whoStamp").textContent = "Signed in as " + u.username + " (researcher)";
    if (u.role === "researcher") {
      initMap();
      loadStats();
      loadRecords();
    } else {
      $("#tableBody").innerHTML = '<tr><td colspan="9" class="muted">Researcher access required.</td></tr>';
    }
  });

  /* ---------------- map ---------------- */
  function initMap() {
    if (!window.L) {
      $("#map").innerHTML = '<div style="padding:20px;color:#5c6a72">Map library could not be loaded (offline?).</div>';
      return;
    }
    map = L.map("map", { scrollWheelZoom: false }).setView([11.5, 76.5], 4.4);
    const ocean = L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/Ocean/World_Ocean_Base/MapServer/tile/{z}/{y}/{x}",
      { maxZoom: 12, attribution: "Tiles © Esri — Ocean Basemap" }
    ).addTo(map);
    ocean.on("tileerror", () => {
      if (!map._fallback) {
        map._fallback = L.tileLayer("https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png",
          { maxZoom: 12, attribution: "© OpenStreetMap contributors, © CARTO" }).addTo(map);
      }
    });
    markers = L.layerGroup().addTo(map);
  }

  function drawMarkers(rows) {
    if (!map || !markers) return;
    markers.clearLayers();
    rows.forEach((r) => {
      if (r.lat == null || r.lon == null) return;
      const colour = COLOURS[r.label] || COLOURS.Unclassified;
      const m = L.circleMarker([r.lat, r.lon], {
        radius: 7, color: "#fff", weight: 2, fillColor: colour, fillOpacity: 0.9
      });
      m.bindPopup(
        "<strong>" + escapeHtml(r.site_name || "Unknown site") + "</strong><br>" +
        escapeHtml(r.label || "") + " · " + Math.round(r.confidence || 0) + "%<br>" +
        "Reported by " + escapeHtml(r.reporter) + " · " + escapeHtml(fmtDate(r.created_at)) + "<br>" +
        (r.verified ? "Verified by " + escapeHtml(r.verified_by || "researcher") : "Awaiting review")
      );
      markers.addLayer(m);
    });
  }

  /* ---------------- stats ---------------- */
  async function loadStats() {
    try {
      const s = await api("/api/stats");
      if (!s.ok) return;
      animateNumber($("#sTotal"), s.total);
      animateNumber($("#sVerified"), s.verified);
      animateNumber($("#sPending"), Math.max(0, s.total - s.verified));
      animateNumber($("#sBleached"), (s.counts && s.counts.Bleached) || 0);
    } catch (e) { /* ignore */ }
  }

  /* ---------------- records ---------------- */
  async function loadRecords() {
    try {
      const res = await api("/api/sightings");
      if (!res.ok) {
        $("#tableBody").innerHTML = '<tr><td colspan="9" class="muted">' +
          escapeHtml(res.error || "Could not load records.") + "</td></tr>";
        return;
      }
      all = res.sightings || [];
      render();
      $("#tableStamp").textContent = all.length + " record" + (all.length === 1 ? "" : "s");
    } catch (e) {
      $("#tableBody").innerHTML = '<tr><td colspan="9" class="muted">Server unreachable.</td></tr>';
    }
  }

  function filtered() {
    const lab = $("#filterLabel").value;
    const ver = $("#filterVerified").value;
    return all.filter((r) =>
      (!lab || r.label === lab) &&
      (ver === "" || String(r.verified) === ver)
    );
  }

  function render() {
    const rows = filtered();
    drawMarkers(rows);
    if (!rows.length) {
      $("#tableBody").innerHTML = '<tr><td colspan="9" class="muted">No records match this filter.</td></tr>';
      return;
    }
    $("#tableBody").innerHTML = rows.map((r) => {
      const badge = { Healthy: "ok", Stressed: "watch", Bleached: "alert" }[r.label] || "neutral";
      return "<tr>" +
        "<td>" + r.id + "</td>" +
        "<td>" + (r.photo
          ? '<a href="/photos/' + encodeURIComponent(r.photo) + '" target="_blank" rel="noopener">' +
            '<img class="thumb" src="/photos/' + encodeURIComponent(r.photo) + '" alt="sighting photo"></a>'
          : '<span class="muted">—</span>') + "</td>" +
        "<td>" + escapeHtml(r.site_name || "—") + "</td>" +
        '<td><span class="badge ' + badge + '">' + escapeHtml(r.label || "Unclassified") + "</span></td>" +
        "<td>" + Math.round(r.confidence || 0) + "%</td>" +
        "<td>" + escapeHtml(r.reporter) + "</td>" +
        "<td>" + escapeHtml(fmtDate(r.created_at)) + "</td>" +
        "<td>" + (r.verified
          ? '<span class="badge ok">Verified</span><div class="refs">' + escapeHtml(r.verified_by || "") + "</div>"
          : '<span class="badge neutral">Pending</span>') + "</td>" +
        '<td class="row-actions">' + (r.verified
          ? ""
          : '<button class="btn small" data-verify="' + r.id + '">Verify</button>') + "</td>" +
      "</tr>";
    }).join("");

    window.DR.$$("[data-verify]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner"></span>';
        const res = await api("/api/sightings/" + btn.getAttribute("data-verify") + "/verify", { method: "POST" });
        if (!res.ok) {
          btn.textContent = "Failed";
          setTimeout(() => { btn.textContent = "Verify"; btn.disabled = false; }, 1600);
          return;
        }
        await loadRecords();
        loadStats();
      });
    });
  }

  $("#filterLabel").addEventListener("change", render);
  $("#filterVerified").addEventListener("change", render);

  /* keep the CSV export scoped to the current session */
  const csv = $("#csvLink");
  if (csv) csv.addEventListener("click", () => { /* default navigation downloads the file */ });
})();
