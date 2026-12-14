/* Report a sighting: site selection, photo preview, indicative classification, submit. */
(function () {
  "use strict";
  const { api, $, escapeHtml } = window.DR;

  let user = null;
  let sites = [];
  let photoData = "";          // resized JPEG data URL
  let classification = null;   // {label, confidence}

  /* ---------------- session ---------------- */
  window.DR.ready.then((u) => {
    user = u;

    /* reporting is only possible once signed in as a diver */
    if (!u) {
      $("#whoStamp").textContent = "Not signed in";
      $("#signinNotice").classList.remove("hidden");
      $("#submitBtn").disabled = true;
      lockForm();
      return;
    }
    if (u.role !== "diver") {
      /* researchers belong on the dashboard */
      if (window.__PREVIEW__) { $("#submitBtn").disabled = true; lockForm(); return; }
      location.replace("dashboard.html");
      return;
    }
    $("#whoStamp").textContent = "Reporting as " + u.username + " (diver)";
    $("#signinNotice").classList.add("hidden");
  });

  /* the form is unusable until a diver is signed in */
  function lockForm() {
    const form = $("#reportForm");
    if (form && form.closest(".card")) form.closest(".card").classList.add("locked");
  }

  /* ---------------- sites ---------------- */
  api("/api/sites").then((res) => {
    sites = res.sites || [];
    const sel = $("#siteSelect");
    sel.innerHTML = '<option value="">Select a reef site…</option>' +
      sites.map((s) => '<option value="' + s.id + '">' + escapeHtml(s.name) + " — " + escapeHtml(s.region) + "</option>").join("");
    sel.addEventListener("change", () => {
      const s = sites.find((x) => x.id === sel.value);
      $("#siteCoords").textContent = s
        ? "Coordinates: " + s.lat.toFixed(4) + "° N, " + s.lon.toFixed(4) + "° E · reference summer max " + s.mmm + " °C"
        : "";
    });
  }).catch(() => {
    $("#siteSelect").innerHTML = '<option value="">Sites could not be loaded</option>';
  });

  /* ---------------- notes counter ---------------- */
  const notes = $("#notes");
  notes.addEventListener("input", () => { $("#noteCount").textContent = notes.value.length; });

  /* ---------------- image handling ---------------- */
  const input = $("#photoInput");
  const preview = $("#preview");

  input.addEventListener("change", () => {
    const file = input.files && input.files[0];
    if (!file) return;
    if (!/^image\//.test(file.type)) {
      preview.textContent = "Please choose an image file.";
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const img = new Image();
      img.onload = () => {
        const scaled = resize(img, 1000);
        photoData = scaled.toDataURL("image/jpeg", 0.82);
        preview.innerHTML = "";
        const shown = new Image();
        shown.src = photoData;
        preview.appendChild(shown);
        classification = classify(scaled);
        renderResult(classification);
      };
      img.onerror = () => { preview.textContent = "That image could not be read."; };
      img.src = reader.result;
    };
    reader.readAsDataURL(file);
  });

  function resize(img, maxSide) {
    const scale = Math.min(1, maxSide / Math.max(img.width, img.height));
    const c = document.createElement("canvas");
    c.width = Math.round(img.width * scale);
    c.height = Math.round(img.height * scale);
    c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
    return c;
  }

  /* ---------------- indicative classifier ----------------
     Colour/texture heuristic: pale, low-saturation colonies read as bleached;
     saturated colonies read as healthy. Replaced by a trained CNN in production. */
  function classify(canvas) {
    const small = document.createElement("canvas");
    small.width = 160;
    small.height = 160;
    const ctx = small.getContext("2d");
    ctx.drawImage(canvas, 0, 0, 160, 160);
    const data = ctx.getImageData(0, 0, 160, 160).data;

    let n = 0, sumV = 0, sumS = 0, pale = 0;
    for (let i = 0; i < data.length; i += 4) {
      const r = data[i] / 255, g = data[i + 1] / 255, b = data[i + 2] / 255;
      const max = Math.max(r, g, b), min = Math.min(r, g, b);
      const v = max;
      if (v < 0.15) continue;                       // ignore deep shadow
      const s = max === 0 ? 0 : (max - min) / max;
      n++; sumV += v; sumS += s;
      if (v > 0.72 && s < 0.22) pale++;             // bright + unsaturated
    }
    if (!n) return { label: "Unclassified", confidence: 0, detail: "Image too dark to assess." };

    const meanV = sumV / n, meanS = sumS / n, paleShare = pale / n;
    let label, confidence;
    if (meanV > 0.68 && (meanS < 0.28 || paleShare > 0.22)) {
      label = "Bleached";
      confidence = clamp(68 + (0.30 - meanS) * 120 + paleShare * 40, 62, 95);
    } else if (meanV > 0.58 && meanS < 0.40) {
      label = "Stressed";
      confidence = clamp(62 + (0.42 - meanS) * 110, 60, 90);
    } else {
      label = "Healthy";
      confidence = clamp(70 + meanS * 70, 65, 95);
    }
    return {
      label: label,
      confidence: Math.round(confidence),
      detail: "mean brightness " + meanV.toFixed(2) + " · mean saturation " + meanS.toFixed(2) +
              " · pale pixels " + Math.round(paleShare * 100) + "%"
    };
  }
  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

  function renderResult(res) {
    const box = $("#result");
    box.classList.remove("hidden");
    $("#resultLabel").textContent = res.label;
    $("#resultConf").textContent = res.confidence + "% confidence · " + (res.detail || "");
  }

  /* ---------------- submit ---------------- */
  $("#reportForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = $("#formMsg");
    msg.classList.add("hidden");

    if (!user) {
      msg.textContent = "Please sign in to submit a record.";
      msg.className = "msg error";
      msg.classList.remove("hidden");
      return;
    }
    const siteId = $("#siteSelect").value;
    if (!siteId) {
      msg.textContent = "Choose the reef site first.";
      msg.className = "msg error";
      msg.classList.remove("hidden");
      return;
    }
    if (!photoData) {
      msg.textContent = "Add a photograph of the colony.";
      msg.className = "msg error";
      msg.classList.remove("hidden");
      return;
    }

    const btn = $("#submitBtn");
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Submitting…';
    try {
      const res = await api("/api/sightings", {
        method: "POST",
        body: {
          site_id: siteId,
          label: classification ? classification.label : "Unclassified",
          confidence: classification ? classification.confidence : 0,
          notes: notes.value.trim(),
          photo: photoData
        }
      });
      if (!res.ok) {
        msg.textContent = res.error || "The record could not be saved.";
        msg.className = "msg error";
        msg.classList.remove("hidden");
        return;
      }
      msg.textContent = "Record saved as #" + res.id + " and queued for researcher verification.";
      msg.className = "msg ok";
      msg.classList.remove("hidden");
      $("#reportForm").reset();
      $("#noteCount").textContent = "0";
      preview.textContent = "No photograph selected.";
      $("#result").classList.add("hidden");
      photoData = "";
      classification = null;
    } catch (err) {
      msg.textContent = "Could not reach the server. Is server.py running?";
      msg.className = "msg error";
      msg.classList.remove("hidden");
    } finally {
      btn.disabled = false;
      btn.textContent = "Submit record";
    }
  });
})();
