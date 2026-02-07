# latin_site_v2/scripts/web/services/study_service.py
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from ..db import fetch_one, fetch_all, execute, execute_many, has_grammatical_reference, table_has_column
from ..utils import ns, is_punct_token, norm_cat, cat_is_empty_or_unknown, norm, underline_from_overall
from .cards_service import maybe_store_lexeme_card_for_token
from .library_service import author_id_for_phrase, guard_author_in_library


def ensure_ga_canvas_for_phrase(user_id: int, phrase_id: int) -> None:
    c = fetch_one(
        "SELECT COUNT(*) AS c FROM grammatical_analysis WHERE user_id=? AND phrase_id=?",
        (user_id, phrase_id),
    )
    if c and int(c["c"] or 0) > 0:
        return

    toks = fetch_all(
        "SELECT token_n_src, token_n_reord, mot, marker7 FROM tokens WHERE phrase_id=? ORDER BY token_n_src",
        (phrase_id,),
    )
    if not toks:
        return

    rows = []
    for t in toks:
        mot = str(t["mot"])
        cat0 = "ponctuation" if is_punct_token(mot) else "inconnu"
        rows.append(
            (
                user_id,
                phrase_id,
                int(t["token_n_src"]),
                int(t["token_n_reord"] or 0),
                mot,
                cat0,
                str(t["marker7"] or ""),
            )
        )

    execute_many(
        """
        INSERT INTO grammatical_analysis(
          user_id, phrase_id,
          token_n_src, token_n_reord,
          mot, lemme, sens, sens_ref, categorie, marker7,
          cas, nombre, genre, degre,
          mode, temps, voix, personne, verbe_nombre,
          pronom_type, pronom_personne, pronom_nombre, pronom_genre,
          participe_type, participe_temps, participe_voix,
          notes, role_lat,
          state
        )
        VALUES(
          ?, ?,
          ?, ?,
          ?, '', '', '', ?, ?,
          '', '', '', '',
          '', '', '', '', '',
          '', '', '', '',
          '', '', '',
          '', '',
          0
        )
        ON CONFLICT(user_id, phrase_id, token_n_src) DO NOTHING
        """,
        [(u, p, nsrc, nre, mot, cat0, m7) for (u, p, nsrc, nre, mot, cat0, m7) in rows],
    )


def _select_ref(col: str, alias: str) -> str:
    if has_grammatical_reference() and table_has_column("grammatical_reference", col):
        return f"gr.{col} AS {alias}"
    return f"NULL AS {alias}"


