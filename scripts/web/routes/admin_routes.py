# scripts/web/routes/admin_routes.py
from __future__ import annotations

from flask import Blueprint, render_template, request, redirect, url_for, session, abort, flash

from scripts.web.db import fetch_all, fetch_one, execute, table_exists, table_has_column
from scripts.web.auth import set_current_user, DEFAULT_USER_SLUG, get_due_count

bp_admin = Blueprint("bp_admin", __name__)

# ------------------------------------------------------------
# Admin guard (provisoire: admin = slug == DEFAULT_USER_SLUG)
# ------------------------------------------------------------
def _is_admin() -> bool:
    slug = (session.get("user_slug") or DEFAULT_USER_SLUG).strip() or DEFAULT_USER_SLUG
    return slug == DEFAULT_USER_SLUG

def _require_admin() -> None:
    if not _is_admin():
        abort(403, "Admin only")


# ------------------------------------------------------------
# Users list
# ------------------------------------------------------------
@bp_admin.get("/v2/admin/users")
def v2_admin_users():
    _require_admin()

    cols = ["id", "slug"]
    if table_has_column("users", "display_name"):
        cols.append("display_name")
    if table_has_column("users", "is_active"):
        cols.append("is_active")
    if table_has_column("users", "created_at"):
        cols.append("created_at")
    if table_has_column("users", "last_login_at"):
        cols.append("last_login_at")

    users = fetch_all(f"SELECT {', '.join(cols)} FROM users ORDER BY slug ASC", ())

    users_out = []
    for u in users:
        d = {k: u[k] for k in cols if k in u.keys()}
        try:
            d["due_count"] = get_due_count(int(d["id"]))
        except Exception:
            d["due_count"] = 0
        users_out.append(d)

    return render_template(
        "v2/admin_users.html",
        users=users_out,
        active_user_id=session.get("user_id"),
        is_admin=True,
    )


# ------------------------------------------------------------
# Create user (robuste: check slug + check email UNIQUE)
# ------------------------------------------------------------
@bp_admin.post("/v2/admin/users/create")
def v2_admin_users_create():
    _require_admin()

    slug = (request.form.get("slug") or "").strip()
    display_name = (request.form.get("display_name") or "").strip()
    is_active = 1 if (request.form.get("is_active") or "1") == "1" else 0

    if not slug:
        flash("Slug requis.", "error")
        return redirect(url_for("bp_admin.v2_admin_users"))

    exists = fetch_one("SELECT id FROM users WHERE slug=?", (slug,))
    if exists:
        flash("Slug déjà utilisé.", "error")
        return redirect(url_for("bp_admin.v2_admin_users"))

    # email auto (ton schéma impose UNIQUE sur users.email)
    email = f"{slug}@local"
    if table_has_column("users", "email"):
        exists_email = fetch_one("SELECT id FROM users WHERE email=?", (email,))
        if exists_email:
            flash(f"Email déjà utilisé : {email}. Change le slug.", "error")
            return redirect(url_for("bp_admin.v2_admin_users"))

    if not display_name:
        display_name = slug

    cols = ["slug"]
    vals = [slug]

    if table_has_column("users", "email"):
        cols.append("email"); vals.append(email)
    if table_has_column("users", "display_name"):
        cols.append("display_name"); vals.append(display_name)
    if table_has_column("users", "is_active"):
        cols.append("is_active"); vals.append(is_active)

    if table_has_column("users", "created_at"):
        col_sql = ", ".join(cols + ["created_at"])
        q_sql = ", ".join(["?"] * len(vals) + ["datetime('now')"])
        execute(f"INSERT INTO users ({col_sql}) VALUES ({q_sql})", tuple(vals))
    else:
        col_sql = ", ".join(cols)
        q_sql = ", ".join(["?"] * len(vals))
        execute(f"INSERT INTO users ({col_sql}) VALUES ({q_sql})", tuple(vals))

    flash("Utilisateur créé.", "ok")
    return redirect(url_for("bp_admin.v2_admin_users"))


