# /Users/mat/Desktop/latin_site_v2/scripts/web/services/cards_service.py
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from ..db import (
    fetch_one,
    fetch_all,
    table_exists,
    tx,
    normalize_lemme,
    upsert_lexeme,
    touch_user_lexeme_state,
    make_token_key,
    upsert_card,
    link_card_entity,
    ensure_user_card,
    get_due_cards,
    insert_user_card_review,
    update_user_card_schedule,
)
from ..utils import strip_accents_basic, norm_cat, norm

_slug_re = re.compile(r"[^a-z0-9\-]+")


# ============================================================
# Basics
# ============================================================

def slugify(s: str) -> str:
    s = (s or "").strip().lower()
    s = strip_accents_basic(s)
    s = s.replace(" ", "-")
    s = _slug_re.sub("", s)
    s = re.sub(r"-{2,}", "-", s).strip("-")
    return s


def cards_tables_ready() -> bool:
    # V4.1.2: cards.key + card_links.entity_key + user_cards.queue
    return (
        table_exists("cards")
        and table_exists("card_links")
        and table_exists("user_cards")
        and table_exists("user_card_reviews")
    )


def lexeme_tables_ready() -> bool:
    return table_exists("lexemes") and table_exists("user_lexeme_state")


# ============================================================
# Card identity
# ============================================================

def build_lexeme_card_key(lang: str, lemma: str, categorie: str) -> str:
    """
    Clé stable (UNIQUE(type,key)) : déterministe.
    """
    lang = (lang or "la").strip().lower()
    lemma_norm = normalize_lemme(lemma)
    catn = norm_cat(categorie) or ""
    return f"{lang}|{lemma_norm}|{catn}"


def build_lexeme_card_slug(lang: str, lemma: str, categorie: str) -> str:
    lang = (lang or "la").strip().lower()
    return f"lex:{lang}:{slugify(lemma)}:{slugify(norm_cat(categorie) or 'x')}"


# ============================================================
# Memory capture (from study/token)
# ============================================================

def ensure_lexeme_and_card_from_token(
    *,
    user_id: int,
    phrase_id: int,
    token_n_src: int,
    categorie: str,
    lemma: str,
    sens: str,
    ref_lemma: str = "",
    ref_sens: str = "",
    lang: str = "la",
) -> Dict[str, object]:
    """
    Action explicite "Ajouter à la mémoire" (depuis l'étude).
    """
    if not cards_tables_ready():
        raise RuntimeError("cards tables missing")
    if not lexeme_tables_ready():
        raise RuntimeError("lexeme tables missing")

    catn = norm_cat(categorie)
    if catn in ("ponctuation", "inconnu", ""):
        return {"ok": False, "reason": "ignored_category"}

    lemma = (lemma or "").strip()
    sens = (sens or "").strip()
    if not (lemma and sens):
        return {"ok": False, "reason": "missing_lemma_or_sense"}

    # garde-fous (optionnels)
    if ref_lemma and norm(lemma) != norm(ref_lemma):
        return {"ok": False, "reason": "lemma_mismatch_ref"}
    if ref_sens and norm(sens) != norm(ref_sens):
        return {"ok": False, "reason": "sense_mismatch_ref"}

    img = f"v2/img/{slugify(lemma)}.png"
    title = f"{lemma} ({catn})" if catn else lemma

    key = build_lexeme_card_key(lang, lemma, catn)
    slug = build_lexeme_card_slug(lang, lemma, catn)

    with tx():
        lexeme_id = upsert_lexeme(lang=lang, lemme=lemma, categorie=catn, sens_ref="", gloss="")
        touch_user_lexeme_state(user_id, lexeme_id, inc=1)

        card_id = upsert_card(
            slug=slug,
            type="lexeme",
            key=key,
            title=title,
            front_asset=img,
            front_text=lemma,
            back_text=sens,
            tags_json=f'["{lang}","lexeme","{catn}"]',
            meta_json=f'{{"lang":"{lang}","lemma":"{lemma}","categorie":"{catn}"}}',
            source_kind="lexeme",
            source_id=lexeme_id,
        )

        link_card_entity(card_id=card_id, entity_type="lexeme", entity_id=lexeme_id, entity_key="")
        link_card_entity(
            card_id=card_id,
            entity_type="token",
            entity_id=None,
            entity_key=make_token_key(int(phrase_id), int(token_n_src)),
        )
        link_card_entity(card_id=card_id, entity_type="phrase", entity_id=int(phrase_id), entity_key="")

        # Inscription user_cards (idempotent)
        ensure_user_card(user_id, card_id, queue=0)

    created_user_card = False
    r = fetch_one("SELECT 1 FROM user_cards WHERE user_id=? AND card_id=?", (user_id, card_id))
    if r:
        created_user_card = True

    return {
        "ok": True,
        "lexeme_id": int(lexeme_id),
        "card_id": int(card_id),
        "created_card": True,
        "created_user_card": created_user_card,
    }