def load_context_for_phrase(user_id: int, phrase_id: int) -> Dict[str, Any]:
    # guard bibliothèque
    ok, reason = guard_author_in_library(user_id, author_id_for_phrase(phrase_id))
    if not ok:
        return {"_guard_fail": True, "_guard_reason": reason}

    phrase_row = fetch_one("SELECT id, paragraph_id, n, content FROM phrases WHERE id=?", (phrase_id,))
    if not phrase_row:
        return {"_not_found": True}
    phrase = ns(phrase_row)

    paragraph = ns(fetch_one("SELECT id, part_id, title FROM paragraphs WHERE id=?", (phrase.paragraph_id,)))
    part = ns(fetch_one("SELECT id, work_id, title FROM parts WHERE id=?", (paragraph.part_id,))) if paragraph else None
    work = ns(fetch_one("SELECT id, author_id, title FROM works WHERE id=?", (part.work_id,))) if part else None
    author = ns(fetch_one("SELECT id, name FROM authors WHERE id=?", (work.author_id,))) if work else None

    ensure_ga_canvas_for_phrase(user_id, phrase_id)

    has_ref = has_grammatical_reference()
    join_ref = "LEFT JOIN grammatical_reference gr ON gr.phrase_id = ga.phrase_id AND gr.token_n_src = ga.token_n_src" if has_ref else ""

    ref_fields = [
        _select_ref("categorie", "categorie_ref"),
        _select_ref("token_n_reord", "token_n_reord_ref"),
        _select_ref("lemme", "lemme_ref"),
        _select_ref("sens", "sens_lex_ref"),
        _select_ref("sens_ref", "sens_ref_ref"),
        _select_ref("cas", "cas_ref"),
        _select_ref("nombre", "nombre_ref"),
        _select_ref("genre", "genre_ref"),
        _select_ref("mode", "mode_ref"),
        _select_ref("temps", "temps_ref"),
        _select_ref("voix", "voix_ref"),
    ]

    rows = fetch_all(
        f"""
        SELECT
          ga.id AS ga_row_id,
          ga.user_id, ga.phrase_id,
          ga.token_n_src, ga.token_n_reord,
          ga.mot, ga.lemme, ga.sens, ga.sens_ref, ga.categorie,
          ga.marker7,
          ga.cas, ga.nombre, ga.genre, ga.degre,
          ga.mode, ga.temps, ga.voix, ga.personne, ga.verbe_nombre,
          ga.pronom_type, ga.pronom_personne, ga.pronom_nombre, ga.pronom_genre,
          ga.participe_type, ga.participe_temps, ga.participe_voix,
          ga.notes, ga.role_lat,
          ga.state,
          {", ".join(ref_fields)}
        FROM grammatical_analysis ga
        {join_ref}
        WHERE ga.user_id=? AND ga.phrase_id=?
        ORDER BY ga.token_n_src ASC, ga.id ASC
        """,
        (user_id, phrase_id),
    )

    tokens = []
    for r in rows:
        rr = dict(r)
        rr["token_n"] = rr.get("token_n_src")

        rr["categorie"] = rr.get("categorie") or ""
        rr["sens"] = rr.get("sens") or ""
        rr["lemme"] = rr.get("lemme") or ""

        rr["lemme_ref"] = (rr.get("lemme_ref") or "").strip()
        rr["sens_lex_ref"] = (rr.get("sens_lex_ref") or "").strip()
        rr["categorie_ref"] = rr.get("categorie_ref") or ""

        sens_ref = (rr.get("sens_ref_ref") or "").strip()
        if not sens_ref:
            sens_ref = (rr.get("sens_ref") or "").strip()
        rr["sens_ref"] = sens_ref

        reord = rr.get("token_n_reord_ref")
        rr["token_n_reord"] = int((reord if reord is not None else rr.get("token_n_reord")) or 0)

        # catégorie compare
        cat_work = rr["categorie"]
        cat_ref = rr["categorie_ref"]
        if cat_ref:
            if cat_is_empty_or_unknown(cat_work):
                rr["cat_ok"] = 0
                rr["cat_class"] = "st-cat-empty"
            elif norm_cat(cat_work) == norm_cat(cat_ref):
                rr["cat_ok"] = 1
                rr["cat_class"] = "st-cat-ok"
            else:
                rr["cat_ok"] = 0
                rr["cat_class"] = "st-cat-diff"
        else:
            rr["cat_ok"] = 1 if (not cat_is_empty_or_unknown(cat_work)) else 0
            rr["cat_class"] = "st-cat-ok" if rr["cat_ok"] else "st-cat-empty"

        rr["lemme_ok"] = 1 if (norm(rr["lemme"]) and (not rr["lemme_ref"] or norm(rr["lemme"]) == norm(rr["lemme_ref"]))) else 0
        rr["sens_ok"] = 1 if (norm(rr["sens"]) and (not rr["sens_lex_ref"] or norm(rr["sens"]) == norm(rr["sens_lex_ref"]))) else 0

        if rr["cat_class"] == "st-cat-diff":
            rr["state_class"] = "token-wrong"
        elif rr["cat_ok"] and rr["sens_ok"] and rr["lemme_ok"]:
            rr["state_class"] = "token-ok"
        elif cat_is_empty_or_unknown(rr["categorie"]) and (not rr["sens_ok"]) and (not rr["lemme_ok"]):
            rr["state_class"] = "token-empty"
        else:
            rr["state_class"] = "token-partial"

        rr["underline_class"] = underline_from_overall(rr["state_class"])
        tokens.append(ns(rr))

    # prev/next dans le paragraphe
    prev_row = fetch_one(
        """
        SELECT id FROM phrases
        WHERE paragraph_id=?
          AND (n < ? OR (n = ? AND id < ?))
        ORDER BY n DESC, id DESC
        LIMIT 1
        """,
        (phrase.paragraph_id, phrase.n, phrase.n, phrase.id),
    )
    next_row = fetch_one(
        """
        SELECT id FROM phrases
        WHERE paragraph_id=?
          AND (n > ? OR (n = ? AND id > ?))
        ORDER BY n ASC, id ASC
        LIMIT 1
        """,
        (phrase.paragraph_id, phrase.n, phrase.n, phrase.id),
    )
    prev_phrase_id = int(prev_row["id"]) if prev_row else None
    next_phrase_id = int(next_row["id"]) if next_row else None

    # gating traduction (cat non ponctuation rempli)
    non_punct = [t for t in tokens if norm(getattr(t, "categorie", "")) != "ponctuation"]
    denom = max(1, len(non_punct))
    num_ok = sum(
        1 for t in non_punct
        if (norm(getattr(t, "categorie", "")) and norm(getattr(t, "categorie", "")) != "inconnu")
    )
    translation_ready = (num_ok == denom)

    translation_items: List[Dict[str, Any]] = []
    for t in tokens:
        reord2 = int(getattr(t, "token_n_reord", 0) or 0)
        sref2 = (getattr(t, "sens_ref", "") or "").strip()
        if reord2 > 0 and sref2:
            translation_items.append(
                {
                    "token_n_reord": reord2,
                    "sens_ref": sref2,
                    "token_n_src": int(getattr(t, "token_n_src", 0) or 0),
                }
            )
    translation_items.sort(key=lambda x: x["token_n_reord"])

    return dict(
        phrase=phrase,
        paragraph=paragraph,
        part=part,
        work=work,
        author=author,
        tokens=tokens,
        translation_ready=translation_ready,
        translation_items=translation_items,
        tokens_count=len(tokens),
        prev_phrase_id=prev_phrase_id,
        next_phrase_id=next_phrase_id,
        has_reference=has_ref,
        user_id=user_id,
    )


