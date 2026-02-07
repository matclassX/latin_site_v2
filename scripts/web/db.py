# /Users/mat/Desktop/latin_site_v2/scripts/web/db.py
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any, Dict, Iterable, List, Optional, Tuple

from flask import g

# Racine projet = latin_site_v2/
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
os.makedirs(INSTANCE_DIR, exist_ok=True)

DB_FILENAME = os.environ.get("LATIN_DB_FILENAME", "latin.db")
DB_PATH = os.path.join(INSTANCE_DIR, DB_FILENAME)

_TABLE_EXISTS_CACHE: Dict[str, bool] = {}
_COLS_CACHE: Dict[str, set] = {}


def _connect() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON;")
    con.execute("PRAGMA journal_mode = WAL;")
    con.execute("PRAGMA synchronous = NORMAL;")
    con.execute("PRAGMA busy_timeout = 4000;")
    return con


def get_db() -> sqlite3.Connection:
    con = getattr(g, "_db", None)
    if con is None:
        con = _connect()
        g._db = con
    return con


def close_db(_exc=None):
    con = getattr(g, "_db", None)
    if con is not None:
        try:
            con.close()
        except Exception:
            pass


def init_db_app(app) -> None:
    app.teardown_appcontext(close_db)


# ============================================================
# Row helpers
# ============================================================

