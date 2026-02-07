# FICHIER : user_routes.py
# EMPLACEMENT : /Users/mat/Desktop/latin_site_v2/scripts/web/routes/user_routes.py

from __future__ import annotations

from typing import Any, Dict, List, Optional
from types import SimpleNamespace

from flask import Blueprint, render_template, url_for, request

from scripts.web.db import fetch_one, fetch_all
from scripts.web.auth import current_user_id, DEFAULT_USER_SLUG

bp_user = Blueprint("bp_user", __name__)


# ============================================================
# Helpers
# ============================================================
def ns(row: Any):
    if row is None:
        return None
    try:
        return SimpleNamespace(**dict(row))
    except Exception:
        return SimpleNamespace(**{str(i): v for i, v in enumerate(row)})


def _safe_excerpt(s: str, n: int = 92) -> str:
    s = (s or "").strip().replace("\n", " ")
    if len(s) <= n:
        return s
    return s[: n - 1].rstrip() + "…"


def _resolve_uid() -> int:
    try:
        uid = int(current_user_id() or 0)
    except Exception:
        uid = 0

    if uid > 0:
        return uid

    # fallback : DEFAULT_USER_SLUG
    try:
        row = fetch_one("SELECT id FROM users WHERE slug=? LIMIT 1", (DEFAULT_USER_SLUG,))
        if row and row["id"]:
            return int(row["id"])
    except Exception:
        pass

    return 0


def compute_due_count(uid: int) -> int:
    r = fetch_one(
        """
        SELECT COUNT(*) AS n
        FROM user_cards
        WHERE user_id=?
          AND next_due_at <= datetime('now')
          AND state != 'suspended'
        """,
        (int(uid),),
    )
    return int((r["n"] if r else 0) or 0)


# ============================================================
# User Home loaders
# ============================================================
def load_resume(uid: int) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "resume_phrase_id": None,
        "resume_phrase_n": None,
        "resume_excerpt": None,
        "resume_where": None,
        "resume_axis_text": None,
        "resume_debug_uid": int(uid),
    }

    if not uid or int(uid) <= 0:
        return out

    upp = fetch_one(
        """
        SELECT phrase_id, status, score, updated_at
        FROM user_phrase_progress
        WHERE user_id=?
        ORDER BY updated_at DESC
        LIMIT 1
        """,
        (int(uid),),
    )
    if not upp:
        return out

    phrase_id = int(upp["phrase_id"])
    out["resume_phrase_id"] = phrase_id

    phr = fetch_one("SELECT id, n, content FROM phrases WHERE id=?", (int(phrase_id),))
    if phr:
        out["resume_phrase_n"] = int(phr["n"])
        out["resume_excerpt"] = _safe_excerpt(phr["content"] or "")

    where_row = fetch_one(
        """
        SELECT
          a.name  AS author_name,
          w.title AS work_title,
          p.title AS part_title,
          g.title AS paragraph_title
        FROM phrases ph
        JOIN paragraphs g ON g.id = ph.paragraph_id
        JOIN parts      p ON p.id = g.part_id
        JOIN works      w ON w.id = p.work_id
        JOIN authors    a ON a.id = w.author_id
        WHERE ph.id = ?
        """,
        (int(phrase_id),),
    )
    if where_row:
        bits = [
            (where_row["author_name"] or "").strip(),
            (where_row["work_title"] or "").strip(),
            (where_row["part_title"] or "").strip(),
            (where_row["paragraph_title"] or "").strip(),
        ]
        out["resume_where"] = " • ".join([b for b in bits if b])

    # axe faible (optionnel, léger)
    try:
        tot = fetch_one("SELECT COUNT(*) AS n FROM tokens WHERE phrase_id=?", (int(phrase_id),))
        total = int((tot["n"] if tot else 0) or 0)
        if total > 0:
            cat = fetch_one(
                """
                SELECT COUNT(*) AS n
                FROM grammatical_analysis
                WHERE user_id=? AND phrase_id=?
                  AND categorie IS NOT NULL AND categorie != '' AND categorie != 'inconnu'
                """,
                (int(uid), int(phrase_id)),
            )
            sens = fetch_one(
                """
                SELECT COUNT(*) AS n
                FROM grammatical_analysis
                WHERE user_id=? AND phrase_id=?
                  AND sens IS NOT NULL AND sens != '' AND sens != 'inconnu'
                """,
                (int(uid), int(phrase_id)),
            )
            fn = fetch_one(
                """
                SELECT COUNT(*) AS n
                FROM grammatical_analysis
                WHERE user_id=? AND phrase_id=?
                  AND role_lat IS NOT NULL AND role_lat != ''
                """,
                (int(uid), int(phrase_id)),
            )

            p_cat = 100.0 * float(int((cat["n"] if cat else 0) or 0)) / float(total)
            p_sens = 100.0 * float(int((sens["n"] if sens else 0) or 0)) / float(total)
            p_fn = 100.0 * float(int((fn["n"] if fn else 0) or 0)) / float(total)

            if max(p_cat, p_sens, p_fn) > 0.0:
                axis = min(
                    [("Catégories", p_cat), ("Sens", p_sens), ("Fonctions", p_fn)],
                    key=lambda x: x[1],
                )[0]
                out["resume_axis_text"] = axis
    except Exception:
        pass

    return out


