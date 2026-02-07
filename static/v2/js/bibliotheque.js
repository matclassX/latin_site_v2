/* /Users/mat/Desktop/latin_site_v2/static/v2/js/bibliotheque.js
   BIBLIOTHÈQUE — V1.0
   - Filtre local des tuiles (si champ #bibSearch présent)
   - Scroll vers la section lecture (si présente)
*/
(function(){
  "use strict";

  // 1) Filtre local (optionnel)
  const input = document.getElementById("bibSearch");
  const grid  = document.getElementById("bibGrid");
  const count = document.getElementById("bibCount");

  if (input && grid) {
    const items = Array.from(grid.querySelectorAll(".u-bib-item[data-q]"));

    const apply = () => {
      const q = (input.value || "").trim().toLowerCase();
      let shown = 0;
      for (const el of items) {
        const hay = el.getAttribute("data-q") || "";
        const ok = !q || hay.includes(q);
        el.style.display = ok ? "" : "none";
        if (ok) shown++;
      }
      if (count) count.textContent = String(shown);
    };

    input.addEventListener("input", apply);
    apply();
  }

  // 2) Scroll vers la lecture si elle est ouverte (optionnel mais agréable)
  const reading = document.querySelector(".u-panel--reading");
  if (reading) {
    // petite temporisation: laisse le layout se stabiliser (fonts, etc.)
    window.setTimeout(() => {
      try {
        reading.scrollIntoView({ behavior: "smooth", block: "start" });
      } catch {}
    }, 50);
  }
})();
