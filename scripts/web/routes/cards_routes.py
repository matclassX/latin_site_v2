# /Users/mat/Desktop/latin_site_v2/scripts/web/routes/cards_routes.py
from __future__ import annotations

from flask import Blueprint, abort, jsonify, redirect, request, url_for, render_template

from ..auth import current_user_id, current_user_slug
from ..services.cards_service import (
    cards_tables_ready,
    due_count_for_user,
    pick_next_due_card,
    apply_review_grade,
    ensure_lexeme_and_card_from_token,
    review_get_due_batch,
)
from ..db import fetch_all, table_exists

bp_cards = Blueprint("bp_cards", __name__)


def _derive_back_asset(front_asset: str) -> str:
    """v2/img/ad.png -> v2/img/ad_b.png (même dossier, suffixe _b avant extension)."""
    fa = (front_asset or "").strip()
    if not fa:
        return ""
    low = fa.lower()
    if low.endswith(".png"):
        return fa[:-4] + "_b.png"
    if low.endswith(".jpg"):
        return fa[:-4] + "_b.jpg"
    if low.endswith(".jpeg"):
        return fa[:-5] + "_b.jpeg"
    if low.endswith(".webp"):
        return fa[:-5] + "_b.webp"
    # fallback
    return fa + "_b"


# ============================================================
# Cards library (TEMPLATE)
# ============================================================

@bp_cards.get("/v2/cards", endpoint="v2_cards")
def v2_cards():
    uid = current_user_id()
    if not cards_tables_ready():
        abort(500, "Tables cards/card_links/user_cards/user_card_reviews absentes (appliquer schema).")

    q = (request.args.get("q") or "").strip()
    state = (request.args.get("state") or "").strip()
    due = (request.args.get("due") or "").strip()

    where = ["uc.user_id=?"]
    params = [uid]

    if state:
        where.append("uc.state=?")
        params.append(state)

    if due == "1":
        where.append("datetime(uc.next_due_at) <= datetime('now')")
        where.append("uc.state!='suspended'")

    if q:
        where.append("(c.title LIKE ? OR c.front_text LIKE ? OR c.back_text LIKE ? OR c.slug LIKE ? OR c.key LIKE ?)")
        qq = f"%{q}%"
        params.extend([qq, qq, qq, qq, qq])

    rows = fetch_all(
        f"""
        SELECT
          c.id AS card_id,
          c.slug, c.type, c.key, c.title, c.front_text, c.back_text, c.front_asset,
          uc.state, uc.ease, uc.interval_days, uc.reps, uc.lapses,
          uc.next_due_at
        FROM user_cards uc
        JOIN cards c ON c.id = uc.card_id
        WHERE {" AND ".join(where)}
        ORDER BY datetime(uc.next_due_at) ASC, c.title COLLATE NOCASE ASC
        LIMIT 200
        """,
        tuple(params),
    )

    due_count = due_count_for_user(uid)

    # ---- dicts propres pour Jinja ----
    cards = []
    for r in rows:
        d = dict(r)

        front_asset = (d.get("front_asset") or "").strip()   # ex: "v2/img/ad.png"
        back_asset = _derive_back_asset(front_asset)         # ex: "v2/img/ad_b.png"

        cards.append({
            "card_id": d.get("card_id"),
            "slug": d.get("slug"),
            "type": d.get("type"),
            "key": d.get("key") or d.get("slug") or "",
            "title": d.get("title") or d.get("front_text") or d.get("slug") or "Carte",
            "front_text": d.get("front_text") or "",
            "back_text": d.get("back_text") or "",
            "front_asset": front_asset,
            "back_asset": back_asset,
            "state": d.get("state") or "new",
            "ease": d.get("ease"),
            "interval_days": d.get("interval_days"),
            "reps": d.get("reps") or 0,
            "lapses": d.get("lapses") or 0,
            "next_due_at": d.get("next_due_at"),
        })

    # ⚠️ ton template utilise "flt" ; ici on mappe "state" -> "flt"
    return render_template(
        "v2/cards.html",
        active_user_slug=current_user_slug(),
        due_count=due_count,
        total=len(rows),
        q=q,
        flt=(state or "all"),
        due=due,
        state=state,
        cards=cards,
        # si tu as un resume réel, branche-le ensuite ; sinon laisse None
        resume_phrase_id=None,
    )


# ============================================================
# Review session (inline HTML) — inchangé pour l’instant
# ============================================================