def load_recent_cards(uid: int, limit: int = 5) -> List[SimpleNamespace]:
    rows = fetch_all(
        """
        SELECT c.type, c.title, c.slug
        FROM user_cards uc
        JOIN cards c ON c.id = uc.card_id
        WHERE uc.user_id=?
        ORDER BY uc.updated_at DESC
        LIMIT ?
        """,
        (int(uid), int(limit)),
    )
    out: List[SimpleNamespace] = []
    for r in rows or []:
        title = (r["title"] or "").strip()
        slug = (r["slug"] or "").strip()
        out.append(
            SimpleNamespace(
                label=title if title else (slug if slug else "Carte"),
                kind=(r["type"] or "").strip(),
            )
        )
    return out


def load_library_items(uid: int) -> List[SimpleNamespace]:
    """
    User home : auteurs sélectionnés (ULA).
    """
    rows = fetch_all(
        """
        SELECT a.id AS author_id, a.name AS author_name
        FROM user_library_authors ula
        JOIN authors a ON a.id = ula.author_id
        WHERE ula.user_id=?
        ORDER BY a.name COLLATE NOCASE
        """,
        (int(uid),),
    )
    items: List[SimpleNamespace] = []
    for r in rows or []:
        author_id = int(r["author_id"])
        items.append(
            SimpleNamespace(
                title=(r["author_name"] or "").strip(),
                meta="Auteur sélectionné",
                href=url_for("v2_works", author_id=author_id),
            )
        )
    return items


# ============================================================
# Bibliothèque loaders
# ============================================================
def load_last_resume_block(uid: int) -> Optional[SimpleNamespace]:
    r = fetch_one(
        """
        SELECT
          upp.phrase_id,
          ph.n AS phrase_n,
          ph.content AS phrase_content,
          a.name AS author_name,
          w.title AS work_title,
          prt.title AS part_title,
          g.title AS paragraph_title
        FROM user_phrase_progress upp
        JOIN phrases ph        ON ph.id = upp.phrase_id
        JOIN paragraphs g      ON g.id = ph.paragraph_id
        JOIN parts prt         ON prt.id = g.part_id
        JOIN works w           ON w.id = prt.work_id
        JOIN authors a         ON a.id = w.author_id
        WHERE upp.user_id=?
        ORDER BY upp.updated_at DESC
        LIMIT 1
        """,
        (int(uid),),
    )
    if not r:
        return None

    phrase_id = int(r["phrase_id"])
    return SimpleNamespace(
        phrase_id=phrase_id,
        phrase_n=int(r["phrase_n"] or 0),
        phrase_excerpt=_safe_excerpt(r["phrase_content"] or "", n=140),
        author_name=(r["author_name"] or "").strip(),
        work_title=(r["work_title"] or "").strip(),
        part_title=(r["part_title"] or "").strip(),
        paragraph_title=(r["paragraph_title"] or "").strip(),
        href_resume=url_for("v2_study", phrase_id=phrase_id),
    )