# ------------------------------------------------------------
# Impersonate (enter as)
# ------------------------------------------------------------
@bp_admin.post("/v2/admin/users/<int:user_id>/impersonate")
def v2_admin_users_impersonate(user_id: int):
    _require_admin()

    row = fetch_one("SELECT id, slug FROM users WHERE id=?", (user_id,))
    if not row:
        abort(404, "User introuvable")

    if table_has_column("users", "is_active"):
        r2 = fetch_one("SELECT is_active FROM users WHERE id=?", (user_id,))
        if r2 and int(r2["is_active"]) != 1:
            flash("Utilisateur inactif.", "error")
            return redirect(url_for("bp_admin.v2_admin_users"))

    set_current_user(int(row["id"]), row["slug"])
    return redirect(url_for("v2_user_home"))


# ------------------------------------------------------------
# Toggle active
# ------------------------------------------------------------
@bp_admin.post("/v2/admin/users/<int:user_id>/toggle_active")
def v2_admin_users_toggle_active(user_id: int):
    _require_admin()

    if not table_has_column("users", "is_active"):
        flash("Colonne is_active absente.", "error")
        return redirect(url_for("bp_admin.v2_admin_users"))

    row = fetch_one("SELECT is_active FROM users WHERE id=?", (user_id,))
    if not row:
        abort(404, "User introuvable")

    new_val = 0 if int(row["is_active"]) == 1 else 1
    execute("UPDATE users SET is_active=? WHERE id=?", (new_val, user_id))
    flash("Statut mis à jour.", "ok")
    return redirect(url_for("bp_admin.v2_admin_users"))


# ------------------------------------------------------------
# User detail (endpoint attendu par admin_users.html)
# ------------------------------------------------------------
@bp_admin.get("/v2/admin/users/<int:user_id>")
def v2_admin_user_detail(user_id: int):
    _require_admin()

    cols = ["id", "slug"]
    if table_has_column("users", "display_name"):
        cols.append("display_name")
    if table_has_column("users", "email"):
        cols.append("email")
    if table_has_column("users", "is_active"):
        cols.append("is_active")
    if table_has_column("users", "created_at"):
        cols.append("created_at")
    if table_has_column("users", "last_login_at"):
        cols.append("last_login_at")

    user = fetch_one(f"SELECT {', '.join(cols)} FROM users WHERE id=?", (user_id,))
    if not user:
        abort(404, "User introuvable")

    due = 0
    try:
        due = get_due_count(int(user_id))
    except Exception:
        pass

    stats = {"due_count": due}

    if table_exists("grammatical_analysis") and table_has_column("grammatical_analysis", "user_id"):
        r = fetch_one("SELECT COUNT(*) AS n FROM grammatical_analysis WHERE user_id=?", (user_id,))
        if r and r["n"] is not None:
            stats["ga_rows"] = int(r["n"])

    for t in ("user_cards", "cards_srs", "review_queue", "cards"):
        if table_exists(t) and table_has_column(t, "user_id"):
            r = fetch_one(f"SELECT COUNT(*) AS n FROM {t} WHERE user_id=?", (user_id,))
            if r and r["n"] is not None:
                stats[f"{t}_rows"] = int(r["n"])

    return render_template("v2/admin_user_detail.html", user=user, stats=stats, is_admin=True)


# ------------------------------------------------------------
# Resets
# ------------------------------------------------------------
@bp_admin.post("/v2/admin/users/<int:user_id>/reset")
def v2_admin_user_reset(user_id: int):
    _require_admin()

    what = (request.form.get("what") or "").strip()

    # Reset GA
    if what == "ga" and table_exists("grammatical_analysis") and table_has_column("grammatical_analysis", "user_id"):
        execute("DELETE FROM grammatical_analysis WHERE user_id=?", (user_id,))
        flash("Travail grammatical_analysis supprimé pour cet utilisateur.", "ok")
        return redirect(url_for("bp_admin.v2_admin_user_detail", user_id=user_id))

    # Reset cards
    if what == "cards":
        deleted_any = False
        for t in ("user_cards", "cards_srs", "review_queue", "cards"):
            if table_exists(t) and table_has_column(t, "user_id"):
                execute(f"DELETE FROM {t} WHERE user_id=?", (user_id,))
                deleted_any = True

        flash(
            "Cartes/SRS supprimés (si tables présentes)." if deleted_any else "Aucune table de cartes trouvée.",
            "ok"
        )
        return redirect(url_for("bp_admin.v2_admin_user_detail", user_id=user_id))

    flash("Reset inconnu ou table absente.", "error")
    return redirect(url_for("bp_admin.v2_admin_user_detail", user_id=user_id))
