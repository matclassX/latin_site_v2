# latin_site_v2/scripts/web/services/library_service.py
from __future__ import annotations

from typing import List, Optional, Tuple

from ..db import fetch_all, fetch_one, execute, table_exists


def library_author_ids_for_user(user_id: int) -> List[int]:
    if not table_exists("user_library_authors"):
        return []
    rows = fetch_all(
        "SELECT author_id FROM user_library_authors WHERE user_id=? ORDER BY added_at ASC",
        (user_id,),
    )
    return [int(r["author_id"]) for r in rows]


def user_has_author(user_id: int, author_id: int) -> bool:
    if not table_exists("user_library_authors"):
        return False
    r = fetch_one("SELECT 1 FROM user_library_authors WHERE user_id=? AND author_id=?", (user_id, author_id))
    return r is not None


def toggle_author(user_id: int, author_id: int) -> bool:
    """Retourne True si ajouté, False si retiré."""
    if user_has_author(user_id, author_id):
        execute("DELETE FROM user_library_authors WHERE user_id=? AND author_id=?", (user_id, author_id))
        return False
    execute("INSERT OR IGNORE INTO user_library_authors(user_id, author_id) VALUES(?, ?)", (user_id, author_id))
    return True


def author_id_for_work(work_id: int) -> Optional[int]:
    r = fetch_one("SELECT author_id FROM works WHERE id=?", (work_id,))
    return int(r["author_id"]) if r else None


def author_id_for_part(part_id: int) -> Optional[int]:
    r = fetch_one(
        """
        SELECT w.author_id
        FROM parts p JOIN works w ON w.id=p.work_id
        WHERE p.id=?
        """,
        (part_id,),
    )
    return int(r["author_id"]) if r else None


def author_id_for_paragraph(paragraph_id: int) -> Optional[int]:
    r = fetch_one(
        """
        SELECT w.author_id
        FROM paragraphs pg
        JOIN parts p ON p.id=pg.part_id
        JOIN works w ON w.id=p.work_id
        WHERE pg.id=?
        """,
        (paragraph_id,),
    )
    return int(r["author_id"]) if r else None


def author_id_for_phrase(phrase_id: int) -> Optional[int]:
    r = fetch_one(
        """
        SELECT w.author_id
        FROM phrases ph
        JOIN paragraphs pg ON pg.id=ph.paragraph_id
        JOIN parts p ON p.id=pg.part_id
        JOIN works w ON w.id=p.work_id
        WHERE ph.id=?
        """,
        (phrase_id,),
    )
    return int(r["author_id"]) if r else None


def guard_author_in_library(user_id: int, author_id: Optional[int]) -> Tuple[bool, str]:
    if author_id is None:
        return False, "Contenu introuvable"
    if not user_has_author(user_id, author_id):
        return False, "Auteur non sélectionné. Ajoute-le d’abord à ta bibliothèque."
    return True, ""
