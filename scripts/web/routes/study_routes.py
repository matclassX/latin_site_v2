# latin_site_v2/scripts/web/routes/study_routes.py
from __future__ import annotations

from typing import Any, Dict, List
from types import SimpleNamespace

from flask import Blueprint, render_template, request, redirect, url_for, abort, flash

from scripts.web.db import fetch_one, fetch_all, execute

# NOTE: current_user_id doit renvoyer un int (ou convertible int)
from scripts.web.auth import current_user_id

# ✅ Cartes / SRS : stockage silencieux au "Sauver"
from scripts.web.services.cards_service import (
    maybe_store_lexeme_card_for_token,
    cards_tables_ready,
)

# ✅ Progression / reprise : user_phrase_progress (UPSERT) au "Sauver"
from scripts.web.services.progress_service import touch_progress_on_save

bp_study = Blueprint("bp_study", __name__)


# ------------------------------------------------------------
# Helpers (DB/schema introspection) — safe, no assumptions
# ------------------------------------------------------------
def ns(row: Any):
    """Row (sqlite3.Row/dict) -> objet à attributs (row.id, row.title, etc.)."""
    if row is None:
        return None
    try:
        return SimpleNamespace(**dict(row))
    except Exception:
        # fallback si jamais row est un tuple
        return SimpleNamespace(**{str(i): v for i, v in enumerate(row)})


def table_exists(table: str) -> bool:
    r = fetch_one(
        "SELECT 1 AS ok FROM sqlite_master WHERE type='table' AND name=? LIMIT 1",
        (table,),
    )
    return bool(r)


def table_has_column(table: str, column: str) -> bool:
    if not table_exists(table):
        return False
    rows = fetch_all(f"PRAGMA table_info({table})", ())
    # PRAGMA table_info: cid, name, type, notnull, dflt_value, pk
    for rr in rows or []:
        try:
            if rr["name"] == column:
                return True
        except Exception:
            # tuple fallback
            if len(rr) >= 2 and rr[1] == column:
                return True
    return False


def ga_cols_present() -> Dict[str, bool]:
    cols = [
        "id",
        "user_id", "phrase_id", "token_n_src",
        "token_n_reord",
        "mot", "lemme", "sens", "sens_ref", "categorie", "marker7",
        "cas", "nombre", "genre", "degre",
        "mode", "temps", "voix", "personne", "verbe_nombre",
        "pronom_type", "pronom_personne", "pronom_nombre", "pronom_genre",
        "participe_type", "participe_temps", "participe_voix",
        "notes", "role_lat", "state",
        "updated_at",
    ]
    return {c: table_has_column("grammatical_analysis", c) for c in cols}


def gr_cols_present() -> Dict[str, bool]:
    cols = [
        "phrase_id", "token_n_src",
        "token_n_reord",
        "mot", "lemme", "sens", "sens_ref", "categorie", "marker7",
        "cas", "nombre", "genre", "degre",
        "mode", "temps", "voix", "personne", "verbe_nombre",
        "pronom_type", "pronom_personne", "pronom_nombre", "pronom_genre",
        "participe_type", "participe_temps", "participe_voix",
        "notes", "role_lat", "state",
    ]
    return {c: table_has_column("grammatical_reference", c) for c in cols}


def has_grammatical_reference() -> bool:
    return table_exists("grammatical_reference")


# ------------------------------------------------------------
# GA init (user-scopé) — V4.1 strict
# ------------------------------------------------------------
def ensure_ga_for_phrase(user_id: int, phrase_id: int) -> None:
    """
    Assure qu'il existe 1 ligne grammatical_analysis par token pour (user_id, phrase_id).
    Source = tokens.
    Idempotent grâce à UNIQUE(user_id, phrase_id, token_n_src) + INSERT OR IGNORE.
    """
    if not table_exists("grammatical_analysis"):
        return

    # déjà initialisé ?
    row = fetch_one(
        "SELECT 1 AS ok FROM grammatical_analysis WHERE user_id=? AND phrase_id=? LIMIT 1",
        (int(user_id), int(phrase_id)),
    )
    if row:
        return

    toks = fetch_all(
        """
        SELECT token_n_src, token_n_reord, mot, marker7
        FROM tokens
        WHERE phrase_id=?
        ORDER BY token_n_src
        """,
        (int(phrase_id),),
    )
    if not toks:
        return

    sql = """
    INSERT OR IGNORE INTO grammatical_analysis
      (user_id, phrase_id, token_n_src, token_n_reord, mot, marker7,
       lemme, sens, sens_ref, categorie,
       cas, nombre, genre, degre,
       mode, temps, voix, personne, verbe_nombre,
       pronom_type, pronom_personne, pronom_nombre, pronom_genre,
       participe_type, participe_temps, participe_voix,
       notes, role_lat, state)
    VALUES
      (?,?,?,?,?,?,  '', '', '', 'inconnu',
       '', '', '', '',
       '', '', '', '', '',
       '', '', '', '',
       '', '', '',
       '', '', 0)
    """
    for t in toks:
        execute(
            sql,
            (
                int(user_id),
                int(phrase_id),
                int(t["token_n_src"]),
                int(t["token_n_reord"] or 0),
                t["mot"],
                t["marker7"] or "",
            ),
        )