def load_accessible_texts_alpha(uid: int, q: str = "") -> List[SimpleNamespace]:
    """
    Bibliothèque “intelligente” V1 :
    - Accès aux textes = TOUJOURS paragraphs
    - Progression (seen/last) = optionnelle (LEFT JOIN UPP)
    - Recherche = meta (auteur/œuvre/partie/titre)
    - Tri = ALPHA STRICT : ORDER BY a.name, w.title, g.n
    """

    q = (q or "").strip()
    q_like = f"%{q.replace('%','').replace('_','').strip()}%" if q else ""

    # Filtre auteurs choisis (ULA) si existe
    has_ula = fetch_one(
        "SELECT 1 AS ok FROM user_library_authors WHERE user_id=? LIMIT 1",
        (int(uid),),
    )
    ula_filter = (
        "AND a.id IN (SELECT author_id FROM user_library_authors WHERE user_id = ?)"
        if has_ula
        else ""
    )

    meta_filter = ""
    params: List[Any] = [int(uid), int(uid), int(uid)]  # prog CTE = 3 placeholders
    if has_ula:
        params.append(int(uid))

    if q_like:
        meta_filter = """
          AND (
            a.name  LIKE ? COLLATE NOCASE
            OR w.title LIKE ? COLLATE NOCASE
            OR prt.title LIKE ? COLLATE NOCASE
            OR g.title LIKE ? COLLATE NOCASE
          )
        """
        params.extend([q_like, q_like, q_like, q_like])

    rows = fetch_all(
        f"""
        WITH totals AS (
          SELECT g.id AS paragraph_id, COUNT(ph.id) AS total_phrases
          FROM paragraphs g
          JOIN phrases ph ON ph.paragraph_id = g.id
          GROUP BY g.id
        ),
        prog AS (
          SELECT
            ph.paragraph_id AS paragraph_id,
            COUNT(*) AS seen_phrases,
            MAX(upp.updated_at) AS last_updated_at,
            (
              SELECT upp2.phrase_id
              FROM user_phrase_progress upp2
              JOIN phrases ph2 ON ph2.id = upp2.phrase_id
              WHERE upp2.user_id = ?
                AND ph2.paragraph_id = ph.paragraph_id
              ORDER BY upp2.updated_at DESC
              LIMIT 1
            ) AS last_phrase_id,
            (
              SELECT ph3.n
              FROM user_phrase_progress upp3
              JOIN phrases ph3 ON ph3.id = upp3.phrase_id
              WHERE upp3.user_id = ?
                AND ph3.paragraph_id = ph.paragraph_id
              ORDER BY upp3.updated_at DESC
              LIMIT 1
            ) AS last_phrase_n
          FROM user_phrase_progress upp
          JOIN phrases ph ON ph.id = upp.phrase_id
          WHERE upp.user_id = ?
          GROUP BY ph.paragraph_id
        ),
        first_phrase AS (
          SELECT paragraph_id, MIN(id) AS first_phrase_id
          FROM phrases
          GROUP BY paragraph_id
        )
        SELECT
          g.id AS paragraph_id,
          g.slug AS paragraph_slug,
          g.title AS paragraph_title,
          g.n AS paragraph_n,

          prt.title AS part_title,
          w.title   AS work_title,
          a.name    AS author_name,

          t.total_phrases AS total_phrases,

          COALESCE(pg.seen_phrases, 0) AS seen_phrases,
          pg.last_phrase_id AS last_phrase_id,
          pg.last_phrase_n  AS last_phrase_n,

          fp.first_phrase_id AS first_phrase_id

        FROM paragraphs g
        JOIN parts prt  ON prt.id = g.part_id
        JOIN works w    ON w.id = prt.work_id
        JOIN authors a  ON a.id = w.author_id
        JOIN totals t   ON t.paragraph_id = g.id
        LEFT JOIN prog pg ON pg.paragraph_id = g.id
        LEFT JOIN first_phrase fp ON fp.paragraph_id = g.id
        WHERE 1=1
          {ula_filter}
          {meta_filter}
        ORDER BY
          a.name COLLATE NOCASE,
          w.title COLLATE NOCASE,
          g.n ASC
        """,
        tuple(params),
    ) or []

    out: List[SimpleNamespace] = []
    for r in rows:
        seen = int(r["seen_phrases"] or 0)
        total = int(r["total_phrases"] or 0)
        pct = int((100 * seen) // (total if total > 0 else 1))

        last_phrase_id = int(r["last_phrase_id"] or 0) if r["last_phrase_id"] is not None else 0
        first_phrase_id = int(r["first_phrase_id"] or 0) if r["first_phrase_id"] is not None else 0

        href_read = url_for("v2_bibliotheque") + f"?paragraph_id={int(r['paragraph_id'])}"
        href_open = (
            url_for("v2_study", phrase_id=last_phrase_id)
            if last_phrase_id > 0
            else (url_for("v2_study", phrase_id=first_phrase_id) if first_phrase_id > 0 else href_read)
        )

        out.append(
            SimpleNamespace(
                paragraph_id=int(r["paragraph_id"]),
                paragraph_slug=(r["paragraph_slug"] or "").strip(),
                paragraph_title=(r["paragraph_title"] or "").strip(),
                paragraph_n=int(r["paragraph_n"] or 0),

                author_name=(r["author_name"] or "").strip(),
                work_title=(r["work_title"] or "").strip(),
                part_title=(r["part_title"] or "").strip(),

                total_phrases=total,
                seen_phrases=seen,
                pct=pct,

                last_phrase_n=(int(r["last_phrase_n"] or 0) if r["last_phrase_n"] is not None else None),

                href_open=href_open,
                href_read=href_read,
            )
        )
    return out


def load_paragraph_reading_block(paragraph_id: int) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "selected_text": None,
        "selected_text_phrases": [],
        "selected_text_text": "",
    }
    if not paragraph_id or int(paragraph_id) <= 0:
        return out

    info = fetch_one(
        """
        SELECT
          g.id    AS paragraph_id,
          g.title AS paragraph_title,
          p.title AS part_title,
          w.title AS work_title,
          a.name  AS author_name
        FROM paragraphs g
        JOIN parts   p ON p.id = g.part_id
        JOIN works   w ON w.id = p.work_id
        JOIN authors a ON a.id = w.author_id
        WHERE g.id = ?
        """,
        (int(paragraph_id),),
    )
    if not info:
        return out

    rows = fetch_all(
        """
        SELECT id, n, content
        FROM phrases
        WHERE paragraph_id = ?
        ORDER BY n ASC
        """,
        (int(paragraph_id),),
    ) or []

    text = " ".join([(r["content"] or "").strip() for r in rows]).strip()

    out["selected_text"] = ns(info)
    out["selected_text_phrases"] = [ns(r) for r in rows]
    out["selected_text_text"] = text
    return out


