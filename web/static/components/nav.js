(function () {
  async function injectNav() {
    if (document.querySelector(".cassandra-nav")) return;
    const r = await fetch("/static/components/nav.html", { cache: "no-store" });
    if (!r.ok) return;
    const html = await r.text();
    document.body.insertAdjacentHTML("afterbegin", html);
    bindNav();
  }

  function bindNav() {
    const path = window.location.pathname;
    document.querySelectorAll(".cassandra-nav .nav-link").forEach((a) => {
      if (a.getAttribute("href") === path) a.classList.add("active");
    });

    const CC = window.CassandraCommon;
    const currentLang = (CC && CC.detectLang ? CC.detectLang() : "en") || "en";
    document.querySelectorAll(".cassandra-nav .lang-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.lang === currentLang);
      btn.addEventListener("click", () => {
        const lang = btn.dataset.lang || "en";
        if (typeof window.setLang === "function") window.setLang(lang);
        if (CC && typeof CC.setLang === "function") CC.setLang(lang);
        window.dispatchEvent(new CustomEvent("cassandra:lang", { detail: { lang } }));
      });
    });

    document.getElementById("theme-toggle-global")?.addEventListener("click", () => {
      if (CC && typeof CC.toggleTheme === "function") CC.toggleTheme();
    });

    if (CC && typeof CC.bootstrapAuth === "function") {
      CC.bootstrapAuth().finally(() => {
        if (typeof CC.renderAccountMenu === "function") CC.renderAccountMenu();
      });
    } else if (CC && typeof CC.renderAccountMenu === "function") {
      CC.renderAccountMenu();
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", injectNav);
  } else {
    injectNav();
  }
})();
