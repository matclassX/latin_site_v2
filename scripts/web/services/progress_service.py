# /Users/mat/Desktop/latin_site_v2/scripts/web/services/progress_service.py
from __future__ import annotations

from scripts.web.db import fetch_one, execute

# Convention status (INTEGER) alignée schema.sql:
# 0 = new (jamais travaillé)
# 1 = in_progress
# 2 = done


def progress_tables_ready() -> bool:
    r = fetch_one(
        "SELECT 1 AS ok FROM sqlite_master WHERE type='table' AND name='user_phrase_progress' LIMIT 1",
        (),
    )
    return bool(r)


def compute_phrase_score_simple(user_id: int, phrase_id: int) -> float:
    """
    Score simple, robuste (0..100):
    - total = nb tokens phrase
    - filled = nb tokens dont GA contient au moins une info “non défaut”
    """
    total_row = fetch_one(
        "SELECT COUNT(*) AS n FROM tokens WHERE phrase_id=?",
        (int(phrase_id),),
    )
    total = int((total_row["n"] if total_row else 0) or 0)
    if total <= 0:
        return 0.0

    filled_row = fetch_one(
        """
        SELECT COUNT(*) AS n
        FROM grammatical_analysis
        WHERE user_id=? AND phrase_id=?
          AND (
            (categorie IS NOT NULL AND categorie != '' AND categorie != 'inconnu')
            OR (lemme IS NOT NULL AND lemme != '')
            OR (sens IS NOT NULL AND sens != '' AND sens != 'inconnu')
            OR (cas IS NOT NULL AND cas != '')
            OR (nombre IS NOT NULL AND nombre != '')
            OR (genre IS NOT NULL AND genre != '')
            OR (degre IS NOT NULL AND degre != '')
            OR (mode IS NOT NULL AND mode != '')
            OR (temps IS NOT NULL AND temps != '')
            OR (voix IS NOT NULL AND voix != '')
            OR (personne IS NOT NULL AND personne != '')
            OR (verbe_nombre IS NOT NULL AND verbe_nombre != '')
            OR (pronom_type IS NOT NULL AND pronom_type != '')
            OR (pronom_personne IS NOT NULL AND pronom_personne != '')
            OR (pronom_nombre IS NOT NULL AND pronom_nombre != '')
            OR (pronom_genre IS NOT NULL AND pronom_genre != '')
            OR (participe_type IS NOT NULL AND participe_type != '')
            OR (participe_temps IS NOT NULL AND participe_temps != '')
            OR (participe_voix IS NOT NULL AND participe_voix != '')
            OR (role_lat IS NOT NULL AND role_lat != '')
            OR (notes IS NOT NULL AND notes != '')
          )
        """,
        (int(user_id), int(phrase_id)),
    )
    filled = int((filled_row["n"] if filled_row else 0) or 0)

    score = 100.0 * float(filled) / float(total)
    if score < 0:
        score = 0.0
    if score > 100:
        score = 100.0
    return score


def upsert_phrase_progress(user_id: int, phrase_id: int, status: int, score: float) -> None:
    """
    UPSERT SQLite compatible schéma V4.1.2 (status INTEGER, score REAL).
    - updated_at = now à chaque write
    - completed_at = now si status=2, sinon NULL
    """
    if not progress_tables_ready():
        return

    execute(
        """
        INSERT INTO user_phrase_progress (user_id, phrase_id, status, score, completed_at, updated_at)
        VALUES (
          ?, ?, ?, ?,
          CASE WHEN ? = 2 THEN datetime('now') ELSE NULL END,
          datetime('now')
        )
        ON CONFLICT(user_id, phrase_id)
        DO UPDATE SET
          status = excluded.status,
          score  = excluded.score,
          completed_at = CASE WHEN excluded.status = 2 THEN datetime('now') ELSE NULL END,
          updated_at   = datetime('now')
        """,
        (int(user_id), int(phrase_id), int(status), float(score), int(status)),
    )


def touch_progress_on_save(user_id: int, phrase_id: int) -> None:
    """
    À appeler après chaque POST "Sauver" token.
    """
    score = compute_phrase_score_simple(int(user_id), int(phrase_id))
    status = 2 if score >= 100.0 else 1
    upsert_phrase_progress(int(user_id), int(phrase_id), int(status), float(score))