# ============================================================
# Routes
# ============================================================
@bp_user.get("/v2/user")
def v2_user_home():
    uid = _resolve_uid()
    print("[v2_user_home] uid =", uid)

    user = fetch_one("SELECT slug, display_name, email FROM users WHERE id=?", (int(uid),))
    active_user_slug = ""
    if user:
        active_user_slug = (
            (user["slug"] or "").strip()
            or (user["display_name"] or "").strip()
            or (user["email"] or "").strip()
        )

    due_count = compute_due_count(uid) if uid else 0
    resume = load_resume(uid) if uid else {
        "resume_phrase_id": None,
        "resume_phrase_n": None,
        "resume_excerpt": None,
        "resume_where": None,
        "resume_axis_text": None,
        "resume_debug_uid": 0,
    }

    recent_cards = load_recent_cards(uid, limit=5) if uid else []
    library_items = load_library_items(uid) if uid else []

    return render_template(
        "v2/user_home.html",
        active_user_slug=active_user_slug,
        due_count=due_count,
        streak_days=None,
        recent_cards=recent_cards,
        library_items=library_items,
        **resume,
    )


@bp_user.get("/v2/bibliotheque")
def v2_bibliotheque():
    uid = _resolve_uid()
    print("[v2_bibliotheque] uid =", uid)

    due_count = compute_due_count(uid) if uid else 0
    resume_block = load_last_resume_block(uid) if uid else None

    q = (request.args.get("q", "") or "").strip()

    try:
        selected_paragraph_id = int(request.args.get("paragraph_id", "0") or 0)
    except Exception:
        selected_paragraph_id = 0

    accessible_texts = load_accessible_texts_alpha(uid, q=q) if uid else []

    reading = load_paragraph_reading_block(selected_paragraph_id) if selected_paragraph_id > 0 else {
        "selected_text": None,
        "selected_text_phrases": [],
        "selected_text_text": "",
    }

    return render_template(
        "v2/bibliotheque.html",
        due_count=due_count,
        resume=resume_block,

        q=q,
        accessible_texts=accessible_texts,

        selected_paragraph_id=int(selected_paragraph_id),
        selected_text=reading["selected_text"],
        selected_text_phrases=reading["selected_text_phrases"],
        selected_text_text=reading["selected_text_text"],
    )