# ------------------------------------------------------------
# Context loader — V4.1 strict
# ------------------------------------------------------------
def load_context_for_phrase(user_id: int, phrase_id: int) -> Dict[str, Any]:
    phrase_row = fetch_one(
        "SELECT id, paragraph_id, n, content FROM phrases WHERE id=?",
        (int(phrase_id),),
    )
    if not phrase_row:
        abort(404, "Phrase introuvable")
    phrase = ns(phrase_row)

    ensure_ga_for_phrase(int(user_id), int(phrase_id))

    # --- prev/next (dans le même paragraphe, basé sur phrases.n) ---
    prev_row = fetch_one(
        "SELECT id FROM phrases WHERE paragraph_id=? AND n < ? ORDER BY n DESC LIMIT 1",
        (int(phrase.paragraph_id), int(phrase.n)),
    )
    next_row = fetch_one(
        "SELECT id FROM phrases WHERE paragraph_id=? AND n > ? ORDER BY n ASC LIMIT 1",
        (int(phrase.paragraph_id), int(phrase.n)),
    )
    prev_phrase_id = int(prev_row["id"]) if prev_row else None
    next_phrase_id = int(next_row["id"]) if next_row else None

    ga_cols = ga_cols_present()
    gr_cols = gr_cols_present()

    ga_select: List[str] = []
    if (
        table_exists("grammatical_analysis")
        and ga_cols.get("user_id")
        and ga_cols.get("phrase_id")
        and ga_cols.get("token_n_src")
    ):
        for c in (
            "id", "mot", "lemme", "sens", "sens_ref", "categorie", "marker7",
            "cas", "nombre", "genre", "degre",
            "mode", "temps", "voix", "personne", "verbe_nombre",
            "pronom_type", "pronom_personne", "pronom_nombre", "pronom_genre",
            "participe_type", "participe_temps", "participe_voix",
            "notes", "role_lat",
            "token_n_reord",
            "state",
        ):
            if ga_cols.get(c, False):
                ga_select.append(f"ga.{c} AS ga_{c}")

    gr_select: List[str] = []
    if has_grammatical_reference() and gr_cols.get("phrase_id") and gr_cols.get("token_n_src"):
        for c in (
            "mot", "lemme", "sens", "sens_ref", "categorie", "marker7",
            "cas", "nombre", "genre", "degre",
            "mode", "temps", "voix", "personne", "verbe_nombre",
            "pronom_type", "pronom_personne", "pronom_nombre", "pronom_genre",
            "participe_type", "participe_temps", "participe_voix",
            "notes", "role_lat",
            "token_n_reord",
            "state",
        ):
            if gr_cols.get(c, False):
                gr_select.append(f"gr.{c} AS gr_{c}")

    sql = (
        "SELECT "
        "t.id AS token_id, "
        "t.token_n_src AS token_n_src, "
        "t.token_n_reord AS token_n_reord, "
        "t.mot AS tok_mot, "
        "t.marker7 AS tok_marker7"
        + (", " + ", ".join(ga_select) if ga_select else "")
        + (", " + ", ".join(gr_select) if gr_select else "")
        + " FROM tokens t "
    )

    params: List[Any] = []
    if ga_select:
        sql += (
            " LEFT JOIN grammatical_analysis ga "
            "ON ga.user_id=? AND ga.phrase_id=t.phrase_id AND ga.token_n_src=t.token_n_src "
        )
        params.append(int(user_id))
    if gr_select:
        sql += (
            " LEFT JOIN grammatical_reference gr "
            "ON gr.phrase_id=t.phrase_id AND gr.token_n_src=t.token_n_src "
        )

    # ✅ affichage = ordre source (lecture)
    sql += " WHERE t.phrase_id=? ORDER BY t.token_n_src ASC"
    params.append(int(phrase_id))

    rows = fetch_all(sql, tuple(params))
    tokens = [ns(r) for r in rows] if rows else []

    return {
        "phrase": phrase,
        "tokens": tokens,
        "active_user_id": int(user_id),
        "prev_phrase_id": prev_phrase_id,
        "next_phrase_id": next_phrase_id,
    }