def reset_work(user_id: int, phrase_id: int) -> bool:
    existing = fetch_one(
        "SELECT COUNT(*) AS c FROM grammatical_analysis WHERE user_id=? AND phrase_id=?",
        (user_id, phrase_id),
    )
    if not existing or int(existing["c"] or 0) == 0:
        return False

    execute(
        """
        UPDATE grammatical_analysis
        SET
          categorie='inconnu',
          lemme='',
          sens='',
          sens_ref='',

          marker7='',
          cas='',
          nombre='',
          genre='',
          degre='',
          mode='',
          temps='',
          voix='',
          personne='',
          verbe_nombre='',

          pronom_type='',
          pronom_personne='',
          pronom_nombre='',
          pronom_genre='',

          participe_type='',
          participe_temps='',
          participe_voix='',

          notes='',
          role_lat='',

          state=0,
          updated_at=datetime('now')
        WHERE user_id=? AND phrase_id=?
        """,
        (user_id, phrase_id),
    )
    return True


def save_token(
    *,
    user_id: int,
    phrase_id: int,
    token_n_src: int,
    mot: str,
    categorie_in: str,
    lemme_in: str,
    sens: str,
    morpho: Dict[str, str],
) -> Tuple[bool, List[str], Dict[str, str]]:
    """
    Retour:
      ok_bool,
      messages[],
      info{ 'rejected_cat': '0/1', 'rejected_lemme': '0/1' }
    """
    ga = fetch_one(
        """
        SELECT id, categorie, lemme
        FROM grammatical_analysis
        WHERE user_id=? AND phrase_id=? AND token_n_src=?
        """,
        (user_id, phrase_id, token_n_src),
    )
    if not ga:
        return False, ["Token introuvable (GA)."], {}

    ga_id = int(ga["id"])
    old_cat = (ga["categorie"] or "").strip()
    old_lemme = (ga["lemme"] or "").strip()

    # refs strictes (cat/lemme/sens)
    ref_cat = ref_lemme = ref_sens = ""
    if has_grammatical_reference():
        gr = fetch_one(
            "SELECT categorie, lemme, sens FROM grammatical_reference WHERE phrase_id=? AND token_n_src=?",
            (phrase_id, token_n_src),
        )
        if gr:
            ref_cat = (gr["categorie"] or "").strip()
            ref_lemme = (gr["lemme"] or "").strip()
            ref_sens = (gr["sens"] or "").strip()

    # strict cat
    rejected_cat = False
    flagged_cat = (categorie_in or old_cat or "inconnu").strip()
    if ref_cat:
        if cat_is_empty_or_unknown(categorie_in):
            flagged_cat = "inconnu"
        elif norm_cat(categorie_in) == norm_cat(ref_cat):
            flagged_cat = categorie_in
        else:
            rejected_cat = True
            flagged_cat = old_cat or "inconnu"

    # strict lemme
    rejected_lemme = False
    flagged_lemme = (lemme_in or old_lemme or "").strip()
    if ref_lemme:
        if not (lemme_in or "").strip():
            flagged_lemme = ""
        elif norm(lemme_in) == norm(ref_lemme):
            flagged_lemme = lemme_in
        else:
            rejected_lemme = True
            flagged_lemme = old_lemme or ""

    # update “libres”
    execute(
        """
        UPDATE grammatical_analysis
        SET
          mot=?,
          sens=?,
          cas=?,
          nombre=?,
          genre=?,
          degre=?,
          mode=?,
          temps=?,
          voix=?,
          personne=?,
          verbe_nombre=?,
          pronom_type=?,
          pronom_personne=?,
          pronom_nombre=?,
          pronom_genre=?,
          participe_type=?,
          participe_temps=?,
          participe_voix=?,
          updated_at=datetime('now')
        WHERE id=?
        """,
        (
            mot,
            sens,
            morpho.get("cas", ""),
            morpho.get("nombre", ""),
            morpho.get("genre", ""),
            morpho.get("degre", ""),
            morpho.get("mode", ""),
            morpho.get("temps", ""),
            morpho.get("voix", ""),
            morpho.get("personne", ""),
            morpho.get("verbe_nombre", ""),
            morpho.get("pronom_type", ""),
            morpho.get("pronom_personne", ""),
            morpho.get("pronom_nombre", ""),
            morpho.get("pronom_genre", ""),
            morpho.get("participe_type", ""),
            morpho.get("participe_temps", ""),
            morpho.get("participe_voix", ""),
            ga_id,
        ),
    )

    # update stricts
    if not rejected_lemme:
        execute("UPDATE grammatical_analysis SET lemme=?, updated_at=datetime('now') WHERE id=?", (flagged_lemme, ga_id))
    if not rejected_cat:
        execute("UPDATE grammatical_analysis SET categorie=?, updated_at=datetime('now') WHERE id=?", (flagged_cat, ga_id))

    messages: List[str] = []
    if rejected_cat:
        messages.append(f"Catégorie refusée (≠ référence). Réf : « {ref_cat} ». Conservée : « {old_cat or 'inconnu'} ».")
    if rejected_lemme:
        messages.append(f"Lemme refusé (≠ référence). Réf : « {ref_lemme} ». Conservé : « {old_lemme or '∅'} ».")
    if not messages:
        messages.append("Token enregistré.")

    # hook cards (silencieux)
    maybe_store_lexeme_card_for_token(
        user_id=user_id,
        phrase_id=phrase_id,
        token_n_src=token_n_src,
        categorie=flagged_cat,
        lemma=flagged_lemme,
        sens=sens,
        ref_lemma=ref_lemme,
        ref_sens=ref_sens,
    )

    return True, messages, {"rejected_cat": "1" if rejected_cat else "0", "rejected_lemme": "1" if rejected_lemme else "0"}
