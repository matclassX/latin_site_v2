/* /Users/mat/Desktop/latin_site_v2/static/v2/js/theme_global.js
   THEME GLOBAL — V1.2 (UNIFIED + ROBUST)
   - source de vérité: <html data-u-theme="…">
   - compat: applique aussi sur <body data-u-theme="…"> (le temps de migrer CSS)
   - swatches topbar (.tb-swatch[data-theme])
   - persistance localStorage
   - binding robuste: delegation + rescan pour setActive
*/
(function () {
  "use strict";

  const KEY = "latin_u_theme";
  const allowed = new Set(["acier", "ambre", "pourpre", "sauge", "gris"]);

  const root = document.documentElement;
  const body = document.body;

  const normalize = (v) => (allowed.has(v) ? v : "acier");

  const getSwatches = () =>
    Array.from(document.querySelectorAll(".tb-swatch[data-theme]"));

  const setActive = (t) => {
    const swatches = getSwatches();
    if (swatches.length === 0) return;

    swatches.forEach((b) => {
      const on = (b.dataset.theme === t);
      b.classList.toggle("is-active", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
  };

  const apply = (theme) => {
    const t = normalize(String(theme || "acier"));

    // 1) GLOBAL (source of truth)
    if (root) root.dataset.uTheme = t;

    // 2) COMPAT (si tu as encore .is-user[data-u-theme] etc.)
    if (body) body.dataset.uTheme = t;

    try { localStorage.setItem(KEY, t); } catch {}
    setActive(t);
  };

  // init
  let saved = "acier";
  try { saved = localStorage.getItem(KEY) || "acier"; } catch {}
  apply(saved);

  // bind clicks (delegation) — fonctionne même si DOM bouge / script chargé tôt
  document.addEventListener("click", (e) => {
    const b = e.target.closest(".tb-swatch[data-theme]");
    if (!b) return;
    e.preventDefault();
    apply(b.dataset.theme);
  });

  // accessibilité clavier (Enter/Espace) si focus sur une swatch
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    const b = e.target.closest(".tb-swatch[data-theme]");
    if (!b) return;
    e.preventDefault();
    apply(b.dataset.theme);
  });

  // init ARIA/role au cas où le HTML ne l’a pas (non destructif)
  const swatches0 = getSwatches();
  swatches0.forEach((b) => {
    if (!b.hasAttribute("type") && b.tagName.toLowerCase() === "button") {
      // rien: <button> ok
    }
    if (!b.hasAttribute("aria-pressed")) b.setAttribute("aria-pressed", "false");
    if (!b.hasAttribute("title") && b.getAttribute("aria-label")) {
      b.setAttribute("title", b.getAttribute("aria-label"));
    }
  });
})();
