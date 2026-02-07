/* /Users/mat/Desktop/latin_site_v2/static/v2/js/cards.js — V2.0
   - Flip au clic / clavier
   - Charge le back au 1er flip (ou au hover/focus)
   - Fallback texte si back absent (404)
*/
(function () {
    "use strict";
  
    const cards = Array.from(document.querySelectorAll(".c-card--flip"));
    if (!cards.length) return;
  
    const isActionTarget = (t) => !!(t && t.closest && t.closest("a,button,input,select,textarea,label"));
  
    const ensureBackLoaded = (card) => {
      const img = card.querySelector(".c-back-img");
      if (!img) return;
  
      // déjà chargée ?
      if (img.getAttribute("src")) return;
  
      const url = card.dataset.back || img.dataset.src || "";
      if (!url) {
        // pas d’URL -> fallback immédiat
        img.style.display = "none";
        const fb = card.querySelector(".c-back-fallback");
        if (fb) fb.hidden = false;
        return;
      }
  
      img.src = url;
  
      img.addEventListener(
        "error",
        () => {
          img.style.display = "none";
          const fb = card.querySelector(".c-back-fallback");
          if (fb) fb.hidden = false;
        },
        { once: true }
      );
    };
  
    const flip = (card) => {
      // avant flip, on assure que le back est prêt
      ensureBackLoaded(card);
      card.classList.toggle("is-flipped");
    };
  
    cards.forEach((card) => {
      // précharge discret au survol / focus (sans flip)
      card.addEventListener("mouseenter", () => ensureBackLoaded(card), { passive: true });
      card.addEventListener("focus", () => ensureBackLoaded(card), { passive: true });
  
      card.addEventListener("click", (e) => {
        if (isActionTarget(e.target)) return;
        flip(card);
      });
  
      card.addEventListener("keydown", (e) => {
        // Enter / Space -> flip
        if (e.key === "Enter" || e.key === " ") {
          if (isActionTarget(e.target)) return;
          e.preventDefault();
          flip(card);
        }
        // Escape -> remet en front
        if (e.key === "Escape") {
          card.classList.remove("is-flipped");
        }
      });
    });
  })();
  /* =========================================================
   Cards — Zoom overlay (morpho-style)
   - Button ".js-card-zoom" inside each .c-card
   - Uses data-front / data-back and current flip state
   ========================================================= */

(function(){
    "use strict";
  
    const $ = (sel, root=document) => root.querySelector(sel);
  
    const overlay = $("#cardZoom");
    if(!overlay) return;
  
    const inner   = $("#cardZoomInner");
    const closeBt = $("#cardZoomClose");
    const titleEl = $("#cardZoomTitle");
    const metaEl  = overlay.querySelector(".cardZoom__meta");
  
    const open = ({src, title, meta}) => {
      inner.innerHTML = "";
      const img = document.createElement("img");
      img.alt = title || "Carte";
      img.src = src;
      inner.appendChild(img);
  
      titleEl.textContent = title || "Carte";
      metaEl.textContent = meta || "";
  
      overlay.classList.add("is-open");
      overlay.setAttribute("aria-hidden", "false");
      document.documentElement.style.overflow = "hidden";
    };
  
    const close = () => {
      overlay.classList.remove("is-open");
      overlay.setAttribute("aria-hidden", "true");
      inner.innerHTML = "";
      metaEl.textContent = "";
      document.documentElement.style.overflow = "";
    };
  
    // Close actions
    closeBt?.addEventListener("click", close);
    overlay.addEventListener("click", (e) => {
      // close when clicking the backdrop (outside panel)
      if(e.target === overlay) close();
    });
    window.addEventListener("keydown", (e) => {
      if(e.key === "Escape" && overlay.classList.contains("is-open")) close();
    });
  
    // Open on Zoom button
    document.addEventListener("click", (e) => {
      const btn = e.target.closest(".js-card-zoom");
      if(!btn) return;
  
      const card = btn.closest(".c-card");
      if(!card) return;
  
      const key = card.getAttribute("data-card-key") || "";
      const front = card.getAttribute("data-front");
      const back  = card.getAttribute("data-back");
  
      // if the card is currently flipped (CSS class usually toggled)
      // We'll detect by checking a common active class; fallback = front.
      const isFlipped = card.classList.contains("is-flipped") || card.classList.contains("flip") || card.getAttribute("aria-pressed")==="true";
      const src = (isFlipped && back) ? back : (front || back);
  
      // title: prefer visible name
      const nameEl = card.querySelector(".c-front__name");
      const title = nameEl ? nameEl.textContent.trim() : (key || "Carte");
  
      const stateChip = card.querySelector(".c-chip");
      const state = stateChip ? stateChip.textContent.trim() : "";
      const meta = [key, state].filter(Boolean).join(" · ");
  
      if(src) open({src, title, meta});
    });
  
  })();
  
  