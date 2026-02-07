# scripts/web/routes/auth_routes.py
from __future__ import annotations

from flask import Blueprint, render_template, request, redirect, url_for, session, flash

from scripts.web.db import fetch_all, fetch_one, execute, table_has_column
from scripts.web.auth import (
    DEFAULT_USER_SLUG,
    set_current_user,
    clear_current_user,
    is_user_active,
    touch_last_login,
)

bp_auth = Blueprint("bp_auth", __name__)


def _is_admin_session() -> bool:
    """
    Prototype admin : pour l'instant, admin si slug == DEFAULT_USER_SLUG.
    Tu pourras remplacer ça par un vrai champ users.is_admin plus tard.
    """
    slug = (session.get("user_slug") or DEFAULT_USER_SLUG).strip() or DEFAULT_USER_SLUG
    return slug == DEFAULT_USER_SLUG


@bp_auth.get("/v2/login")
def v2_login():
    # Tolérant : sélectionne les colonnes existantes
    cols = ["id", "slug"]
    if table_has_column("users", "display_name"):
        cols.append("display_name")
    if table_has_column("users", "is_active"):
        cols.append("is_active")

    sql = f"SELECT {', '.join(cols)} FROM users ORDER BY slug ASC"
    users = fetch_all(sql, ())

    return render_template(
        "v2/login.html",
        users=users,
        active_user_id=session.get("user_id"),
        is_admin=_is_admin_session(),
    )


@bp_auth.post("/v2/login")
def v2_login_post():
    action = (request.form.get("action") or "select").strip()

    if action == "select":
        user_id = int(request.form.get("user_id") or 0)
        row = fetch_one("SELECT id, slug FROM users WHERE id=?", (user_id,))
        if not row:
            flash("Utilisateur introuvable.", "error")
            return redirect(url_for("v2_login"))

        # check actif (si colonne existe)
        if not is_user_active(int(row["id"])):
            flash("Utilisateur inactif.", "error")
            return redirect(url_for("v2_login"))

        set_current_user(int(row["id"]), row["slug"])
        touch_last_login(int(row["id"]))
        return redirect(url_for("v2_user_home"))

    if action == "create":
        slug = (request.form.get("slug") or "").strip() or DEFAULT_USER_SLUG
        display_name = (request.form.get("display_name") or "").strip()

        if not slug:
            flash("Slug requis.", "error")
            return redirect(url_for("v2_login"))

        exists = fetch_one("SELECT id FROM users WHERE slug=?", (slug,))
        if exists:
            flash("Slug déjà utilisé.", "error")
            return redirect(url_for("v2_login"))

        email = f"{slug}@local"
        if not display_name:
            display_name = slug

        # INSERT tolérant au schéma
        cols = []
        vals = []
        if table_has_column("users", "email"):
            cols.append("email"); vals.append(email)
        cols.append("slug"); vals.append(slug)

        if table_has_column("users", "display_name"):
            cols.append("display_name"); vals.append(display_name)

        if table_has_column("users", "is_active"):
            cols.append("is_active"); vals.append(1)

        # created_at: si colonne existe, on laisse SQLite remplir avec datetime('now')
        if table_has_column("users", "created_at"):
            # on injecte datetime('now') en SQL (pas un param)
            col_sql = ", ".join(cols + ["created_at"])
            q_sql = ", ".join(["?"] * len(vals) + ["datetime('now')"])
            execute(f"INSERT INTO users ({col_sql}) VALUES ({q_sql})", tuple(vals))
        else:
            col_sql = ", ".join(cols)
            q_sql = ", ".join(["?"] * len(vals))
            execute(f"INSERT INTO users ({col_sql}) VALUES ({q_sql})", tuple(vals))

        row = fetch_one("SELECT id, slug FROM users WHERE slug=?", (slug,))
        if not row:
            flash("Création user échouée.", "error")
            return redirect(url_for("v2_login"))

        set_current_user(int(row["id"]), row["slug"])
        touch_last_login(int(row["id"]))
        return redirect(url_for("v2_user_home"))

    flash("Action inconnue.", "error")
    return redirect(url_for("v2_login"))


@bp_auth.get("/v2/logout")
def v2_logout():
    clear_current_user()
    return redirect(url_for("v2_home"))
