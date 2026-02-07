/* /Users/mat/Desktop/latin_site_v2/static/v2/js/study.js — V3.5.7
   - MEM OFF (ENABLE_MEM=false) : pas d’injection bouton mem
   - FocusCorrChip : masqué quand vide/— (affiche seulement ok/diff)
   - setFocusFormAction() canonique (évite URL cassées / double token)
   - Ajout wiring hidden: degre/notes/role_lat (si présents dans study.html)
   - Ne casse pas: auto-advance / tokenStage modal image / zoom / puzzle / reorder
*/

(function () {
  "use strict";

  // =========================================================
  // FLAGS
  // =========================================================
  const ENABLE_MEM = false; // <<< met à true quand tu voudras réactiver "mem"

  // ---------- Helpers ----------
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  const cssEscape = (v) => {
    if (window.CSS && typeof window.CSS.escape === "function") return window.CSS.escape(String(v));
    return String(v).replace(/["\\]/g, "\\$&");
  };

  const readLS = (k, fallback = null) => {
    try { return localStorage.getItem(k) ?? fallback; } catch { return fallback; }
  };
  const writeLS = (k, v) => {
    try { localStorage.setItem(k, v); } catch {}
  };

  const str = (v) => (v == null ? "" : String(v));
  const norm = (v) => str(v).trim().toLowerCase();
  const isEmpty = (v) => !norm(v) || norm(v) === "inconnu";

  const isUnknownCat = (cat) => {
    const c = norm(cat);
    return !c || c === "inconnu";
  };

  const isPunctTokenByMot = (mot) => {
    const m = str(mot).trim();
    if (!m) return false;
    return /^[^\w\s]$/.test(m);
  };
  const isPunctCat = (cat) => {
    const c = norm(cat);
    return c === "ponctuation" || c === "punctuation";
  };

  // Familles morpho (participe EXCLU du nominal : participe seul)
  const CAT = {
    nominal: new Set(["nom", "adjectif", "numéral", "numeral"]),
    verbal: new Set(["verbe"]),
    pronominal: new Set(["pronom"]),
  };

  // =========================================================
  // Anim Registry — V1 (bus + playAnim)
  // =========================================================
  const LatinAnim = (() => {
    const prefersReducedMotion = () =>
      window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    const ANIM_CLASS = {
      call: "a-call",
      commit: "a-commit",
      reveal: "a-reveal",
      transfer: "a-transfer",
      crown: "a-crown",
    };

    function playAnim(el, name, opts = {}) {
      if (!el || prefersReducedMotion()) return;
      const cls = ANIM_CLASS[name];
      if (!cls) return;

      const { restart = true, timeoutMs = 900, onDone = null } = opts;

      if (restart) {
        el.classList.remove(cls);
        void el.offsetWidth;
      }
      el.classList.add(cls);

      let done = false;
      const cleanup = () => {
        if (done) return;
        done = true;
        el.classList.remove(cls);
        el.removeEventListener("animationend", onEnd);
        if (typeof onDone === "function") onDone();
      };

      const onEnd = (ev) => {
        if (ev && ev.target !== el) return;
        cleanup();
      };

      el.addEventListener("animationend", onEnd, { once: true });
      window.setTimeout(cleanup, timeoutMs);
    }

    const bus = new EventTarget();
    const on = (type, handler) => bus.addEventListener(type, (e) => handler(e.detail || {}));
    const emit = (type, detail = {}) => bus.dispatchEvent(new CustomEvent(type, { detail }));

    return { playAnim, on, emit };
  })();

  // =========================================================
  // Color utils (for tokenStage)
  // =========================================================
  function parseRGB(cssColor) {
    const m = String(cssColor || "").match(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([0-9.]+))?\)/i);
    if (!m) return null;
    return { r: +m[1], g: +m[2], b: +m[3], a: m[4] == null ? 1 : +m[4] };
  }
  function darkenRGB(cssColor, factor = 0.78) {
    const c = parseRGB(cssColor);
    if (!c) return cssColor;
    const r = Math.max(0, Math.min(255, Math.round(c.r * factor)));
    const g = Math.max(0, Math.min(255, Math.round(c.g * factor)));
    const b = Math.max(0, Math.min(255, Math.round(c.b * factor)));
    return `rgb(${r}, ${g}, ${b})`;
  }

  // =========================================================
  // Toast (mini feedback)
  // =========================================================
  function toast(msg, kind = "info", ms = 1400) {
    let host = document.querySelector("#toastHost");
    if (!host) {
      host = document.createElement("div");
      host.id = "toastHost";
      host.style.position = "fixed";
      host.style.right = "14px";
      host.style.bottom = "14px";
      host.style.zIndex = "9999";
      host.style.display = "flex";
      host.style.flexDirection = "column";
      host.style.gap = "10px";
      document.body.appendChild(host);
    }

    const el = document.createElement("div");
    el.textContent = msg;
    el.style.padding = "10px 12px";
    el.style.borderRadius = "12px";
    el.style.border = "1px solid rgba(255,255,255,.14)";
    el.style.background = "rgba(20,20,24,.92)";
    el.style.color = "#fff";
    el.style.fontFamily = "system-ui";
    el.style.fontSize = "13px";
    el.style.boxShadow = "0 10px 24px rgba(0,0,0,.35)";
    el.style.opacity = "0";
    el.style.transform = "translateY(6px)";
    el.style.transition = "opacity .18s ease, transform .18s ease";
    el.dataset.kind = kind;

    host.appendChild(el);
    requestAnimationFrame(() => {
      el.style.opacity = "1";
      el.style.transform = "translateY(0)";
    });

    window.setTimeout(() => {
      el.style.opacity = "0";
      el.style.transform = "translateY(6px)";
      window.setTimeout(() => el.remove(), 200);
    }, ms);
  }

  // =========================================================
  // phrase_id extraction (robuste)
  // =========================================================
  function extractPhraseId(focusForm) {
    // 1) data-phrase-id sur #studyRoot ou form
    const root = $("#studyRoot");
    const a = root?.dataset?.phraseId || focusForm?.dataset?.phraseId || "";
    const pidA = parseInt(a, 10);
    if (pidA > 0) return pidA;

    // 2) depuis action: /v2/study/<phrase_id>/token/<token_id>/save
    const action = focusForm?.getAttribute("action") || "";
    let m = action.match(/\/study\/(\d+)\//);
    if (m) return parseInt(m[1], 10);

    // 3) depuis location.pathname
    const path = String(location.pathname || "");
    m = path.match(/\/study\/(\d+)\b/);
    if (m) return parseInt(m[1], 10);

    return 0;
  }

  function extractTokenNSrc(tokEl) {
    if (!tokEl) return 0;
    const d = tokEl.dataset || {};
    const raw =
      d.tokenNSrc ||
      d.tokenSrc ||
      d.src ||
      d.tokenN ||
      d.tokenNS ||
      d.nSrc ||
      "";
    const n = parseInt(raw, 10);
    return Number.isFinite(n) && n > 0 ? n : 0;
  }

  function boot() {
    const studyRoot = $("#studyRoot");
    const phraseLine = $("#phraseLine");
    if (!phraseLine) return;

    // Mission
    const missionAction = $("#missionAction");

    // Focus form + empty/dirty
    const focusForm = $("#focusForm");
    const focusEmpty = $("#focusEmpty");
    const focusDirty = $("#focusDirty");
    if (!focusForm) return;

    // Focus header (minimal)
    const focusMot = $("#focusMot");
    const focusCatChip = $("#focusCatChip");
    const focusCorrChip = $("#focusCorrChip");
    const groupTitle = $("#groupTitle");
    const focusTokenIdHidden = $("#focusTokenId");

    // Focus panel element (for anim)
    const focusPanel = $("#focusPanel");

    // --- PATCH: on masque le chip correction au boot (évite l’affichage “—” avant sélection)
    if (focusCorrChip) {
      focusCorrChip.textContent = "";
      focusCorrChip.style.display = "none";
    }

    // --- Focus Zoom (overlay) — robuste (ne dépend PAS de focusForm) ---
    (function initFocusZoom() {
      if (!focusPanel) return;

      function ensureZoomBtn() {
        const head = focusPanel.querySelector(".focus-head");
        if (!head) return null;

        let btn = document.querySelector("#focusZoomBtn");
        if (btn) return btn;

        btn = document.createElement("button");
        btn.type = "button";
        btn.id = "focusZoomBtn";
        btn.textContent = "zoom";
        btn.title = "Zoom focus (ESC pour fermer)";
        btn.style.marginLeft = "8px";

        const mini = head.querySelector(".focus-mini");
        if (mini) mini.prepend(btn);
        else head.appendChild(btn);

        return btn;
      }

      function setZoom(on) {
        focusPanel.classList.toggle("is-zoom", !!on);
        document.documentElement.classList.toggle("has-focus-zoom", !!on);
        const root = $("#studyRoot");
        if (root) root.classList.toggle("has-focus-zoom", !!on);
      }

      const zoomBtn = ensureZoomBtn();
      if (zoomBtn) {
        zoomBtn.addEventListener("click", (e) => {
          e.preventDefault();
          setZoom(!focusPanel.classList.contains("is-zoom"));
        });
      }

      document.addEventListener("keydown", (e) => {
        if (e.key === "Escape") setZoom(false);
      });

      document.addEventListener(
        "click",
        (e) => {
          const isZoom = focusPanel.classList.contains("is-zoom");
          if (!isZoom) return;
          if (focusPanel.contains(e.target)) return;
          if (e.target.closest && e.target.closest("#phraseLine .tok")) {
            setZoom(false);
            return;
          }
          setZoom(false);
        },
        true
      );
    })();

    // Groups (one visible at a time)
    const grpCat = $("#grpCat");
    const grpLex = $("#grpLex");
    const grpMorpho = $("#grpMorpho");
    const grpRef = $("#grpRef");

    // Reward (sens_ref in focus)
    const refSensRef = $("#refSensRef");

    // Token stage (central)
    const tokenStage = $("#tokenStage");
    const tsWord = $("#tsWord");
    const tsRay = tokenStage ? tokenStage.querySelector(".ts-ray") : null;

    // Puzzle + Reorder
    const puzzleStage = $("#puzzleStage");
    const puzzleRow = $("#puzzleRow");
    const reorderStage = $("#reorderStage");
    const sourcePool = $("#sourcePool");
    const targetSlots = $("#targetSlots");
    const validateReorder = $("#validateReorder");
    const reorderStatus = $("#reorderStatus");

    // Inputs
    const f = {
      mot: $("#f_mot"),
      categorie: $("#f_categorie"),
      lemme: $("#f_lemme"),
      sens: $("#f_sens"),

      cas: $("#f_cas"),
      nombre: $("#f_nombre"),
      genre: $("#f_genre"),

      mode: $("#f_mode"),
      temps: $("#f_temps"),
      voix: $("#f_voix"),
      personne: $("#f_personne"),
      verbe_nombre: $("#f_verbe_nombre"),

      pronom_type: $("#f_pronom_type"),
      pronom_personne: $("#f_pronom_personne"),
      pronom_nombre: $("#f_pronom_nombre"),
      pronom_genre: $("#f_pronom_genre"),

      participe_type: $("#f_participe_type"),
      participe_temps: $("#f_participe_temps"),
      participe_voix: $("#f_participe_voix"),

      // hidden (best-effort; existent seulement si tu les ajoutes dans study.html)
      degre: $("#f_degre"),
      notes: $("#f_notes"),
      role_lat: $("#f_role_lat"),
    };

    // Refs under
    const ref = {
      cat: $("#refCat"),
      lemme: $("#refLemme"),
      sens: $("#refSens"),

      cas: $("#refCas"),
      nombre: $("#refNombre"),
      genre: $("#refGenre"),

      mode: $("#refMode"),
      temps: $("#refTemps"),
      voix: $("#refVoix"),
      personne: $("#refPersonne"),
      verbe_nombre: $("#refVerbeNombre"),

      pronom_type: $("#refPronomType"),
      pronom_personne: $("#refPronomPersonne"),
      pronom_nombre: $("#refPronomNombre"),
      pronom_genre: $("#refPronomGenre"),

      participe_type: $("#refParticipeType"),
      participe_temps: $("#refParticipeTemps"),
      participe_voix: $("#refParticipeVoix"),
    };

    // Morpho groups in stack
    const morphoStack = $("#morphoStack");
    const mgrp = {
      nominal: morphoStack ? $(`[data-show="nominal"]`, morphoStack) : null,
      verbal: morphoStack ? $(`[data-show="verbal"]`, morphoStack) : null,
      pronominal: morphoStack ? $(`[data-show="pronominal"]`, morphoStack) : null,
      participe: morphoStack ? $(`[data-show="participe"]`, morphoStack) : null,
    };

    // =========================
    // Modes : color / tips
    // =========================
    const segButtons = $$(".seg-btn");
    function applyMode(mode) {
      writeLS("study_mode_v353", mode);
      segButtons.forEach((b) => b.classList.toggle("active", b.dataset.mode === mode));
      if (!studyRoot) return;
      studyRoot.classList.remove("view-raw", "view-color", "view-tips", "view-corr");
      studyRoot.classList.add(`view-${mode}`);
      studyRoot.dataset.view = mode;
    }
    segButtons.forEach((b) => b.addEventListener("click", () => applyMode(b.dataset.mode)));
    applyMode(readLS("study_mode_v353", "tips"));

    // =========================
    // Token data
    // =========================
    function getAllTokenEls() {
      return $$(".tok", phraseLine);
    }

    function tokenDataFromEl(tok) {
      const d = tok.dataset || {};
      return {
        id: d.tokenId,
        mot: d.mot,

        cat: d.cat,
        lemme: d.lemme,
        sens: d.sens,

        sensLexRef: d.sensLexRef, // GR.sens (lex)
        sensRef: d.sensRef, // GR.sens_ref (reward)

        catRef: d.catRef,
        lemmeRef: d.lemmeRef,
        catOk: Number(d.catOk || 0),

        cas: d.cas,
        nombre: d.nombre,
        genre: d.genre,
        degre: d.degre || "",

        mode: d.mode,
        temps: d.temps,
        voix: d.voix,
        personne: d.personne,
        verbeNombre: d.verbeNombre,

        pronomType: d.pronomType,
        pronomPersonne: d.pronomPersonne,
        pronomNombre: d.pronomNombre,
        pronomGenre: d.pronomGenre,

        participeType: d.participeType,
        participeTemps: d.participeTemps,
        participeVoix: d.participeVoix,

        casRef: d.casRef,
        nombreRef: d.nombreRef,
        genreRef: d.genreRef,

        modeRef: d.modeRef,
        tempsRef: d.tempsRef,
        voixRef: d.voixRef,
        personneRef: d.personneRef,
        verbeNombreRef: d.verbeNombreRef,

        pronomTypeRef: d.pronomTypeRef,
        pronomPersonneRef: d.pronomPersonneRef,
        pronomNombreRef: d.pronomNombreRef,
        pronomGenreRef: d.pronomGenreRef,

        participeTypeRef: d.participeTypeRef,
        participeTempsRef: d.participeTempsRef,
        participeVoixRef: d.participeVoixRef,

        notes: d.notes || "",
        roleLat: d.roleLat || d.role_lat || "",

        img: d.img || "",
        imgCap: d.imgCap || "",

        // best-effort token_n_src in dataset
        tokenNSrc: d.tokenNSrc || d.tokenSrc || d.src || d.tokenN || "",
      };
    }

    function findTokenEl(tokenId) {
      return phraseLine.querySelector(`.tok[data-token-id="${cssEscape(tokenId)}"]`);
    }

    function isPunctToken(d) {
      return isPunctCat(d.cat) || isPunctTokenByMot(d.mot);
    }

    // =========================
    // Group validation (STRICT vs GR when refs exist)
    // =========================
    function g1_cat_ok(d) {
      if (isPunctToken(d)) return true;
      if (isUnknownCat(d.cat)) return false;

      if (norm(d.catRef)) {
        return norm(d.cat) === norm(d.catRef);
      }
      return true;
    }

    function lemme_strict_ok(d) {
      if (!norm(d.lemmeRef)) return true;
      if (isEmpty(d.lemme)) return false;
      return norm(d.lemme) === norm(d.lemmeRef);
    }

    function sens_strict_ok(d) {
      if (!norm(d.sensLexRef)) return true;
      if (isEmpty(d.sens)) return false;
      return norm(d.sens) === norm(d.sensLexRef);
    }

    function field_strict_ok(value, refValue) {
      if (!norm(refValue)) return true;
      if (isEmpty(value)) return false;
      return norm(value) === norm(refValue);
    }

    function g2_lex_ok(d) {
      if (isPunctToken(d)) return true;
      if (!g1_cat_ok(d)) return false;

      if (isEmpty(d.lemme)) return false;
      if (!lemme_strict_ok(d)) return false;

      if (isEmpty(d.sens)) return false;
      if (!sens_strict_ok(d)) return false;

      return true;
    }

    function g3_morph_ok(d) {
      if (isPunctToken(d)) return true;
      if (!g2_lex_ok(d)) return false;

      const c = norm(d.cat);

      if (c === "participe") {
        const okType = field_strict_ok(d.participeType, d.participeTypeRef);
        const okTemps = field_strict_ok(d.participeTemps, d.participeTempsRef);
        const okVoix = field_strict_ok(d.participeVoix, d.participeVoixRef);

        if (!norm(d.participeTypeRef) && isEmpty(d.participeType)) return false;
        if (!norm(d.participeTempsRef) && isEmpty(d.participeTemps)) return false;
        if (!norm(d.participeVoixRef) && isEmpty(d.participeVoix)) return false;

        return okType && okTemps && okVoix;
      }

      if (CAT.nominal.has(c)) {
        const okCas = field_strict_ok(d.cas, d.casRef);
        const okNombre = field_strict_ok(d.nombre, d.nombreRef);
        const okGenre = field_strict_ok(d.genre, d.genreRef);

        if (!norm(d.casRef) && isEmpty(d.cas)) return false;
        if (!norm(d.nombreRef) && isEmpty(d.nombre)) return false;
        if (!norm(d.genreRef) && isEmpty(d.genre)) return false;

        return okCas && okNombre && okGenre;
      }

      if (CAT.verbal.has(c)) {
        const okMode = field_strict_ok(d.mode, d.modeRef);
        const okTemps = field_strict_ok(d.temps, d.tempsRef);
        const okVoix = field_strict_ok(d.voix, d.voixRef);

        if (!norm(d.modeRef) && isEmpty(d.mode)) return false;
        if (!norm(d.tempsRef) && isEmpty(d.temps)) return false;
        if (!norm(d.voixRef) && isEmpty(d.voix)) return false;

        const okPers = field_strict_ok(d.personne, d.personneRef);
        const okVn = field_strict_ok(d.verbeNombre, d.verbeNombreRef);

        if (norm(d.personneRef) && !okPers) return false;
        if (norm(d.verbeNombreRef) && !okVn) return false;

        return okMode && okTemps && okVoix && okPers && okVn;
      }

      if (CAT.pronominal.has(c)) {
        const anyRef =
          norm(d.pronomTypeRef) ||
          norm(d.pronomPersonneRef) ||
          norm(d.pronomNombreRef) ||
          norm(d.pronomGenreRef);

        if (!anyRef) {
          return (
            !isEmpty(d.pronomType) ||
            !isEmpty(d.pronomPersonne) ||
            !isEmpty(d.pronomNombre) ||
            !isEmpty(d.pronomGenre)
          );
        }

        return (
          field_strict_ok(d.pronomType, d.pronomTypeRef) &&
          field_strict_ok(d.pronomPersonne, d.pronomPersonneRef) &&
          field_strict_ok(d.pronomNombre, d.pronomNombreRef) &&
          field_strict_ok(d.pronomGenre, d.pronomGenreRef)
        );
      }

      return true;
    }

    function tokenComplete(d) {
      return g1_cat_ok(d) && g2_lex_ok(d) && g3_morph_ok(d);
    }

    function activeGroupForToken(d) {
      if (!g1_cat_ok(d)) return 1;
      if (!g2_lex_ok(d)) return 2;
      if (!g3_morph_ok(d)) return 3;
      return 4;
    }

    // =========================
    // Phrase token classes
    // =========================
    function applyProgressClasses() {
      getAllTokenEls().forEach((tok) => {
        const d = tokenDataFromEl(tok);
        tok.classList.remove("t0", "t1", "t2", "is-found", "is-locked");

        if (isPunctToken(d)) return;

        if (!g1_cat_ok(d)) { tok.classList.add("t0", "is-locked"); return; }
        if (!g2_lex_ok(d)) { tok.classList.add("t1"); return; }

        tok.classList.add("is-found");

        if (!g3_morph_ok(d)) { tok.classList.add("t1"); return; }
        tok.classList.add("t2");
      });
    }

    // =========================
    // Focus UI helpers
    // =========================
    function setRefUnder(el, value) {
      if (!el) return;
      const v = str(value).trim();
      el.textContent = v ? `Réf : ${v}` : "";
    }

    function hideAllGroups() {
      [grpCat, grpLex, grpMorpho, grpRef].forEach((el) => el && el.classList.add("is-hidden"));
    }
    function showGroupOnly(n) {
      hideAllGroups();
      const map = { 1: grpCat, 2: grpLex, 3: grpMorpho, 4: grpRef };
      const el = map[n];
      if (el) el.classList.remove("is-hidden");
    }
    function setGroupTitle(n) {
      if (!groupTitle) return;
      groupTitle.textContent =
        (n === 1) ? "Catégorie"
          : (n === 2) ? "Lemme / sens"
            : (n === 3) ? "Morpho"
              : "Sens ref";
    }

    function hideAllMorphoBlocks() {
      if (!morphoStack) return;
      $$(".mgrp", morphoStack).forEach((el) => el.classList.add("is-hidden"));
    }
    function showOnlyMorphoBlock(which) {
      if (!morphoStack) return;
      hideAllMorphoBlocks();
      const el = mgrp[which];
      if (el) el.classList.remove("is-hidden");
    }
    function showMorphoBlocksForCat(cat) {
      if (!morphoStack) return;
      const c = norm(cat);

      if (c === "participe") { showOnlyMorphoBlock("participe"); return; }
      if (CAT.nominal.has(c)) { showOnlyMorphoBlock("nominal"); return; }
      if (CAT.verbal.has(c)) { showOnlyMorphoBlock("verbal"); return; }
      if (CAT.pronominal.has(c)) { showOnlyMorphoBlock("pronominal"); return; }

      hideAllMorphoBlocks();
    }

    // =========================
    // CHIPS binding (Morpho)
    // =========================
    function chipRows() { return $$(".chiprow", focusForm); }
    function getChipTargetInput(row) {
      const sel = row?.dataset?.target || "";
      if (!sel) return null;
      return $(sel, focusForm);
    }

    function markDirty() {
      if (!focusDirty) return;
      focusDirty.style.display = "inline-flex";
    }
    function markDirtyOff() {
      if (focusDirty) focusDirty.style.display = "none";
    }

    function setChipRowValue(row, value) {
      const input = getChipTargetInput(row);
      if (!input || input.disabled) return;

      const v = str(value).trim();
      const prev = str(input.value).trim();
      const next = (prev && norm(prev) === norm(v)) ? "" : v;
      input.value = next;

      const chips = $$(".chip", row);
      chips.forEach((c) => c.classList.toggle("is-on", !!next && norm(c.dataset.val) === norm(next)));

      markDirty();
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.dispatchEvent(new Event("change", { bubbles: true }));
    }

    function syncChipRowSelection(row) {
      const input = getChipTargetInput(row);
      if (!input) return;
      const cur = str(input.value).trim();
      const chips = $$(".chip", row);
      chips.forEach((c) => c.classList.toggle("is-on", !!cur && norm(c.dataset.val) === norm(cur)));
    }

    function syncChipRowDisabled(row) {
      const input = getChipTargetInput(row);
      if (!input) return;
      const dis = !!input.disabled;

      row.classList.toggle("is-disabled", dis);
      $$(".chip", row).forEach((c) => {
        c.toggleAttribute("disabled", dis);
        c.setAttribute("aria-disabled", dis ? "true" : "false");
        c.classList.toggle("is-disabled", dis);
      });
    }

    function syncAllChipSelection() { chipRows().forEach(syncChipRowSelection); }
    function syncAllChipDisabled() { chipRows().forEach(syncChipRowDisabled); }

    function bindChips() {
      chipRows().forEach((row) => {
        row.addEventListener("click", (e) => {
          const chip = e.target.closest(".chip");
          if (!chip) return;
          e.preventDefault();
          setChipRowValue(row, chip.dataset.val || "");
        });
      });
    }
    bindChips();

    // =========================
    // Locks (inputs + chips)
    // =========================
    function lockInputsForState(d, optimisticCat = null) {
      const dd = optimisticCat != null ? { ...d, cat: optimisticCat } : d;

      const ok1 = g1_cat_ok(dd);

      if (f.lemme) f.lemme.disabled = !ok1;

      const lemFilled = f.lemme ? !isEmpty(f.lemme.value) : false;
      if (f.sens) f.sens.disabled = !ok1 || !lemFilled || (f.lemme && f.lemme.disabled);

      const ok2 = g2_lex_ok(dd);
      const morphoKeys = [
        "cas", "nombre", "genre",
        "mode", "temps", "voix", "personne", "verbe_nombre",
        "pronom_type", "pronom_personne", "pronom_nombre", "pronom_genre",
        "participe_type", "participe_temps", "participe_voix",
      ];
      morphoKeys.forEach((k) => f[k] && (f[k].disabled = !ok2));

      syncAllChipDisabled();
    }

    // =========================================================
    // PATCH V3.5.7: action canonique (évite URL cassées)
    // =========================================================
    function setFocusFormAction(tokenId) {
      const phraseId = extractPhraseId(focusForm);
      const tid = parseInt(tokenId, 10);
      if (!phraseId || !Number.isFinite(tid) || tid <= 0) return;
      focusForm.setAttribute("action", `/v2/study/${phraseId}/token/${tid}/save`);
    }

    // =========================================================
    // Memory button (in focus head) — DISABLED by flag
    // =========================================================
    let memBtn = null;

    function ensureMemBtn() {
      if (!ENABLE_MEM) return null;
      if (!focusPanel) return null;
      const head = focusPanel.querySelector(".focus-head");
      if (!head) return null;

      const mini = head.querySelector(".focus-mini") || head;

      memBtn = document.querySelector("#focusMemBtn");
      if (memBtn) return memBtn;

      memBtn = document.createElement("button");
      memBtn.type = "button";
      memBtn.id = "focusMemBtn";
      memBtn.textContent = "mem";
      memBtn.title = "Ajouter ce lexème à la mémoire";
      memBtn.style.marginLeft = "8px";
      memBtn.style.opacity = ".9";

      mini.prepend(memBtn);
      return memBtn;
    }

    function canMemForToken(d) {
      if (!d) return false;
      if (isPunctToken(d)) return false;
      if (!g1_cat_ok(d)) return false;
      return g2_lex_ok(d);
    }

    async function postMemoryAdd(tokEl, d) {
      const phrase_id = extractPhraseId(focusForm);
      const token_n_src = extractTokenNSrc(tokEl);

      if (!phrase_id) {
        toast("Mémoire: phrase_id introuvable", "error", 1600);
        return;
      }
      if (!token_n_src) {
        toast("Mémoire: token_n_src manquant (ajoute data-token-n-src)", "error", 2200);
        return;
      }

      const payload = {
        phrase_id,
        token_n_src,
        categorie: str(d.cat).trim(),
        lemma: str(d.lemme).trim(),
        sens: str(d.sens).trim(),
        ref_lemma: str(d.lemmeRef || "").trim(),
        ref_sens: str(d.sensLexRef || "").trim(),
      };

      try {
        memBtn && (memBtn.disabled = true);

        const res = await fetch("/v2/memory/add", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
          credentials: "same-origin",
        });

        const js = await res.json().catch(() => null);

        if (!res.ok) {
          const reason = js?.reason || `HTTP ${res.status}`;
          toast(`Mémoire: erreur (${reason})`, "error", 1800);
          return;
        }

        if (js && js.ok) {
          toast("Ajouté à la mémoire ✓", "ok", 1200);
          if (focusPanel) LatinAnim.playAnim(focusPanel, "commit", { timeoutMs: 850 });
        } else {
          toast(`Mémoire: ignoré (${js?.reason || "?"})`, "info", 1600);
        }
      } catch (e) {
        toast("Mémoire: réseau/serveur indisponible", "error", 1800);
      } finally {
        memBtn && (memBtn.disabled = false);
      }
    }

    function wireMemBtn() {
      if (!ENABLE_MEM) return;
      const btn = ensureMemBtn();
      if (!btn) return;
      btn.addEventListener("click", (e) => {
        e.preventDefault();
        const tokEl = $("#phraseLine .tok.is-focused");
        if (!tokEl) return;

        const d = tokenDataFromEl(tokEl);
        if (!canMemForToken(d)) {
          toast("Mémoire: remplis catégorie + lemme + sens", "info", 1400);
          return;
        }
        postMemoryAdd(tokEl, d);
      });
    }
    wireMemBtn();

    function updateMemBtnState(d) {
      if (!ENABLE_MEM) return;
      const btn = ensureMemBtn();
      if (!btn) return;
      const ok = canMemForToken(d);
      btn.disabled = !ok;
      btn.style.opacity = ok ? ".95" : ".45";
      btn.title = ok ? "Ajouter ce lexème à la mémoire" : "Mémoire: nécessite catégorie + lemme + sens";
    }

    // =========================================================
    // Focus fill
    // =========================================================
    function fillFocusFromToken(d) {
      if (focusMot) focusMot.textContent = d.mot || "";
      if (focusCatChip) focusCatChip.textContent = norm(d.cat) ? d.cat : "inconnu";

      // chip correction: UNIQUEMENT ok/diff, sinon cacher
      if (focusCorrChip) {
        const hasRef = !!norm(d.catRef);
        let v = "";
        if (hasRef) {
          v = Number(d.catOk || 0) === 1 ? "ok" : (isUnknownCat(d.cat) ? "" : "diff");
        }
        focusCorrChip.textContent = v;
        focusCorrChip.style.display = v ? "" : "none";
      }

      if (focusTokenIdHidden) focusTokenIdHidden.value = d.id || "";
      setFocusFormAction(d.id);

      if (f.mot) f.mot.value = d.mot || "";
      if (f.categorie) f.categorie.value = d.cat || "inconnu";
      if (f.lemme) f.lemme.value = d.lemme || "";
      if (f.sens) f.sens.value = d.sens || "";

      // hidden best-effort
      if (f.degre) f.degre.value = d.degre || "";
      if (f.notes) f.notes.value = d.notes || "";
      if (f.role_lat) f.role_lat.value = d.roleLat || "";

      setRefUnder(ref.cat, d.catRef || "");
      setRefUnder(ref.lemme, d.lemmeRef || "");
      setRefUnder(ref.sens, d.sensLexRef || "");

      if (f.cas) f.cas.value = d.cas || "";
      if (f.nombre) f.nombre.value = d.nombre || "";
      if (f.genre) f.genre.value = d.genre || "";

      if (f.mode) f.mode.value = d.mode || "";
      if (f.temps) f.temps.value = d.temps || "";
      if (f.voix) f.voix.value = d.voix || "";
      if (f.personne) f.personne.value = d.personne || "";
      if (f.verbe_nombre) f.verbe_nombre.value = d.verbeNombre || "";

      if (f.pronom_type) f.pronom_type.value = d.pronomType || "";
      if (f.pronom_personne) f.pronom_personne.value = d.pronomPersonne || "";
      if (f.pronom_nombre) f.pronom_nombre.value = d.pronomNombre || "";
      if (f.pronom_genre) f.pronom_genre.value = d.pronomGenre || "";

      if (f.participe_type) f.participe_type.value = d.participeType || "";
      if (f.participe_temps) f.participe_temps.value = d.participeTemps || "";
      if (f.participe_voix) f.participe_voix.value = d.participeVoix || "";

      setRefUnder(ref.cas, d.casRef || "");
      setRefUnder(ref.nombre, d.nombreRef || "");
      setRefUnder(ref.genre, d.genreRef || "");

      setRefUnder(ref.mode, d.modeRef || "");
      setRefUnder(ref.temps, d.tempsRef || "");
      setRefUnder(ref.voix, d.voixRef || "");
      setRefUnder(ref.personne, d.personneRef || "");
      setRefUnder(ref.verbe_nombre, d.verbeNombreRef || "");

      setRefUnder(ref.pronom_type, d.pronomTypeRef || "");
      setRefUnder(ref.pronom_personne, d.pronomPersonneRef || "");
      setRefUnder(ref.pronom_nombre, d.pronomNombreRef || "");
      setRefUnder(ref.pronom_genre, d.pronomGenreRef || "");

      setRefUnder(ref.participe_type, d.participeTypeRef || "");
      setRefUnder(ref.participe_temps, d.participeTempsRef || "");
      setRefUnder(ref.participe_voix, d.participeVoixRef || "");

      showMorphoBlocksForCat(d.cat);

      const g = activeGroupForToken(d);
      setGroupTitle(g);
      showGroupOnly(g);

      const ok = tokenComplete(d);
      if (refSensRef) {
        refSensRef.textContent = ok ? (str(d.sensRef).trim() || "—") : "—";
        refSensRef.classList.toggle("is-locked", !ok);
      }

      syncAllChipSelection();
      lockInputsForState(d);

      if (focusEmpty) focusEmpty.style.display = "none";

      updateMemBtnState(d);
    }

    // =========================
    // TokenStage feedback + CLICKABILITY FIX
    // =========================
    function stageOfSelectedToken(d) {
      if (isPunctToken(d)) return 0;
      if (!g1_cat_ok(d)) return 0;
      if (!g2_lex_ok(d)) return 1;
      if (!g3_morph_ok(d)) return 2;
      return 3;
    }

    function ensureTokenStageInteractive() {
      if (!tokenStage) return;
      tokenStage.style.pointerEvents = "auto";
      tokenStage.setAttribute("aria-hidden", "false");
      if (tsRay) tsRay.style.pointerEvents = "none";
    }

    function updateTokenStage(tokEl, d) {
      if (!tokenStage || !tsWord) return;

      tokenStage.classList.remove("is-hidden");
      ensureTokenStageInteractive();

      tsWord.textContent = d?.mot || "—";

      let base = "";
      try { base = window.getComputedStyle(tokEl).color || ""; } catch { base = ""; }

      if (base) {
        tokenStage.style.setProperty("--ts-accent-base", base);
        tokenStage.style.setProperty("--ts-accent-dark", darkenRGB(base, 0.74));
      } else {
        tokenStage.style.removeProperty("--ts-accent-base");
        tokenStage.style.removeProperty("--ts-accent-dark");
      }

      tokenStage.classList.remove("ts0", "ts1", "ts2", "ts3");
      const s = stageOfSelectedToken(d);
      tokenStage.classList.add(s === 0 ? "ts0" : s === 1 ? "ts1" : s === 2 ? "ts2" : "ts3");
    }

    // =========================
    // Image Modal — tokenStage ONLY
    // =========================
    function bindFinalTokenClicks() {
      if (!tokenStage) return;

      const modal = $("#imgModal");
      const modalImg = $("#imgModalImg");
      const modalCap = $("#imgModalCap");
      if (!modal || !modalImg || !modalCap) return;

      function openModal(src, caption) {
        modalImg.onerror = () => { closeModal(); };
        modalImg.src = src;
        modalImg.alt = caption || "token";
        modalCap.textContent = caption || "";
        modal.hidden = false;
        document.documentElement.classList.add("modal-open");
      }
      function closeModal() {
        modal.hidden = true;
        modalImg.src = "";
        modalImg.onerror = null;
        document.documentElement.classList.remove("modal-open");
      }

      modal.addEventListener("click", (e) => {
        const close = e.target && e.target.getAttribute && e.target.getAttribute("data-close");
        if (close) closeModal();
      });
      window.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && !modal.hidden) closeModal();
      });

      function currentTokenEl() {
        return $("#phraseLine .tok.is-focused");
      }

      tokenStage.addEventListener("click", () => {
        const tok = currentTokenEl();
        if (!tok) return;
        if (!tok.classList.contains("t2")) return; // final only
        const src = tok.dataset.img;
        if (!src) return;

        const caption = tok.dataset.imgCap || tok.dataset.mot || tok.textContent.trim() || "";
        openModal(src, caption);
      });

      function refreshStageClickable() {
        const tok = currentTokenEl();
        const ok = !!(tok && tok.classList.contains("t2") && tok.dataset.img);
        tokenStage.classList.toggle("is-img", ok);
        tokenStage.setAttribute("title", ok ? "Ouvrir l’image (token validé)" : "");
        ensureTokenStageInteractive();
      }

      window.__refreshTokenStageImg = refreshStageClickable;
      refreshStageClickable();
    }

    // =========================
    // Selection
    // =========================
    let selectedId = null;
    let lastDoneAll = false;

    function clearFocusedUI() {
      getAllTokenEls().forEach((t) => t.classList.remove("is-focused"));
    }

    function selectToken(tokenId, opts = {}) {
      const tok = findTokenEl(tokenId);
      if (!tok) return;

      selectedId = String(tokenId);
      writeLS("study_last_token", selectedId);

      clearFocusedUI();
      tok.classList.add("is-focused");

      const d = tokenDataFromEl(tok);
      fillFocusFromToken(d);
      updateTokenStage(tok, d);

      tok.classList.remove("flash");
      void tok.offsetWidth;
      tok.classList.add("flash");
      setTimeout(() => tok.classList.remove("flash"), 260);

      markDirtyOff();

      applyProgressClasses();
      renderPuzzleAndStages();
      renderMission(computeMission());
      if (window.__refreshTokenStageImg) window.__refreshTokenStageImg();
    }

    phraseLine.addEventListener("click", (e) => {
      const tok = e.target.closest(".tok");
      if (!tok) return;
      const tokenId = tok.dataset.tokenId;
      if (!tokenId) return;
      selectToken(tokenId, { scroll: false });
    });

    // =========================
    // Dirty tracking
    // =========================
    function bindDirtyInputs() {
      $$("input, select, textarea", focusForm).forEach((el) => {
        el.addEventListener("input", markDirty);
        el.addEventListener("change", markDirty);
      });
    }
    bindDirtyInputs();

    // =========================================================
    // AUTO-ADVANCE AFTER SAVE
    // =========================================================
    const SS_KEY_ADV = "study_adv_from_token";

    function nextIncompleteTokenId() {
      const toks = getAllTokenEls().map(tokenDataFromEl).filter((t) => !isPunctToken(t));
      const next = toks.find((t) => !tokenComplete(t));
      return next ? next.id : (toks[0]?.id || null);
    }

    function autoAdvanceIfNeeded() {
      if (!selectedId) return;
      const curEl = findTokenEl(selectedId);
      if (!curEl) return;
      const curD = tokenDataFromEl(curEl);
      if (!tokenComplete(curD)) return;

      const nxt = nextIncompleteTokenId();
      if (nxt && nxt !== selectedId) {
        selectToken(nxt, { scroll: true });
      }
    }

    focusForm.addEventListener("submit", () => {
      try { sessionStorage.setItem(SS_KEY_ADV, String(selectedId || "")); } catch {}
      markDirtyOff();
    });

    // =========================
    // Puzzle + Reorder (inchangé)
    // =========================
    function findPuzzleTile(tokenId) {
      if (!puzzleRow) return null;
      return puzzleRow.querySelector(`.pz-tile[data-token-id="${cssEscape(tokenId)}"]`);
    }

    function revealPuzzleTile(tile, sensRef) {
      if (!tile) return;
      tile.classList.remove("is-locked");
      tile.classList.add("is-open");
      tile.setAttribute("aria-disabled", "false");
      tile.removeAttribute("disabled");
      const lockEl = $(".pz-lock", tile);
      const refEl = $(".pz-ref", tile);
      if (lockEl) lockEl.classList.add("is-hidden");
      if (refEl) {
        refEl.classList.remove("is-hidden");
        refEl.textContent = str(sensRef).trim() || "—";
      }
    }

    function lockPuzzleTile(tile) {
      if (!tile) return;
      tile.classList.add("is-locked");
      tile.classList.remove("is-open");
      tile.setAttribute("aria-disabled", "true");
      tile.setAttribute("disabled", "disabled");
      const lockEl = $(".pz-lock", tile);
      const refEl = $(".pz-ref", tile);
      if (lockEl) lockEl.classList.remove("is-hidden");
      if (refEl) refEl.classList.add("is-hidden");
    }

    function allPuzzleComplete() {
      const toks = getAllTokenEls().map(tokenDataFromEl).filter((t) => !isPunctToken(t));
      if (toks.length === 0) return false;
      return toks.every((t) => tokenComplete(t));
    }

    function renderPuzzleAndStages() {
      if (!puzzleRow) return;

      const toks = getAllTokenEls().map(tokenDataFromEl);
      toks.forEach((t) => {
        const tile = findPuzzleTile(t.id);
        if (!tile) return;

        if (isPunctToken(t)) {
          tile.classList.add("is-skip");
          revealPuzzleTile(tile, "");
          return;
        }

        if (tokenComplete(t)) revealPuzzleTile(tile, t.sensRef);
        else lockPuzzleTile(tile);
      });

      const doneAll = allPuzzleComplete();
      if (puzzleStage) puzzleStage.dataset.ready = doneAll ? "1" : "0";

      if (reorderStage) {
        reorderStage.classList.toggle("is-hidden", !doneAll);
        reorderStage.dataset.ready = doneAll ? "1" : "0";
      }

      lastDoneAll = doneAll;
    }

    // =========================
    // Mission (minimal)
    // =========================
    function computeMission() {
      const toks = getAllTokenEls().map(tokenDataFromEl).filter((t) => !isPunctToken(t));
      const next = toks.find((t) => !tokenComplete(t));
      return next
        ? { text: "Compléter le prochain token.", tokenId: next.id }
        : { text: "Puzzle complet : réordonnez.", tokenId: toks[0]?.id || null };
    }

    function renderMission(m) {
      if (!missionAction) return;
      missionAction.textContent = m?.text || "—";
      missionAction.onclick = () => {
        if (m?.tokenId) selectToken(m.tokenId, { scroll: true });
      };
    }

    // =========================
    // Init
    // =========================
    hideAllGroups();
    if (grpCat) grpCat.classList.remove("is-hidden");
    setGroupTitle(1);
    hideAllMorphoBlocks();

    applyProgressClasses();
    renderPuzzleAndStages();
    renderMission(computeMission());

    bindFinalTokenClicks();

    const last = readLS("study_last_token", null);
    if (last && findTokenEl(last)) {
      selectToken(last, { scroll: false });
    } else {
      const first = getAllTokenEls().map(tokenDataFromEl).find((t) => !isPunctToken(t));
      if (first) selectToken(first.id, { scroll: false });
      else {
        if (focusEmpty) focusEmpty.style.display = "block";
        if (tokenStage) tokenStage.classList.add("is-hidden");
      }
    }

    // Auto-advance si on revient d’un "Sauver" (reload après POST/redirect)
    try {
      const advFrom = sessionStorage.getItem(SS_KEY_ADV) || "";
      if (advFrom) {
        sessionStorage.removeItem(SS_KEY_ADV);
        autoAdvanceIfNeeded();
      }
    } catch {}

    syncAllChipDisabled();
    syncAllChipSelection();
    if (window.__refreshTokenStageImg) window.__refreshTokenStageImg();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
