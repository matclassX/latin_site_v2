# FICHIER : launch_routes.py
# EMPLACEMENT : scripts/web/routes/launch_routes.py

from __future__ import annotations

from flask import Blueprint, abort, redirect, render_template, request, url_for

from scripts.web.auth import current_user_id, current_user_slug
from scripts.web.db import fetch_all, fetch_one, table_exists
from scripts.web.services.cards_service import due_count_for_user

bp_launch = Blueprint("bp_launch", __name__)


# ------------------------------------------------------------
# Helpers
# ------------------------------------------------------------
def _user_library_author_ids(uid: int) -> list[int]:
    if not table_exists("user_library_authors"):
        return []
    rows = fetch_all(
        "SELECT author_id FROM user_library_authors WHERE user_id=? ORDER BY added_at ASC",
        (uid,),
    )
    return [int(r["author_id"]) for r in rows]


def _last_phrase_id(uid: int) -> int | None:
    if not table_exists("grammatical_analysis"):
        return None
    r = fetch_one(
        """
        SELECT phrase_id
        FROM grammatical_analysis
        WHERE user_id=?
        ORDER BY updated_at DESC
        LIMIT 1
        """,
        (uid,),
    )
    return int(r["phrase_id"]) if r else None


def _next_phrase_same_paragraph(phrase_id: int) -> int | None:
    ph = fetch_one("SELECT id, paragraph_id, n FROM phrases WHERE id=?", (phrase_id,))
    if not ph:
        return None
    paragraph_id = int(ph["paragraph_id"])
    n = int(ph["n"])
    pid = int(ph["id"])
    nxt = fetch_one(
        """
        SELECT id FROM phrases
        WHERE paragraph_id=?
          AND (n > ? OR (n = ? AND id > ?))
        ORDER BY n ASC, id ASC
        LIMIT 1
        """,
        (paragraph_id, n, n, pid),
    )
    return int(nxt["id"]) if nxt else None


def _next_phrase_global(phrase_id: int) -> int | None:
    ph = fetch_one("SELECT id, paragraph_id, n FROM phrases WHERE id=?", (phrase_id,))
    if not ph:
        return None
    paragraph_id = int(ph["paragraph_id"])
    n = int(ph["n"])
    pid = int(ph["id"])
    nxt = fetch_one(
        """
        SELECT id FROM phrases
        WHERE (paragraph_id > ?)
           OR (paragraph_id = ? AND (n > ? OR (n = ? AND id > ?)))
        ORDER BY paragraph_id ASC, n ASC, id ASC
        LIMIT 1
        """,
        (paragraph_id, paragraph_id, n, n, pid),
    )
    return int(nxt["id"]) if nxt else None


def _guard_phrase_in_user_library(uid: int, phrase_id: int) -> bool:
    if not table_exists("user_library_authors"):
        return True
    r = fetch_one(
        """
        SELECT w.author_id AS author_id
        FROM phrases ph
        JOIN paragraphs pg ON pg.id = ph.paragraph_id
        JOIN parts p ON p.id = pg.part_id
        JOIN works w ON w.id = p.work_id
        WHERE ph.id=?
        """,
        (phrase_id,),
    )
    if not r:
        return False
    author_id = int(r["author_id"])
    ok = fetch_one(
        "SELECT 1 FROM user_library_authors WHERE user_id=? AND author_id=?",
        (uid, author_id),
    )
    return ok is not None


def _pick_first_author_in_library(lib_author_ids: list[int]) -> int | None:
    """Premier auteur (stable) parmi la bibliothèque de l’utilisateur."""
    if not lib_author_ids:
        return None
    qmarks = ",".join(["?"] * len(lib_author_ids))
    r = fetch_one(
        f"""
        SELECT id
        FROM authors
        WHERE id IN ({qmarks})
        ORDER BY name COLLATE NOCASE ASC, id ASC
        LIMIT 1
        """,
        tuple(lib_author_ids),
    )
    return int(r["id"]) if r else None


def _pick_first_work(author_id: int) -> int | None:
    r = fetch_one(
        "SELECT id FROM works WHERE author_id=? ORDER BY id ASC LIMIT 1",
        (int(author_id),),
    )
    return int(r["id"]) if r else None


