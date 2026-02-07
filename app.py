# FICHIER : app.py
# EMPLACEMENT : /Users/mat/Desktop/latin_site_v2/app.py

from __future__ import annotations

import os
from flask import Flask

from scripts.web.db import init_db_app, DB_PATH
from scripts.web.routes.auth_routes import bp_auth
from scripts.web.routes.library_routes import bp_library
from scripts.web.routes.study_routes import bp_study
from scripts.web.routes.cards_routes import bp_cards
from scripts.web.routes.user_routes import bp_user
from scripts.web.routes.launch_routes import bp_launch
from scripts.web.routes.admin_routes import bp_admin
from scripts.web.auth import DEFAULT_USER_SLUG


def create_app() -> Flask:
    app = Flask(__name__)
    app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-secret-key-CHANGE-ME")
    init_db_app(app)

    # ------------------------------------------------------------
    # Blueprints (routes canoniques)
    # ------------------------------------------------------------
    app.register_blueprint(bp_auth)
    app.register_blueprint(bp_library)
    app.register_blueprint(bp_study)
    app.register_blueprint(bp_cards)
    app.register_blueprint(bp_user)
    app.register_blueprint(bp_launch)
    app.register_blueprint(bp_admin)

    # ------------------------------------------------------------
    # Endpoint aliases (compat templates historiques)
    # IMPORTANT :
    #  - Les templates utilisent url_for("v2_*") (endpoints globaux).
    #  - On force ces endpoints à pointer vers LES BONS blueprints.
    # ------------------------------------------------------------

    # --- HOME
    @app.get("/v2", endpoint="v2_home")
    def _alias_v2_home():
        # HOME = bp_library.v2_home (pas bp_user)
        return app.view_functions["bp_library.v2_home"]()

    # --- USER HUB (CRITIQUE : c'est ici que ton resume_* disparaissait)
    @app.get("/v2/user", endpoint="v2_user_home")
    def _alias_v2_user_home():
        # USER = bp_user.v2_user_home (celui qui calcule resume_*)
        return app.view_functions["bp_user.v2_user_home"]()

    @app.get("/v2/bibliotheque", endpoint="v2_bibliotheque")
    def _alias_v2_bibliotheque():
        return app.view_functions["bp_user.v2_bibliotheque"]()

    # --- LAUNCH (A + B)
    @app.get("/v2/launch", endpoint="v2_launch")
    def _alias_v2_launch():
        return app.view_functions["bp_launch.v2_launch"]()

    @app.get("/v2/resume", endpoint="v2_resume")
    def _alias_v2_resume():
        return app.view_functions["bp_launch.v2_resume"]()

    @app.get("/v2/next/<int:phrase_id>", endpoint="v2_next")
    def _alias_v2_next(phrase_id: int):
        return app.view_functions["bp_launch.v2_next"](phrase_id=phrase_id)

    # --- LIBRARY (choisis tes auteurs)
    @app.get("/v2/library", endpoint="v2_library")
    def _alias_v2_library():
        return app.view_functions["bp_library.v2_library"]()

    @app.get("/v2/authors", endpoint="v2_authors")
    def _alias_v2_authors():
        return app.view_functions["bp_library.v2_authors"]()

    @app.post("/v2/library/authors/<int:author_id>/toggle", endpoint="v2_toggle_author")
    def _alias_v2_toggle_author(author_id: int):
        return app.view_functions["bp_library.v2_toggle_author"](author_id=author_id)

    @app.get("/v2/works/<int:author_id>", endpoint="v2_works")
    def _alias_v2_works(author_id: int):
        return app.view_functions["bp_library.v2_works"](author_id=author_id)

    @app.get("/v2/parts/<int:work_id>", endpoint="v2_parts")
    def _alias_v2_parts(work_id: int):
        return app.view_functions["bp_library.v2_parts"](work_id=work_id)

    @app.get("/v2/paragraphs/<int:part_id>", endpoint="v2_paragraphs")
    def _alias_v2_paragraphs(part_id: int):
        return app.view_functions["bp_library.v2_paragraphs"](part_id=part_id)

    @app.get("/v2/phrases/<int:paragraph_id>", endpoint="v2_phrases")
    def _alias_v2_phrases(paragraph_id: int):
        return app.view_functions["bp_library.v2_phrases"](paragraph_id=paragraph_id)

    # --- AUTH
    @app.get("/v2/login", endpoint="v2_login")
    def _alias_v2_login():
        return app.view_functions["bp_auth.v2_login"]()

    @app.post("/v2/login", endpoint="v2_login_post")
    def _alias_v2_login_post():
        return app.view_functions["bp_auth.v2_login_post"]()

    @app.get("/v2/logout", endpoint="v2_logout")
    def _alias_v2_logout():
        return app.view_functions["bp_auth.v2_logout"]()

    # --- STUDY
    @app.get("/v2/study/<int:phrase_id>", endpoint="v2_study")
    def _alias_v2_study(phrase_id: int):
        return app.view_functions["bp_study.v2_study"](phrase_id=phrase_id)

    @app.post("/v2/study/<int:phrase_id>/reset_work", endpoint="v2_reset_work")
    def _alias_v2_reset_work(phrase_id: int):
        return app.view_functions["bp_study.v2_reset_work"](phrase_id=phrase_id)

    @app.post("/v2/study/<int:phrase_id>/token/<int:token_id>/save", endpoint="v2_save_token")
    def _alias_v2_save_token(phrase_id: int, token_id: int):
        return app.view_functions["bp_study.v2_save_token"](phrase_id=phrase_id, token_id=token_id)

    @app.post("/v2/study/<int:phrase_id>/fill_tokens", endpoint="v2_fill_tokens")
    def _alias_v2_fill_tokens(phrase_id: int):
        return app.view_functions["bp_study.v2_fill_tokens"](phrase_id=phrase_id)

    # --- CARDS
    @app.get("/v2/cards", endpoint="v2_cards")
    def _alias_v2_cards():
        return app.view_functions["bp_cards.v2_cards"]()

    @app.get("/v2/review", endpoint="v2_review")
    def _alias_v2_review():
        return app.view_functions["bp_cards.v2_review"]()

    @app.post("/v2/review/rate", endpoint="v2_review_rate")
    def _alias_v2_review_rate():
        return app.view_functions["bp_cards.v2_review_rate"]()

    return app


app = create_app()

if __name__ == "__main__":
    print("--------------------------------------------------")
    print("Latin Site V4.1.x — pack minimal A/B/C (scripts/web)")
    print(f"DB_PATH = {DB_PATH}")
    print(f"DEFAULT_USER_SLUG = {DEFAULT_USER_SLUG}")
    print("HOME:   /v2")
    print("USER:   /v2/user")
    print("LAUNCH: /v2/launch  |  RESUME: /v2/resume  |  NEXT: /v2/next/<id>")
    print("LIB:    /v2/library")
    print("STUDY:  /v2/study/<id>")
    print("CARDS:  /v2/cards   |  REVIEW: /v2/review")
    print("--------------------------------------------------")
    app.run(host="127.0.0.1", port=8000, debug=True)
