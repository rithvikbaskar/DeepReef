/* Combined auth page: sign in or create an account, with OTP verification. */
(function () {
  "use strict";
  const { api, $, $$ } = window.DR;

  const page = $("#loginForm");
  if (!page) return;

  const params = new URLSearchParams(location.search);
  let role = params.get("role") === "researcher" ? "researcher" : "diver";
  let mode = params.get("mode") === "signup" ? "signup" : "signin";
  let pendingUser = "";
  let step = "form";           // form | otp | done

  const msg = $("#authMsg");
  const otpMsg = $("#otpMsg");
  const boxes = $$("#otpBoxes input");

  /* ---------------- helpers ---------------- */
  function showMsg(el, text, kind) {
    if (!el) return;
    el.textContent = text;
    el.className = "msg " + (kind || "error");
    el.classList.remove("hidden");
  }
  function hideMsg(el) { if (el) el.classList.add("hidden"); }

  function syncUrl() {
    const q = "?role=" + role + (mode === "signup" ? "&mode=signup" : "");
    if (!window.__PREVIEW__) history.replaceState(null, "", "login.html" + q);
  }

  /* ---------------- rendering ---------------- */
  function render() {
    /* role tabs */
    $$("#roleTabs .seg-btn").forEach((b) => {
      const on = b.getAttribute("data-role") === role;
      b.classList.toggle("active", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    });

    /* panes */
    $("#paneSignin").classList.toggle("hidden", step !== "form" || mode !== "signin");
    $("#paneSignup").classList.toggle("hidden", step !== "form" || mode !== "signup");
    $("#paneOtp").classList.toggle("hidden", step !== "otp");
    $("#paneDone").classList.toggle("hidden", step !== "done");

    /* copy */
    if (step === "form" && mode === "signin") {
      $("#authKicker").textContent = role === "researcher" ? "Researcher account" : "Diver account";
      $("#authTitle").textContent = "Sign in";
      $("#authBlurb").textContent = role === "researcher"
        ? "Sign in to verify submitted sightings and review the reef dashboard."
        : "Sign in to submit reef sightings with photographs and location.";
    } else if (step === "form") {
      $("#authKicker").textContent = "Registration";
      $("#authTitle").textContent = "Create your account";
      $("#authBlurb").textContent = role === "researcher"
        ? "Register as a researcher to verify records. A six-digit code will confirm your e-mail."
        : "Register as a diver to submit sightings. A six-digit code will confirm your e-mail.";
    } else if (step === "otp") {
      $("#authKicker").textContent = "Verification";
      $("#authTitle").textContent = "Enter your code";
      $("#authBlurb").textContent = "We sent a six-digit code to confirm the address on this account.";
    }

    document.title = (step === "form"
      ? (mode === "signup" ? "Create account" : "Sign in") + " — DeepReef Portal"
      : "Verify — DeepReef Portal");

    $("#roleTabs").classList.toggle("hidden", step !== "form");
    if (step === "otp" && boxes[0]) boxes[0].focus();
    syncUrl();
  }

  function setMode(next) {
    mode = next;
    step = "form";
    hideMsg(msg);
    hideMsg(otpMsg);
    render();
  }

  function setRole(next) {
    role = next;
    hideMsg(msg);
    render();
  }

  /* ---------------- role tabs ---------------- */
  $$("#roleTabs .seg-btn").forEach((b) => {
    b.addEventListener("click", () => setRole(b.getAttribute("data-role")));
  });

  /* ---------------- mode switches ---------------- */
  $("#toSignup").addEventListener("click", (e) => {
    e.preventDefault();
    const carry = $("#username").value.trim();
    setMode("signup");
    if (carry) $("#suUsername").value = carry;
  });
  $("#toSignin").addEventListener("click", (e) => {
    e.preventDefault();
    const carry = $("#suUsername").value.trim();
    setMode("signin");
    if (carry) $("#username").value = carry;
  });

  /* ---------------- OTP boxes ---------------- */
  boxes.forEach((box, i) => {
    box.addEventListener("input", () => {
      box.value = box.value.replace(/\D/g, "").slice(0, 1);
      if (box.value && i < boxes.length - 1) boxes[i + 1].focus();
    });
    box.addEventListener("keydown", (e) => {
      if (e.key === "Backspace" && !box.value && i > 0) boxes[i - 1].focus();
    });
    box.addEventListener("paste", (e) => {
      const text = (e.clipboardData || window.clipboardData).getData("text").replace(/\D/g, "").slice(0, 6);
      if (!text) return;
      e.preventDefault();
      boxes.forEach((b, k) => { b.value = text[k] || ""; });
      boxes[Math.min(text.length, 5)].focus();
    });
  });
  const otpValue = () => boxes.map((b) => b.value.trim()).join("");

  /* ---------------- sign in ---------------- */
  $("#loginForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    hideMsg(msg);
    const username = $("#username").value.trim();
    const password = $("#password").value;
    if (!username || !password) return showMsg(msg, "Enter your username and password.");

    const btn = $("#loginBtn");
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Signing in…';
    try {
      const res = await api("/api/login", { method: "POST", body: { username, password, role } });
      if (res.ok) {
        const next = params.get("next");
        location.href = next || res.redirect || "index.html";
        return;
      }
      if (res.need_verify) {
        pendingUser = res.username || username;
        step = "otp";
        $("#otpIntro").textContent = "This account is not verified yet. Request a code, then enter it.";
        render();
        requestCode();
        return;
      }
      showMsg(msg, res.error || "Sign in failed.");
    } catch (err) {
      showMsg(msg, "Could not reach the server. Is server.py running?");
    } finally {
      btn.disabled = false;
      btn.textContent = "Sign in";
    }
  });

  /* ---------------- create account ---------------- */
  $("#signupForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    hideMsg(msg);
    const username = $("#suUsername").value.trim();
    const email = $("#suEmail").value.trim();
    const password = $("#suPassword").value;
    const password2 = $("#suPassword2").value;

    if (!/^[A-Za-z0-9_.]{3,24}$/.test(username))
      return showMsg(msg, "Username must be 3–24 characters: letters, numbers, underscore or full stop.");
    if (!/^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/.test(email))
      return showMsg(msg, "Enter a valid e-mail address.");
    if (password.length < 8)
      return showMsg(msg, "Password must be at least 8 characters.");
    if (password !== password2)
      return showMsg(msg, "The two passwords do not match.");

    const btn = $("#signupBtn");
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Creating account…';
    try {
      const res = await api("/api/signup", { method: "POST", body: { username, email, role, password } });
      if (!res.ok) return showMsg(msg, res.error || "Could not create the account.");
      pendingUser = res.username;
      $("#otpIntro").textContent = "Enter the six-digit code sent to " + email + " to verify your account.";
      $("#demoOtpBox").classList.toggle("hidden", !res.demo_otp);
      $("#demoOtp").textContent = res.demo_otp || "";
      boxes.forEach((b) => { b.value = ""; });
      step = "otp";
      render();
    } catch (err) {
      showMsg(msg, "Could not reach the server. Is server.py running?");
    } finally {
      btn.disabled = false;
      btn.textContent = "Create account & send code";
    }
  });

  /* ---------------- verification ---------------- */
  $("#otpForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    hideMsg(otpMsg);
    const code = otpValue();
    if (code.length !== 6) return showMsg(otpMsg, "Enter all six digits.");
    const btn = $("#otpBtn");
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Verifying…';
    try {
      const res = await api("/api/verify", { method: "POST", body: { username: pendingUser, code } });
      if (!res.ok) return showMsg(otpMsg, res.error || "Verification failed.");
      step = "done";
      render();
      setTimeout(() => { location.href = res.redirect || "index.html"; }, 1200);
    } catch (err) {
      showMsg(otpMsg, "Could not reach the server.");
    } finally {
      btn.disabled = false;
      btn.textContent = "Verify & continue";
    }
  });

  async function requestCode() {
    hideMsg(otpMsg);
    const res = await api("/api/resend-otp", { method: "POST", body: { username: pendingUser } });
    if (!res.ok) return showMsg(otpMsg, res.error || "Could not generate a code.");
    $("#demoOtpBox").classList.toggle("hidden", !res.demo_otp);
    $("#demoOtp").textContent = res.demo_otp || "";
    showMsg(otpMsg, "A verification code has been generated.", "ok");
  }

  $("#resendOtp").addEventListener("click", (e) => { e.preventDefault(); requestCode(); });
  $("#backToForm").addEventListener("click", (e) => {
    e.preventDefault();
    step = "form";
    hideMsg(otpMsg);
    render();
  });

  /* ---------------- already signed in? ---------------- */
  window.DR.ready.then((user) => {
    if (!user) return;
    const box = $("#signedInBox");
    box.innerHTML = "You are already signed in as <strong>" + window.DR.escapeHtml(user.username) +
      "</strong> (" + window.DR.escapeHtml(user.role) + "). " +
      '<a href="' + (user.role === "researcher" ? "dashboard.html" : "report.html") + '">Continue</a> ' +
      'or <a href="#" id="inlineLogout">sign out</a>.';
    box.classList.remove("hidden");
    const lo = $("#inlineLogout");
    if (lo) lo.addEventListener("click", async (e) => {
      e.preventDefault();
      await api("/api/logout", { method: "POST" });
      location.reload();
    });
  });

  /* ---------------- deep links ---------------- */
  if (params.get("verify") === "1" && params.get("username")) {
    pendingUser = params.get("username");
    step = "otp";
    $("#otpIntro").textContent = "This account is not verified yet. Request a code below, then enter it.";
    render();
    requestCode();
  } else {
    render();
  }
})();
