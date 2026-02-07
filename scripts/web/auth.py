# /Users/mat/Desktop/latin_site_v2/scripts/web/auth.py
from __future__ import annotations

import time
from typing import Any, Dict, Optional

from flask import session

from scripts.web.db import fetch_one, execute, table_exists, table_has_column


DEFAULT_USER_SLUG = "default"

# Canon
SESSION_USER_ID = "user_id"
SESSION_USER_SLUG = "user_slug"

# Aliases legacy (si ton code a déjà utilisé d'autres clés)
SESSION_USER_ID_ALIASES = ("uid", "active_user_id", "current_user_id")
SESSION_USER_SLUG_ALIASES = ("active_user_slug", "current_user_slug")


# ------------------------------------------------------------
# Session
# ------------------------------------------------------------
def current_user_slug() -> str:
    """
    Lit d'abord la clé canonique, puis des alias éventuels.
    """
    raw = session.get(SESSION_USER_SLUG)
    if not raw:
        for k in SESSION_USER_SLUG_ALIASES:
            raw = session.get(k)
            if raw:
                break
    return (raw or DEFAULT_USER_SLUG).strip() or DEFAULT_USER_SLUG


def current_user_id_from_session() -> Optional[int]:
    """
    Lit d'abord la clé canonique, puis des alias éventuels.
    """
    v = session.get(SESSION_USER_ID)

    if v is None:
        for k in SESSION_USER_ID_ALIASES:
            v = session.get(k)
            if v is not None:
                break

    if v is None:
        return None

    try:
        return int(v)
    except Exception:
        return None


def set_current_user(user_id: int, slug: str) -> None:
    """
    Écrit la clé canonique + écrit aussi des alias (stabilise si du code ailleurs lit/écrit encore 'uid', etc.).
    """
    uid = int(user_id)
    s = (slug or DEFAULT_USER_SLUG).strip() or DEFAULT_USER_SLUG

    session[SESSION_USER_ID] = uid
    session[SESSION_USER_SLUG] = s

    # --- compat: écrit aussi des alias ---
    for k in SESSION_USER_ID_ALIASES:
        session[k] = uid
    for k in SESSION_USER_SLUG_ALIASES:
        session[k] = s


def clear_current_user() -> None:
    session.pop(SESSION_USER_ID, None)
    session.pop(SESSION_USER_SLUG, None)

    # --- compat: purge alias ---
    for k in SESSION_USER_ID_ALIASES:
        session.pop(k, None)
    for k in SESSION_USER_SLUG_ALIASES:
        session.pop(k, None)


def is_admin_session() -> bool:
    # Prototype simple : admin = slug "default"
    return current_user_slug() == DEFAULT_USER_SLUG


# ------------------------------------------------------------
# Users (schéma stable)
# ------------------------------------------------------------
def resolve_user_id_by_slug(slug: str) -> Optional[int]:
    slug = (slug or "").strip()
    if not slug:
        return None
    row = fetch_one("SELECT id FROM users WHERE slug=?", (slug,))
    return int(row["id"]) if row else None


def resolve_user_by_id(user_id: int) -> Optional[Dict[str, Any]]:
    row = fetch_one(
        """
        SELECT id, email, slug, display_name, is_active, created_at, last_login_at
        FROM users
        WHERE id=?
        """,
        (int(user_id),),
    )
    if not row:
        return None
    return dict(row)


def is_user_active(user_id: int) -> bool:
    row = fetch_one("SELECT is_active FROM users WHERE id=?", (int(user_id),))
    return bool(row) and int(row["is_active"]) == 1


def touch_last_login(user_id: int) -> None:
    execute("UPDATE users SET last_login_at=datetime('now') WHERE id=?", (int(user_id),))


def current_user_id() -> int:
    """
    Source de vérité = session.user_id (ou alias).
    Si absent, fallback slug -> resolve id.
    Si même ça n’existe pas, on crée le DEFAULT.
    """
    uid = current_user_id_from_session()
    if uid:
        row = fetch_one("SELECT id, slug FROM users WHERE id=?", (int(uid),))
        if row:
            # recale le slug session si besoin
            set_current_user(int(row["id"]), row["slug"])
            return int(row["id"])
        # user supprimé -> purge
        session.pop(SESSION_USER_ID, None)
        for k in SESSION_USER_ID_ALIASES:
            session.pop(k, None)

    slug = current_user_slug()
    uid2 = resolve_user_id_by_slug(slug)
    if uid2:
        set_current_user(uid2, slug)
        return uid2

    # dernier recours : créer "default"
    execute(
        "INSERT INTO users (email, slug, display_name, is_active, created_at) VALUES (?,?,?,?,datetime('now'))",
        (f"{DEFAULT_USER_SLUG}@local", DEFAULT_USER_SLUG, "User", 1),
    )
    uid3 = resolve_user_id_by_slug(DEFAULT_USER_SLUG) or 1
    set_current_user(uid3, DEFAULT_USER_SLUG)
    return uid3