def maybe_store_lexeme_card_for_token(
    *,
    user_id: int,
    phrase_id: int,
    token_n_src: int,
    categorie: str,
    lemma: str,
    sens: str,
    ref_lemma: str = "",
    ref_sens: str = "",
) -> None:
    """
    Hook silencieux (optionnel) : ne doit JAMAIS casser l'étude.
    """
    try:
        if not cards_tables_ready() or not lexeme_tables_ready():
            return
        _ = ensure_lexeme_and_card_from_token(
            user_id=user_id,
            phrase_id=phrase_id,
            token_n_src=token_n_src,
            categorie=categorie,
            lemma=lemma,
            sens=sens,
            ref_lemma=ref_lemma,
            ref_sens=ref_sens,
            lang="la",
        )
    except Exception:
        return


# ============================================================
# SRS (SM-2)
# ============================================================

def due_count_for_user(user_id: int) -> int:
    if not table_exists("user_cards"):
        return 0
    r = fetch_one(
        """
        SELECT COUNT(*) AS c
        FROM user_cards
        WHERE user_id=?
          AND state!='suspended'
          AND datetime(next_due_at) <= datetime('now')
        """,
        (user_id,),
    )
    return int(r["c"] or 0) if r else 0


def _grade_to_quality(grade: str) -> int:
    """
    Mapping UI -> qualité SM-2 (0..5).
    SM-2 standard utilise une qualité q.
    """
    g = (grade or "").strip().lower()
    if g == "again":
        return 0
    if g == "hard":
        return 3
    if g == "good":
        return 4
    if g == "easy":
        return 5
    return 4


def sm2_apply(
    ease: float,
    interval_days: int,
    reps: int,
    lapses: int,
    grade: str,
) -> Tuple[float, int, int, int, int]:
    """
    SM-2 (SuperMemo 2) adapté "jours" + tes colonnes (ease/interval_days/reps/lapses).
    - ease = EF (E-Factor), min 1.3
    - reps = nombre de répétitions réussies consécutives (SM-2 : "n")
    - interval_days = I (en jours)
    - lapses++ si qualité < 3

    Retour:
      (ease2, interval2, reps2, lapses2, quality)
    """
    ef = float(ease or 2.5)
    I = int(interval_days or 0)
    n = int(reps or 0)
    laps = int(lapses or 0)

    q = _grade_to_quality(grade)

    # Update EF (SM-2)
    # EF' = EF + (0.1 - (5-q)*(0.08 + (5-q)*0.02))
    ef2 = ef + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02))
    if ef2 < 1.3:
        ef2 = 1.3

    if q < 3:
        # échec : reset répétitions "réussies consécutives"
        laps += 1
        n2 = 0
        I2 = 1
        return ef2, I2, n2, laps, q

    # succès
    if n == 0:
        I2 = 1
        n2 = 1
    elif n == 1:
        I2 = 6
        n2 = 2
    else:
        # I(n) = I(n-1) * EF
        base = I if I > 0 else 6
        I2 = int(round(base * ef2))
        if I2 < 1:
            I2 = 1
        n2 = n + 1

    return ef2, I2, n2, laps, q


def pick_next_due_card(user_id: int) -> Optional[dict]:
    cards = get_due_cards(user_id, limit=1)
    return cards[0] if cards else None


def apply_review_grade(user_id: int, card_id: int, grade: str) -> None:
    """
    Met à jour scheduling SM-2 + review log (transaction).
    """
    uc = fetch_one(
        """
        SELECT ease, interval_days, reps, lapses, state
        FROM user_cards
        WHERE user_id=? AND card_id=?
        """,
        (user_id, card_id),
    )
    if not uc:
        raise ValueError("user_card missing")

    ease1 = float(uc["ease"] or 2.5)
    int1 = int(uc["interval_days"] or 0)
    reps1 = int(uc["reps"] or 0)
    laps1 = int(uc["lapses"] or 0)

    grade = (grade or "").strip().lower()
    if grade not in ("again", "hard", "good", "easy"):
        grade = "good"

    ease2, int2, reps2, laps2, q = sm2_apply(ease1, int1, reps1, laps1, grade)

    # état (simple, mais cohérent)
    if q < 3:
        state2 = "learning"
    else:
        # au-delà d'un seuil, tu peux considérer "mature"
        # (option : mature si interval >= 21 jours)
        state2 = "mature" if int2 >= 21 else "review"

    next_due_dt = datetime.utcnow() + timedelta(days=int2)
    next_due_at = next_due_dt.strftime("%Y-%m-%d %H:%M:%S")

    with tx():
        update_user_card_schedule(
            user_id=user_id,
            card_id=card_id,
            state=state2,
            ease=ease2,
            interval_days=int2,
            reps=reps2,
            lapses=laps2,
            next_due_at_iso=next_due_at,
        )
        insert_user_card_review(
            user_id=user_id,
            card_id=card_id,
            grade=grade,
            ease_before=ease1,
            ease_after=ease2,
            interval_before=int1,
            interval_after=int2,
            meta_json=f'{{"q":{q}}}',
        )


# ============================================================
# Convenience wrappers used by routes
# ============================================================

def review_get_due_batch(user_id: int, limit: int = 25) -> List[dict]:
    return get_due_cards(user_id, limit=limit)
