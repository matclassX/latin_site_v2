# FICHIER : library_routes.py
# EMPLACEMENT : /Users/mat/Desktop/latin_site_v2/scripts/web/routes/library_routes.py

from __future__ import annotations

from flask import Blueprint, render_template, request, redirect, url_for

from scripts.web.db import fetch_one, fetch_all, ns
from scripts.web.auth import get_active_user, get_due_count, get_resume_phrase_id

bp_library = Blueprint("bp_library", __name__)


# -----------------------------
# HOME = /v2  (NE REDIRIGE PLUS)
# -----------------------------
@bp_library.get("/v2")
def v2_home():
    user = get_active_user()  # {id, slug}
    due_count = get_due_count(user["id"])
    resume_phrase_id = get_resume_phrase_id(user["id"])

    ctx = {
        "active_user_slug": user["slug"],
        "due_count": due_count,
        "resume_phrase_id": resume_phrase_id,
        "breadcrumb": [
            {"label": "Accueil", "current": True},
        ],
    }
    return render_template("v2/home.html", **ctx)


# ============================================================
# IMPORTANT
# ------------------------------------------------------------
# /v2/user = ESPACE UTILISATEUR = DOIT ÊTRE DANS bp_user
# (scripts/web/routes/user_routes.py)
# ------------------------------------------------------------
# On NE définit PAS /v2/user ici pour éviter collision + context incomplet.
# ============================================================


# -----------------------------
# LAUNCHER = /v2/launch
# - ✅ initialise la ligne AU DÉMARRAGE via redirect canonique
# - zéro état “— — — —” à l'ouverture
# -----------------------------
@bp_library.get("/v2/launch")
def v2_launch():
    user = get_active_user()
    due_count = get_due_count(user["id"])
    resume_phrase_id = get_resume_phrase_id(user["id"])

    author_id = request.args.get("author_id", type=int)
    work_id = request.args.get("work_id", type=int)
    part_id = request.args.get("part_id", type=int)
    paragraph_id = request.args.get("paragraph_id", type=int)

    # -------- Helpers local (sélection par défaut stable) --------
    def _first_author_id() -> int | None:
        r = fetch_one("SELECT id FROM authors ORDER BY name COLLATE NOCASE ASC, id ASC LIMIT 1")
        return int(r["id"]) if r else None

    def _first_work_id(aid: int) -> int | None:
        r = fetch_one("SELECT id FROM works WHERE author_id=? ORDER BY id ASC LIMIT 1", (int(aid),))
        return int(r["id"]) if r else None

    def _first_part_id(wid: int) -> int | None:
        r = fetch_one("SELECT id FROM parts WHERE work_id=? ORDER BY id ASC LIMIT 1", (int(wid),))
        return int(r["id"]) if r else None

    def _first_paragraph_id(pid: int) -> int | None:
        r = fetch_one("SELECT id FROM paragraphs WHERE part_id=? ORDER BY id ASC LIMIT 1", (int(pid),))
        return int(r["id"]) if r else None

    # -------- ✅ INIT AU DÉMARRAGE (serveur) --------
    # Objectif : à l’ouverture de /v2/launch, la ligne est déjà remplie.
    if not (author_id and work_id and part_id and paragraph_id):
        a0 = author_id or _first_author_id()
        w0 = work_id or (_first_work_id(a0) if a0 else None)
        p0 = part_id or (_first_part_id(w0) if w0 else None)
        g0 = paragraph_id or (_first_paragraph_id(p0) if p0 else None)

        if a0 and w0 and p0 and g0:
            return redirect(
                url_for(
                    "bp_library.v2_launch",
                    author_id=a0,
                    work_id=w0,
                    part_id=p0,
                    paragraph_id=g0,
                )
            )
        # Si DB vide / incohérente : on continue sans redirect (page affichera “—”)

    # -------- Lists pour le template --------
    authors = [ns(r) for r in fetch_all("SELECT id, name FROM authors ORDER BY name COLLATE NOCASE ASC, id ASC")]
    works = []
    parts = []
    paragraphs = []
    phrases = []

    if author_id:
        works = [
            ns(r)
            for r in fetch_all(
                "SELECT id, title FROM works WHERE author_id=? ORDER BY id ASC",
                (author_id,),
            )
        ]

    if work_id:
        parts = [
            ns(r)
            for r in fetch_all(
                "SELECT id, title FROM parts WHERE work_id=? ORDER BY id ASC",
                (work_id,),
            )
        ]

    if part_id:
        paragraphs = [
            ns(r)
            for r in fetch_all(
                "SELECT id, title FROM paragraphs WHERE part_id=? ORDER BY id ASC",
                (part_id,),
            )
        ]

    if paragraph_id:
        phrases = [
            ns(r)
            for r in fetch_all(
                "SELECT id, n, content FROM phrases WHERE paragraph_id=? ORDER BY n ASC, id ASC",
                (paragraph_id,),
            )
        ]

    ctx = {
        "active_user_slug": user["slug"],
        "due_count": due_count,
        "resume_phrase_id": resume_phrase_id,

        "authors": authors,
        "works": works,
        "parts": parts,
        "paragraphs": paragraphs,
        "phrases": phrases,

        "author_id": author_id,
        "work_id": work_id,
        "part_id": part_id,
        "paragraph_id": paragraph_id,

        "breadcrumb": [
            {"label": "Accueil", "href": url_for("bp_library.v2_home")},
            {"label": "Launcher", "current": True},
        ],
    }
    return render_template("v2/launch.html", **ctx)