def get_active_user() -> Dict[str, Any]:
    uid = current_user_id()
    u = resolve_user_by_id(uid)
    if u:
        return u
    return {"id": uid, "slug": current_user_slug()}


# ------------------------------------------------------------
# Due count (SRS)
# ------------------------------------------------------------
def get_due_count(user_id: int) -> int:
    """
    Compte les cartes dues pour l'utilisateur.
    Tolérant : si table/colonne absente, retourne 0.

    Essaie plusieurs tables/colonnes possibles :
    - user_cards(due_at epoch | due_at datetime | next_due_at | due)
    - cards_srs(due_at ...)
    - review_queue(due_at ...)
    """
    user_id = int(user_id)

    candidates = [
        ("user_cards", "user_id", ["due_at", "next_due_at", "due"]),
        ("cards_srs", "user_id", ["due_at", "next_due_at", "due"]),
        ("review_queue", "user_id", ["due_at", "next_due_at", "due"]),
    ]

    for table, col_user, due_cols in candidates:
        if not table_exists(table):
            continue
        if not table_has_column(table, col_user):
            continue

        due_col = None
        for c in due_cols:
            if table_has_column(table, c):
                due_col = c
                break
        if not due_col:
            continue

        # tentative 1: compare epoch/integer (<= now_epoch)
        try:
            now_epoch = int(time.time())
            row = fetch_one(
                f"SELECT COUNT(*) AS n FROM {table} WHERE {col_user}=? AND {due_col} <= ?",
                (user_id, now_epoch),
            )
            if row and row["n"] is not None:
                return int(row["n"])
        except Exception:
            pass

        # tentative 2: compare datetime('now') (ISO text / sqlite datetime)
        try:
            row = fetch_one(
                f"SELECT COUNT(*) AS n FROM {table} WHERE {col_user}=? AND {due_col} <= datetime('now')",
                (user_id,),
            )
            if row and row["n"] is not None:
                return int(row["n"])
        except Exception:
            pass

    return 0


def get_resume_phrase_id(user_id: int) -> Optional[int]:
    """
    Renvoie une phrase à reprendre pour l'utilisateur.
    Compatible avec plusieurs schémas :
    - user_phrase_progress(user_id, phrase_id, updated_at|completed_at|status)
    - progress(user_id, last_phrase_id) ou progress(user_id, phrase_id)
    """
    user_id = int(user_id)

    # 1) Nouveau schéma: user_phrase_progress
    if (
        table_exists("user_phrase_progress")
        and table_has_column("user_phrase_progress", "user_id")
        and table_has_column("user_phrase_progress", "phrase_id")
    ):
        order_col = None
        for c in ("updated_at", "completed_at", "id"):
            if table_has_column("user_phrase_progress", c):
                order_col = c
                break

        if order_col:
            row = fetch_one(
                f"""
                SELECT phrase_id AS pid
                FROM user_phrase_progress
                WHERE user_id=?
                ORDER BY {order_col} DESC
                LIMIT 1
                """,
                (user_id,),
            )
        else:
            row = fetch_one(
                """
                SELECT phrase_id AS pid
                FROM user_phrase_progress
                WHERE user_id=?
                ORDER BY id DESC
                LIMIT 1
                """,
                (user_id,),
            )

        if row and row["pid"]:
            return int(row["pid"])

    # 2) Ancien schéma: progress
    if table_exists("progress"):
        if table_has_column("progress", "user_id") and table_has_column("progress", "last_phrase_id"):
            row = fetch_one(
                "SELECT last_phrase_id AS pid FROM progress WHERE user_id=? ORDER BY id DESC LIMIT 1",
                (user_id,),
            )
            if row and row["pid"]:
                return int(row["pid"])

        if table_has_column("progress", "user_id") and table_has_column("progress", "phrase_id"):
            row = fetch_one(
                "SELECT phrase_id AS pid FROM progress WHERE user_id=? ORDER BY id DESC LIMIT 1",
                (user_id,),
            )
            if row and row["pid"]:
                return int(row["pid"])

    return None