def ns(row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
    """
    Conserve la sémantique *actuelle* du projet: ns(row) -> dict.
    (Ton fichier définissait ns() deux fois, la dernière gagnait => dict.)
    """
    if row is None:
        return None
    return dict(row)


def ns_all(rows: List[sqlite3.Row]) -> List[Dict[str, Any]]:
    return [dict(r) for r in rows]


def ns_obj(row: sqlite3.Row | dict | None) -> Optional[SimpleNamespace]:
    """
    Variante utile si tu veux un accès par points (row.foo).
    Ne pas confondre avec ns() (dict).
    """
    if not row:
        return None
    d = dict(row) if isinstance(row, sqlite3.Row) else dict(row)
    return SimpleNamespace(**d)


def clear_schema_caches() -> None:
    """
    Utile après reset/seed/schema changes pendant un run : vide les caches.
    """
    _TABLE_EXISTS_CACHE.clear()
    _COLS_CACHE.clear()


# ============================================================
# SQL helpers (low-level)
# ============================================================

def fetch_one(sql: str, params: Tuple[Any, ...] = ()) -> Optional[sqlite3.Row]:
    return get_db().execute(sql, params).fetchone()


def fetch_all(sql: str, params: Tuple[Any, ...] = ()) -> List[sqlite3.Row]:
    return get_db().execute(sql, params).fetchall()


def execute(sql: str, params: Tuple[Any, ...] = ()) -> None:
    con = get_db()
    con.execute(sql, params)
    con.commit()


def execute_many(sql: str, rows: List[Tuple[Any, ...]]) -> None:
    if not rows:
        return
    con = get_db()
    con.executemany(sql, rows)
    con.commit()


def execute_returning_id(sql: str, params: Tuple[Any, ...] = ()) -> int:
    """
    Exécute puis renvoie lastrowid. Commit immédiat.
    Pour des opérations multi-étapes, préfère tx().
    """
    con = get_db()
    cur = con.execute(sql, params)
    con.commit()
    return int(cur.lastrowid)


@contextmanager
def tx():
    """
    Transaction explicite: regroupe plusieurs opérations et COMMIT/ROLLBACK propre.
    Usage:
      with tx():
        ...
    """
    con = get_db()
    try:
        con.execute("BEGIN;")
        yield con
        con.execute("COMMIT;")
    except Exception:
        try:
            con.execute("ROLLBACK;")
        except Exception:
            pass
        raise


# ============================================================
# Schema inspection (cached)
# ============================================================

def table_exists(table: str) -> bool:
    if table in _TABLE_EXISTS_CACHE:
        return _TABLE_EXISTS_CACHE[table]
    r = fetch_one("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,))
    ok = r is not None
    _TABLE_EXISTS_CACHE[table] = ok
    return ok


def table_cols(table: str) -> set:
    if table in _COLS_CACHE:
        return _COLS_CACHE[table]
    try:
        rows = get_db().execute(f"PRAGMA table_info({table})").fetchall()
        cols = {r["name"] for r in rows}
    except Exception:
        cols = set()
    _COLS_CACHE[table] = cols
    return cols


def table_has_column(table: str, col: str) -> bool:
    return col in table_cols(table)


def has_grammatical_reference() -> bool:
    return table_exists("grammatical_reference")


# ============================================================
# Lexemes helpers (V4.1.2)
# ============================================================

def normalize_lemme(s: str) -> str:
    """
    Normalisation minimale: lower + trim + espaces.
    (Tu pourras raffiner ensuite : u/v, i/j, diacritiques, etc.)
    """
    s = (s or "").strip().lower()
    s = " ".join(s.split())
    return s


def upsert_lexeme(
    *,
    lang: str = "la",
    lemme: str,
    categorie: str = "",
    sens_ref: str = "",
    gloss: str = "",
) -> int:
    """
    Crée/MAJ un lexème et renvoie lexeme_id.
    Identité: UNIQUE(lang, lemme_norm, categorie).
    """
    if not table_exists("lexemes"):
        raise RuntimeError("Table 'lexemes' manquante (schema.sql V4.1.2).")

    lemme = (lemme or "").strip()
    categorie = (categorie or "").strip()
    if not lemme:
        raise ValueError("upsert_lexeme: lemme vide")

    lemme_norm = normalize_lemme(lemme)
    con = get_db()
    con.execute(
        """
        INSERT INTO lexemes(lang, lemme, lemme_norm, categorie, sens_ref, gloss, tags_json, meta_json, updated_at)
        VALUES(?, ?, ?, ?, ?, ?, '', '', datetime('now'))
        ON CONFLICT(lang, lemme_norm, categorie) DO UPDATE SET
          lemme=excluded.lemme,
          sens_ref=CASE WHEN excluded.sens_ref<>'' THEN excluded.sens_ref ELSE lexemes.sens_ref END,
          gloss=CASE WHEN excluded.gloss<>'' THEN excluded.gloss ELSE lexemes.gloss END,
          updated_at=datetime('now')
        """,
        (lang, lemme, lemme_norm, categorie, sens_ref or "", gloss or ""),
    )
    # pas de commit ici: l'appelant choisit (souvent via tx())
    row = con.execute(
        "SELECT id FROM lexemes WHERE lang=? AND lemme_norm=? AND categorie=?",
        (lang, lemme_norm, categorie),
    ).fetchone()
    if not row:
        raise RuntimeError("upsert_lexeme: impossible de récupérer lexeme_id")
    return int(row["id"])


def touch_user_lexeme_state(user_id: int, lexeme_id: int, inc: int = 1) -> None:
    """
    Incrémente seen_count + timestamps, ou insère si absent.
    """
    if not table_exists("user_lexeme_state"):
        raise RuntimeError("Table 'user_lexeme_state' manquante (schema.sql V4.1.2).")
    con = get_db()
    con.execute(
        """
        INSERT INTO user_lexeme_state(user_id, lexeme_id, seen_count, first_seen_at, last_seen_at, updated_at)
        VALUES(?, ?, ?, datetime('now'), datetime('now'), datetime('now'))
        ON CONFLICT(user_id, lexeme_id) DO UPDATE SET
          seen_count = user_lexeme_state.seen_count + ?,
          last_seen_at = datetime('now'),
          updated_at = datetime('now')
        """,
        (user_id, lexeme_id, int(inc), int(inc)),
    )


def get_lexeme_by_id(lexeme_id: int) -> Optional[Dict[str, Any]]:
    row = fetch_one("SELECT * FROM lexemes WHERE id=?", (lexeme_id,))
    return ns(row)


# ============================================================
# Token / GR helpers (for memory capture)
# ============================================================

def make_token_key(phrase_id: int, token_n_src: int) -> str:
    return f"phrase:{phrase_id}:src:{token_n_src}"


def get_token_by_id(token_id: int) -> Optional[Dict[str, Any]]:
    row = fetch_one("SELECT * FROM tokens WHERE id=?", (token_id,))
    return ns(row)


def get_gr_for_phrase_src(phrase_id: int, token_n_src: int) -> Optional[Dict[str, Any]]:
    if not table_exists("grammatical_reference"):
        return None
    row = fetch_one(
        """
        SELECT *
        FROM grammatical_reference
        WHERE phrase_id=? AND token_n_src=?
        """,
        (phrase_id, token_n_src),
    )
    return ns(row)


# ============================================================
# SRS / Cards helpers (V4.1.2)
# ============================================================

def upsert_card(
    *,
    slug: str,
    type: str = "lexeme",
    key: str = "",
    title: str = "",
    front_asset: str = "",
    back_asset: str = "",
    front_text: str = "",
    back_text: str = "",
    tags_json: str = "",
    meta_json: str = "",
    source_kind: str = "",
    source_id: Optional[int] = None,
) -> int:
    """
    Crée/MAJ une card et renvoie card_id.
    Repose sur:
      - cards.slug UNIQUE
      - ux_cards_type_key UNIQUE(type,key) (donc key doit être stable)
    """
    if not table_exists("cards"):
        raise RuntimeError("Table 'cards' manquante (schema.sql V4.1.2).")

    con = get_db()
    con.execute(
        """
        INSERT INTO cards(slug, type, key, title, front_asset, back_asset, front_text, back_text,
                          tags_json, meta_json, source_kind, source_id, is_active, created_at, updated_at)
        VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, datetime('now'), datetime('now'))
        ON CONFLICT(slug) DO UPDATE SET
          type=excluded.type,
          key=excluded.key,
          title=excluded.title,
          front_asset=excluded.front_asset,
          back_asset=excluded.back_asset,
          front_text=excluded.front_text,
          back_text=excluded.back_text,
          tags_json=excluded.tags_json,
          meta_json=excluded.meta_json,
          source_kind=excluded.source_kind,
          source_id=excluded.source_id,
          is_active=1,
          updated_at=datetime('now')
        """,
        (
            slug,
            type,
            key,
            title,
            front_asset,
            back_asset,
            front_text,
            back_text,
            tags_json,
            meta_json,
            source_kind,
            source_id,
        ),
    )
    row = con.execute("SELECT id FROM cards WHERE slug=?", (slug,)).fetchone()
    if not row:
        raise RuntimeError("upsert_card: impossible de récupérer card_id")
    return int(row["id"])


def link_card_entity(
    *,
    card_id: int,
    entity_type: str,
    entity_id: Optional[int] = None,
    entity_key: str = "",
) -> None:
    """
    Lie une card à une entité.
    - entity_id pour entités avec ID numérique (lexeme, phrase, author, etc.)
    - entity_key pour tokens (clé composite)
    """
    if not table_exists("card_links"):
        raise RuntimeError("Table 'card_links' manquante (schema.sql V4.1.2).")
    con = get_db()
    con.execute(
        """
        INSERT INTO card_links(card_id, entity_type, entity_id, entity_key)
        VALUES(?, ?, ?, ?)
        ON CONFLICT(card_id, entity_type, entity_id, entity_key) DO NOTHING
        """,
        (card_id, entity_type, entity_id, entity_key or ""),
    )


def ensure_user_card(user_id: int, card_id: int, *, queue: int = 0) -> int:
    """
    Crée user_cards si absent, renvoie user_card_id.
    """
    if not table_exists("user_cards"):
        raise RuntimeError("Table 'user_cards' manquante (schema.sql V4.1.2).")
    con = get_db()
    con.execute(
        """
        INSERT INTO user_cards(user_id, card_id, state, ease, interval_days, reps, lapses, queue,
                               first_seen_at, last_seen_at, next_due_at, updated_at)
        VALUES(?, ?, 'new', 2.5, 0, 0, 0, ?, datetime('now'), NULL, datetime('now'), datetime('now'))
        ON CONFLICT(user_id, card_id) DO UPDATE SET
          queue=CASE WHEN excluded.queue > user_cards.queue THEN excluded.queue ELSE user_cards.queue END,
          updated_at=datetime('now')
        """,
        (user_id, card_id, int(queue)),
    )
    row = con.execute(
        "SELECT id FROM user_cards WHERE user_id=? AND card_id=?",
        (user_id, card_id),
    ).fetchone()
    if not row:
        raise RuntimeError("ensure_user_card: impossible de récupérer user_card_id")
    return int(row["id"])


def get_due_cards(user_id: int, limit: int = 25) -> List[Dict[str, Any]]:
    """
    Renvoie une liste de cartes dues pour l'utilisateur.
    Tri: next_due_at asc, queue desc (prioritaire d'abord).
    """
    if not table_exists("user_cards") or not table_exists("cards"):
        return []

    rows = fetch_all(
        """
        SELECT
          uc.id AS user_card_id,
          uc.user_id,
          uc.card_id,
          uc.state,
          uc.ease,
          uc.interval_days,
          uc.reps,
          uc.lapses,
          uc.queue,
          uc.last_seen_at,
          uc.next_due_at,
          c.slug,
          c.type,
          c.key,
          c.title,
          c.front_asset,
          c.back_asset,
          c.front_text,
          c.back_text,
          c.tags_json,
          c.meta_json,
          c.source_kind,
          c.source_id
        FROM user_cards uc
        JOIN cards c ON c.id = uc.card_id
        WHERE uc.user_id=?
          AND uc.state <> 'suspended'
          AND datetime(uc.next_due_at) <= datetime('now')
          AND c.is_active=1
        ORDER BY datetime(uc.next_due_at) ASC, uc.queue DESC, uc.id ASC
        LIMIT ?
        """,
        (user_id, int(limit)),
    )
    return ns_all(rows)


def insert_user_card_review(
    *,
    user_id: int,
    card_id: int,
    grade: str,
    ease_before: Optional[float] = None,
    ease_after: Optional[float] = None,
    interval_before: Optional[int] = None,
    interval_after: Optional[int] = None,
    meta_json: str = "",
) -> int:
    """
    Insère un log de review (historique). Renvoie review_id.
    """
    if not table_exists("user_card_reviews"):
        raise RuntimeError("Table 'user_card_reviews' manquante (schema.sql V4.1.2).")

    con = get_db()
    cur = con.execute(
        """
        INSERT INTO user_card_reviews(user_id, card_id, reviewed_at, grade,
                                      ease_before, ease_after, interval_before, interval_after,
                                      meta_json)
        VALUES(?, ?, datetime('now'), ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            card_id,
            grade,
            ease_before,
            ease_after,
            interval_before,
            interval_after,
            meta_json or "",
        ),
    )
    return int(cur.lastrowid)


def update_user_card_schedule(
    *,
    user_id: int,
    card_id: int,
    state: str,
    ease: float,
    interval_days: int,
    reps: int,
    lapses: int,
    next_due_at_iso: str,
) -> None:
    """
    Met à jour user_cards après une réponse.
    Le calcul SRS (Anki-like) sera dans cards_service.py.
    """
    con = get_db()
    con.execute(
        """
        UPDATE user_cards
        SET state=?,
            ease=?,
            interval_days=?,
            reps=?,
            lapses=?,
            last_seen_at=datetime('now'),
            next_due_at=?,
            updated_at=datetime('now')
        WHERE user_id=? AND card_id=?
        """,
        (
            state,
            float(ease),
            int(interval_days),
            int(reps),
            int(lapses),
            next_due_at_iso,
            int(user_id),
            int(card_id),
        ),
    )