def _pick_first_part(work_id: int) -> int | None:
    r = fetch_one(
        "SELECT id FROM parts WHERE work_id=? ORDER BY id ASC LIMIT 1",
        (int(work_id),),
    )
    return int(r["id"]) if r else None


def _pick_first_paragraph(part_id: int) -> int | None:
    r = fetch_one(
        "SELECT id FROM paragraphs WHERE part_id=? ORDER BY id ASC LIMIT 1",
        (int(part_id),),
    )
    return int(r["id"]) if r else None


# ------------------------------------------------------------
# Option B — Resume / Next
# ------------------------------------------------------------
@bp_launch.get("/v2/resume")
def v2_resume():
    uid = current_user_id()
    last_id = _last_phrase_id(uid)
    if last_id and _guard_phrase_in_user_library(uid, last_id):
        return redirect(url_for("bp_study.v2_study", phrase_id=last_id))
    return redirect(url_for("bp_library.v2_library"))


@bp_launch.get("/v2/next/<int:phrase_id>")
def v2_next(phrase_id: int):
    uid = current_user_id()
    if not _guard_phrase_in_user_library(uid, phrase_id):
        return redirect(url_for("bp_library.v2_library"))

    nxt = _next_phrase_same_paragraph(phrase_id)
    if nxt:
        return redirect(url_for("bp_study.v2_study", phrase_id=nxt))

    nxt2 = _next_phrase_global(phrase_id)
    if nxt2:
        return redirect(url_for("bp_study.v2_study", phrase_id=nxt2))

    return redirect(url_for("bp_study.v2_study", phrase_id=phrase_id))


