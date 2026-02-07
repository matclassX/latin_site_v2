/* =========================================================
   Card Zoom Overlay (global)
   - Open: click .js-card-zoom
   - Close: click backdrop / close btn / Esc
   ========================================================= */

   (function(){
    "use strict";
  
    const overlay = document.getElementById("cardZoom");
    if(!overlay) return;
  
    const inner   = document.getElementById("cardZoomInner");
    const closeBt = document.getElementById("cardZoomClose");
  
    const open = (node) => {
      if(!node) return;
      inner.innerHTML = "";
      inner.appendChild(node.cloneNode(true));
      overlay.classList.add("is-open");
      overlay.setAttribute("aria-hidden", "false");
      document.documentElement.style.overflow = "hidden";
    };
  
    const close = () => {
      overlay.classList.remove("is-open");
      overlay.setAttribute("aria-hidden", "true");
      inner.innerHTML = "";
      document.documentElement.style.overflow = "";
    };
  
    // Click to open
    document.addEventListener("click", (e) => {
      const trigger = e.target.closest(".js-card-zoom");
      if(trigger){
        e.preventDefault();
        open(trigger);
        return;
      }
  
      // close when clicking outside panel
      if(overlay.classList.contains("is-open")){
        const panel = e.target.closest(".cardZoom__panel");
        if(!panel && e.target === overlay) close();
      }
    });
  
    closeBt?.addEventListener("click", close);
  
    // ESC
    window.addEventListener("keydown", (e) => {
      if(e.key === "Escape" && overlay.classList.contains("is-open")) close();
    });
  })();
  