# ------------------------------------------------------------
# Routes
# ------------------------------------------------------------
@bp_study.get("/v2/study/<int:phrase_id>")
def v2_study(phrase_id: int):
    uid = int(current_user_id())
    ctx = load_context_for_phrase(uid, int(phrase_id))
    return render_template("v2/study.html", **ctx)


@bp_study.post("/v2/study/<int:phrase_id>/fill_tokens")
def v2_fill_tokens(phrase_id: int):
    uid = int(current_user_id())
    ensure_ga_for_phrase(uid, int(phrase_id))
    flash("Tokens initialisés (grammatical_analysis) pour cet utilisateur.", "ok")
    return redirect(url_for("bp_study.v2_study", phrase_id=int(phrase_id)))


@bp_study.post("/v2/study/<int:phrase_id>/token/<int:token_id>/save")
def v2_save_token(phrase_id: int, token_id: int):
    uid = int(current_user_id())

    # assure GA
    ensure_ga_for_phrase(uid, int(phrase_id))

    # retrouve token_n_src depuis tokens
    trow = fetch_one(
        "SELECT token_n_src FROM tokens WHERE id=? AND phrase_id=?",
        (int(token_id), int(phrase_id)),
    )
    if not trow:
        abort(404, "Token introuvable")
    token_n_src = int(trow["token_n_src"])

    # champs postés
    allowed = [
        "categorie", "lemme", "sens",
        "cas", "nombre", "genre", "degre",
        "mode", "temps", "voix", "personne", "verbe_nombre",
        "marker7",
    ]

    updates: List[str] = []
    vals: List[Any] = []

    for k in allowed:
        if k in request.form:
            updates.append(f"{k}=?")
            vals.append(request.form.get(k) or "")

    if not updates:
        flash("Rien à sauver.", "info")
        return redirect(url_for("bp_study.v2_study", phrase_id=int(phrase_id)))

    vals.extend([int(uid), int(phrase_id), int(token_n_src)])
    sql = f"""
    UPDATE grammatical_analysis
    SET {", ".join(updates)}, updated_at=datetime('now')
    WHERE user_id=? AND phrase_id=? AND token_n_src=?
    """
    execute(sql, tuple(vals))

    # ✅ PROGRESSION / CONTINUITÉ : user_phrase_progress (UPSERT) à chaque "Sauver"
    try:
        touch_progress_on_save(user_id=int(uid), phrase_id=int(phrase_id))
    except Exception:
        pass

    # ✅ STOCKAGE CARTE (silencieux, ne casse jamais l'étude)
    # On stocke uniquement si les tables cards existent déjà.
    try:
        if cards_tables_ready():
            ga = fetch_one(
                """
                SELECT categorie, lemme, sens
                FROM grammatical_analysis
                WHERE user_id=? AND phrase_id=? AND token_n_src=?
                """,
                (int(uid), int(phrase_id), int(token_n_src)),
            )

            if ga:
                # refs (optionnelles) : si GR existe, on peut exiger égalité lemme/sens
                ref_lemma = ""
                ref_sens = ""
                if has_grammatical_reference():
                    gr = fetch_one(
                        """
                        SELECT lemme, sens
                        FROM grammatical_reference
                        WHERE phrase_id=? AND token_n_src=?
                        """,
                        (int(phrase_id), int(token_n_src)),
                    )
                    if gr:
                        ref_lemma = (gr["lemme"] or "").strip()
                        ref_sens = (gr["sens"] or "").strip()

                maybe_store_lexeme_card_for_token(
                    user_id=int(uid),
                    phrase_id=int(phrase_id),
                    token_n_src=int(token_n_src),
                    categorie=(ga["categorie"] or "").strip(),
                    lemma=(ga["lemme"] or "").strip(),
                    sens=(ga["sens"] or "").strip(),
                    ref_lemma=ref_lemma,
                    ref_sens=ref_sens,
                )
    except Exception:
        # totalement silencieux
        pass

    flash("Sauvé.", "ok")
    return redirect(url_for("bp_study.v2_study", phrase_id=int(phrase_id)))


@bp_study.post("/v2/study/<int:phrase_id>/reset_work")
def v2_reset_work(phrase_id: int):
    uid = int(current_user_id())

    execute(
        "DELETE FROM grammatical_analysis WHERE user_id=? AND phrase_id=?",
        (int(uid), int(phrase_id)),
    )
    ensure_ga_for_phrase(uid, int(phrase_id))

    # ✅ Reset continuité : supprime la ligne de progression (sinon reprise mensongère)
    try:
        execute(
            "DELETE FROM user_phrase_progress WHERE user_id=? AND phrase_id=?",
            (int(uid), int(phrase_id)),
        )
    except Exception:
        pass

    flash("Travail réinitialisé (GA) pour cette phrase.", "ok")
    return redirect(url_for("bp_study.v2_study", phrase_id=int(phrase_id)))