# ------------------------------------------------------------
# Option A — Launcher (with filters) + INIT AUTO
# ------------------------------------------------------------
@bp_launch.get("/v2/launch")
def v2_launch():
    uid = current_user_id()
    due = due_count_for_user(uid) if table_exists("user_cards") else 0
    last_id = _last_phrase_id(uid)

    lib_author_ids = _user_library_author_ids(uid)
    if not lib_author_ids:
        return redirect(url_for("bp_library.v2_library"))

    # Filters (optional): author_id, work_id, part_id, paragraph_id
    author_id = request.args.get("author_id", "").strip()
    work_id = request.args.get("work_id", "").strip()
    part_id = request.args.get("part_id", "").strip()
    paragraph_id = request.args.get("paragraph_id", "").strip()

    f_author = int(author_id) if author_id.isdigit() else None
    f_work = int(work_id) if work_id.isdigit() else None
    f_part = int(part_id) if part_id.isdigit() else None
    f_paragraph = int(paragraph_id) if paragraph_id.isdigit() else None

    # ------------------------------------------------------------
    # ✅ INIT AUTO + REDIRECT CANONIQUE
    # ------------------------------------------------------------
    if not (f_author and f_work and f_part and f_paragraph):
        a0 = f_author or _pick_first_author_in_library(lib_author_ids)
        w0 = f_work or (_pick_first_work(a0) if a0 else None)
        p0 = f_part or (_pick_first_part(w0) if w0 else None)
        pg0 = f_paragraph or (_pick_first_paragraph(p0) if p0 else None)

        if a0 and w0 and p0 and pg0:
            return redirect(
                url_for(
                    "bp_launch.v2_launch",
                    author_id=a0,
                    work_id=w0,
                    part_id=p0,
                    paragraph_id=pg0,
                )
            )

    # Recents
    recents = []
    if table_exists("grammatical_analysis"):
        rows = fetch_all(
            """
            SELECT ga.phrase_id, MAX(ga.updated_at) AS ts
            FROM grammatical_analysis ga
            WHERE ga.user_id=?
            GROUP BY ga.phrase_id
            ORDER BY ts DESC
            LIMIT 12
            """,
            (uid,),
        )
        phrase_ids = [int(r["phrase_id"]) for r in rows if r["phrase_id"]]
        if phrase_ids:
            qmarks = ",".join(["?"] * len(phrase_ids))
            rec = fetch_all(
                f"""
                SELECT
                  ph.id AS phrase_id, ph.n AS phrase_n, ph.content AS phrase_content,
                  pg.id AS paragraph_id, pg.title AS paragraph_title,
                  p.id AS part_id, p.title AS part_title,
                  w.id AS work_id, w.title AS work_title,
                  a.id AS author_id, a.name AS author_name
                FROM phrases ph
                JOIN paragraphs pg ON pg.id=ph.paragraph_id
                JOIN parts p ON p.id=pg.part_id
                JOIN works w ON w.id=p.work_id
                JOIN authors a ON a.id=w.author_id
                WHERE ph.id IN ({qmarks})
                """,
                tuple(phrase_ids),
            )
            by_id = {int(r["phrase_id"]): dict(r) for r in rec}
            for pid in phrase_ids:
                if pid in by_id:
                    recents.append(by_id[pid])

    # Tree query with filters and user library constraint
    where = []
    params = []

    # library constraint
    qmarks = ",".join(["?"] * len(lib_author_ids))
    where.append(f"a.id IN ({qmarks})")
    params.extend(lib_author_ids)

    if f_author:
        where.append("a.id=?")
        params.append(f_author)
    if f_work:
        where.append("w.id=?")
        params.append(f_work)
    if f_part:
        where.append("p.id=?")
        params.append(f_part)
    if f_paragraph:
        where.append("pg.id=?")
        params.append(f_paragraph)

    sql = f"""
    SELECT
      a.id AS author_id, a.name AS author_name,
      w.id AS work_id, w.title AS work_title,
      p.id AS part_id, p.title AS part_title,
      pg.id AS paragraph_id, pg.title AS paragraph_title,
      ph.id AS phrase_id, ph.n AS phrase_n, ph.content AS phrase_content
    FROM authors a
    JOIN works w ON w.author_id = a.id
    JOIN parts p ON p.work_id = w.id
    JOIN paragraphs pg ON pg.part_id = p.id
    JOIN phrases ph ON ph.paragraph_id = pg.id
    WHERE {" AND ".join(where)}
    ORDER BY
      a.name COLLATE NOCASE,
      w.id ASC,
      p.id ASC,
      pg.id ASC,
      ph.n ASC,
      ph.id ASC
    """

    rows = fetch_all(sql, tuple(params))

    tree: list[dict] = []
    a_map: dict[int, dict] = {}
    w_map: dict[int, dict] = {}
    p_map: dict[int, dict] = {}
    pg_map: dict[int, dict] = {}

    for r in rows:
        d = dict(r)
        aid = int(d["author_id"])
        wid = int(d["work_id"])
        pid = int(d["part_id"])
        pgid = int(d["paragraph_id"])
        phid = int(d["phrase_id"])

        if aid not in a_map:
            a_node = {"id": aid, "name": d["author_name"], "works": []}
            a_map[aid] = a_node
            tree.append(a_node)
        else:
            a_node = a_map[aid]

        if wid not in w_map:
            w_node = {"id": wid, "title": d["work_title"], "parts": []}
            w_map[wid] = w_node
            a_node["works"].append(w_node)
        else:
            w_node = w_map[wid]

        if pid not in p_map:
            p_node = {"id": pid, "title": d["part_title"], "paragraphs": []}
            p_map[pid] = p_node
            w_node["parts"].append(p_node)
        else:
            p_node = p_map[pid]

        if pgid not in pg_map:
            pg_node = {"id": pgid, "title": d["paragraph_title"], "phrases": []}
            pg_map[pgid] = pg_node
            p_node["paragraphs"].append(pg_node)
        else:
            pg_node = pg_map[pgid]

        pg_node["phrases"].append(
            {"id": phid, "n": int(d["phrase_n"]), "content": d["phrase_content"] or ""}
        )

    return render_template(
        "v2/launch.html",
        user_slug=current_user_slug(),
        due_count=due,
        last_phrase_id=last_id,
        recents=recents,
        tree=tree,
        # utile côté template pour pré-sélection visuelle (si tu l’exploites)
        f_author=f_author,
        f_work=f_work,
        f_part=f_part,
        f_paragraph=f_paragraph,
    )
