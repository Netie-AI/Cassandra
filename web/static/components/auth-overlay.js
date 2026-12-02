(function () {
  let mode = "login";

  async function ensureOverlay() {
    if (document.getElementById("auth-overlay")) return;
    const r = await fetch("/static/components/auth-overlay.html", { cache: "no-store" });
    if (!r.ok) return;
    const html = await r.text();
    document.body.insertAdjacentHTML("beforeend", html);
    document.getElementById("auth-overlay")?.addEventListener("click", (e) => {
      if (e.target && e.target.id === "auth-overlay") closeAuthOverlay();
    });
  }

  function setMode(next) {
    mode = next === "signup" ? "signup" : "login";
    const title = document.getElementById("auth-mode-title");
    const toggleText = document.getElementById("auth-toggle-text");
    const toggleLink = document.querySelector(".glass-toggle a");
    if (title) title.textContent = mode === "login" ? "Sign in to Cassandra" : "Create your account";
    if (toggleText) toggleText.textContent = mode === "login" ? "No account?" : "Have an account?";
    if (toggleLink) toggleLink.textContent = mode === "login" ? "Create one" : "Sign in";
    const msg = document.getElementById("auth-msg");
    if (msg) msg.textContent = "";
  }

  async function openAuthOverlay(nextMode) {
    await ensureOverlay();
    setMode(nextMode || "login");
    const overlay = document.getElementById("auth-overlay");
    if (!overlay) return;
    overlay.hidden = false;
    document.getElementById("auth-email")?.focus();
  }

  function closeAuthOverlay() {
    const overlay = document.getElementById("auth-overlay");
    if (!overlay) return;
    overlay.hidden = true;
  }

  function toggleAuthMode() {
    setMode(mode === "login" ? "signup" : "login");
  }

  function authError(msg) {
    const el = document.getElementById("auth-msg");
    if (el) el.textContent = msg || "Authentication failed.";
  }

  function authSuccess(token) {
    if (token) {
      try { sessionStorage.setItem("cassandra_jwt", token); } catch (_) { /* ignore */ }
    }
    if (window.CassandraCommon?.bootstrapAuth) {
      window.CassandraCommon.bootstrapAuth().finally(() => {
        closeAuthOverlay();
        window.location.reload();
      });
      return;
    }
    closeAuthOverlay();
    window.location.reload();
  }

  async function emailAuth() {
    const email = (document.getElementById("auth-email")?.value || "").trim();
    const password = document.getElementById("auth-password")?.value || "";
    if (!email || !password) {
      authError("Email and password are required.");
      return;
    }
    const endpoint = mode === "login" ? "/api/auth/login" : "/api/auth/signup";
    try {
      const r = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      });
      const d = await r.json();
      if (!r.ok || d.error) {
        authError(d.message || d.error || "Authentication failed.");
        return;
      }
      if (d.access_token || d.token) {
        authSuccess(d.access_token || d.token);
        return;
      }
      if (mode === "signup") {
        authError("Check your inbox to confirm your account.");
      } else {
        authError("Authentication failed.");
      }
    } catch (_) {
      authError("Network error while signing in.");
    }
  }

  function oauthLogin(provider) {
    const p = String(provider || "").toLowerCase();
    if (!["google", "github", "linkedin"].includes(p)) return;
    window.location.href = `/api/auth/oauth/${encodeURIComponent(p)}`;
  }

  window.openAuthOverlay = openAuthOverlay;
  window.closeAuthOverlay = closeAuthOverlay;
  window.toggleAuthMode = toggleAuthMode;
  window.emailAuth = emailAuth;
  window.oauthLogin = oauthLogin;
})();