@bp_cards.get("/v2/review", endpoint="v2_review")
def v2_review():
    uid = current_user_id()
    if not cards_tables_ready():
        abort(500, "Tables cards/card_links/user_cards/user_card_reviews absentes (appliquer schema).")

    row = pick_next_due_card(uid)
    due_count = due_count_for_user(uid)

    if not row:
        return (
            "<!doctype html><html><head><meta charset='utf-8'><title>Révision</title></head>"
            "<body style='font-family:system-ui;background:#0b0b0c;color:#f2f2f2;max-width:860px;margin:32px auto'>"
            f"<h1>Révision — {current_user_slug()}</h1>"
            f"<p style='opacity:.8'>Aucune carte due. (due_count={due_count})</p>"
            f"<p><a style='color:#fff' href='{url_for('v2_cards')}'>Voir la cartothèque</a></p>"
            "</body></html>"
        )

    title = row.get("title") or row.get("front_text") or "Carte"
    front = row.get("front_text") or ""
    back = row.get("back_text") or ""
    asset = row.get("front_asset") or ""

    img_html = (
        f"<img src='{url_for('static', filename=asset)}' style='width:120px;height:120px;object-fit:cover;border-radius:18px;border:1px solid rgba(255,255,255,.12)'>"
        if asset
        else ""
    )

    return (
        "<!doctype html><html><head><meta charset='utf-8'><title>Révision</title></head>"
        "<body style='font-family:system-ui;background:#0b0b0c;color:#f2f2f2;max-width:860px;margin:32px auto'>"
        f"<div style='display:flex;justify-content:space-between;align-items:center;gap:12px'>"
        f"<h1 style='margin:0'>Révision — {current_user_slug()}</h1>"
        f"<div style='opacity:.8'>Dues: <b>{due_count}</b></div>"
        f"</div>"
        "<div style='margin-top:18px;border:1px solid rgba(255,255,255,.12);border-radius:18px;padding:18px;background:rgba(255,255,255,.03)'>"
        f"<div style='display:flex;gap:18px;align-items:flex-start'>{img_html}"
        f"<div style='flex:1'>"
        f"<div style='opacity:.7;font-size:13px;margin-bottom:6px'>{title}</div>"
        f"<div id='cardFront' style='font-size:28px;font-weight:700'>{front}</div>"
        f"<div id='cardBack' style='display:none;margin-top:12px;font-size:18px;opacity:.9'>{back}</div>"
        f"<div style='margin-top:14px'>"
        f"<button id='flipBtn' style='padding:10px 12px;border-radius:12px;border:1px solid rgba(255,255,255,.14);background:#131316;color:#fff'>Flip</button>"
        f"</div>"
        f"</div></div>"
        "<hr style='border:none;border-top:1px solid rgba(255,255,255,.10);margin:16px 0'>"
        "<div style='display:flex;gap:10px;flex-wrap:wrap'>"
        + "".join(
            f"""
            <form method="post" action="{url_for('v2_review_rate')}" style="margin:0">
              <input type="hidden" name="card_id" value="{int(row['card_id'])}">
              <input type="hidden" name="grade" value="{g}">
              <button type="submit" style="padding:10px 14px;border-radius:12px;border:1px solid rgba(255,255,255,.14);background:#1b1b1e;color:#fff">
                {label}
              </button>
            </form>
            """
            for g, label in [("again", "Again"), ("hard", "Hard"), ("good", "Good"), ("easy", "Easy")]
        )
        + "</div>"
        "</div>"
        f"<p style='margin-top:14px;opacity:.75'><a style='color:#fff' href='{url_for('v2_cards')}'>Cartothèque</a></p>"
        "<script>"
        "const flipBtn=document.getElementById('flipBtn');"
        "const back=document.getElementById('cardBack');"
        "flipBtn.addEventListener('click',()=>{back.style.display=(back.style.display==='none')?'block':'none';});"
        "</script>"
        "</body></html>"
    )


@bp_cards.post("/v2/review/rate", endpoint="v2_review_rate")
def v2_review_rate():
    uid = current_user_id()
    if not cards_tables_ready():
        abort(500, "Tables cards/card_links/user_cards/user_card_reviews absentes (appliquer schema).")

    card_id = int(request.form.get("card_id") or 0)
    grade = (request.form.get("grade") or "").strip().lower()
    if grade not in ("again", "hard", "good", "easy"):
        abort(400, "grade invalide")

    apply_review_grade(uid, card_id, grade)
    return redirect(url_for("v2_review"))


# ============================================================
# API: memory add (JSON) — inchangé
# ============================================================

@bp_cards.post("/v2/memory/add", endpoint="v2_memory_add")
def v2_memory_add():
    uid = current_user_id()
    if not cards_tables_ready():
        abort(500, "Tables cards/card_links/user_cards/user_card_reviews absentes (appliquer schema).")
    if not table_exists("lexemes") or not table_exists("user_lexeme_state"):
        abort(500, "Tables lexemes/user_lexeme_state absentes (appliquer schema).")

    data = request.get_json(silent=True) or request.form

    phrase_id = int(data.get("phrase_id") or 0)
    token_n_src = int(data.get("token_n_src") or 0)
    categorie = (data.get("categorie") or "").strip()
    lemma = (data.get("lemma") or data.get("lemme") or "").strip()
    sens = (data.get("sens") or "").strip()

    ref_lemma = (data.get("ref_lemma") or "").strip()
    ref_sens = (data.get("ref_sens") or "").strip()

    if phrase_id <= 0 or token_n_src <= 0:
        return jsonify({"ok": False, "reason": "missing_phrase_or_token"}), 400
    if not lemma or not sens:
        return jsonify({"ok": False, "reason": "missing_lemma_or_sense"}), 400

    res = ensure_lexeme_and_card_from_token(
        user_id=uid,
        phrase_id=phrase_id,
        token_n_src=token_n_src,
        categorie=categorie,
        lemma=lemma,
        sens=sens,
        ref_lemma=ref_lemma,
        ref_sens=ref_sens,
        lang="la",
    )
    return jsonify(res)
