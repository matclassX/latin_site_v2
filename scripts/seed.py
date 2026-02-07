# /Users/mat/Desktop/latin_site_v2/scripts/seed.py
# Usage:
#   (venv) python scripts/seed.py
#   (venv) python -m scripts.seed
#
# DB:
#   /Users/mat/Desktop/latin_site_v2/instance/latin.db
#
# Rôle:
# - Seed AMONT (authors/works/parts/paragraphs/phrases)
# - Seed TOKENS (token_n_src + token_n_reord + marker7) à partir de phrases.content
# - (V4.1.2) Optionnel: indexe des LEXEMES depuis grammatical_reference si la table est remplie
#   + initialise user_lexeme_state (seen_count/last_seen_at) pour l’utilisateur seed.
#
# Principes:
# - Ce seed NE crée PAS le schéma : il exige que scripts/schema.sql ait été appliqué.
# - 1 ligne = 1 phrase ; on FORCE un '.' final.
# - token_n_src = ordre texte stable (tokenisation V1-A)
# - token_n_reord = ordre pédagogique (tri stable par marker7)
# - marker7 initial = '' (vide) sauf conservation best-effort si tokens déjà présents.
#
# NOTE:
# - grammatical_reference / grammatical_analysis / user_phrase_progress / cards / user_cards / reviews
#   ne sont pas modifiées ici (SRS = backend).
# - V4.1 clean : GA ne contient PAS audio_url/image_url/extra_json (contenu ≠ utilisateur).

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

# Imports legacy (si tu veux réutiliser tokenize_tools ailleurs) — non utilisés ici
# from scripts.tokenize_tools import tokenize_phrase, normalize_token


DB_PATH = Path("/Users/mat/Desktop/latin_site_v2/instance/latin.db")

# ----------------------------
# DATA (Phaedrus — prototype)
# ----------------------------
AUTHOR_SLUG = "phaedrus"
AUTHOR_NAME = "Phaedrus"

WORK_SLUG = "fables"
WORK_TITLE = "Fables"

BOOKS = [
    ("l1", "Livre 1", 1),
    ("l2", "Livre 2", 2),
    ("l3", "Livre 3", 3),
    ("l4", "Livre 4", 4),
    ("l5", "Livre 5", 5),
]

FABLE_SLUG = "fable-01-lupus-agnus"
FABLE_TITLE = "II.fable-01-lupus-agnus"
FABLE_N = 1

# ✅ Canon décidé: default@local
DEFAULT_USER_EMAIL = "default@local"
DEFAULT_USER_SLUG = "default"
DEFAULT_USER_DISPLAY_NAME = "User"

# Option A (recommandé): texte canonique en .txt (1 ligne = 1 phrase)
CORPUS_TXT = Path(
    "/Users/mat/Desktop/latin_site_v2/corpus/latin/phaedrus/fables/l1/fable-01-lupus-agnus.txt"
)

# Fallback si le corpus txt n'existe pas (évite NameError)
VERSES: list[str] = [
    "Ad rivum eundem lupus et agnus venerant, siti compulsi.",
    "Superior stabat lupus, longeque inferior agnus.",
]

# ----------------------------
# Marker7 (7 options + vide)
# ----------------------------
MARKER7 = (
    "nominatif",
    "vocatif",
    "accusatif",
    "génitif",
    "datif",
    "ablatif",
    "verbes",
)
MARKER7_SET = set(["", *MARKER7])

MARKER7_RANK = {
    "nominatif": 1,
    "vocatif": 2,
    "accusatif": 3,
    "génitif": 4,
    "datif": 5,
    "ablatif": 6,
    "verbes": 7,
    "": 99,  # non assigné
}

# ----------------------------
# Tokenisation canonique (V1-A)
# - quotes = tokens dédiés
# - ponctuation = tokens dédiés
# - enclitiques NON splittées
# ----------------------------
_PUNCT = set([",", ".", ";", ":", "?", "!", "(", ")", "[", "]", "{", "}", "…"])
_QUOTE = "'"

_QUOTE_EQUIV = {
    "’": "'",  # apostrophe typographique
    "“": "'", "”": "'",  # guillemets anglais
    "«": "'", "»": "'",  # guillemets français
    '"': "'",            # guillemet double
}

FINAL_ANY_PUNCT_RE = re.compile(r"""([.?!,;:]+)(["'’”»)\]]*)\s*$""", re.UNICODE)


def normalize_line_tokenizer(s: str) -> str:
    """
    Normalisation minimale pour stabiliser la tokenisation.
    - tabs -> espace
    - espaces multiples -> 1 espace
    - trim
    - guillemets typographiques -> quote ASCII '
    """
    if s is None:
        return ""
    s = s.replace("\t", " ").strip()
    for k, v in _QUOTE_EQUIV.items():
        s = s.replace(k, v)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def tokenize(text: str) -> list[str]:
    """
    Contrat V1-A:
    - séparation par espaces
    - ponctuation = token dédié
    - quote (') = token dédié
    - le reste = token WORD (inclut lettres/chiffres/diacritiques/tirets internes)
    """
    s = normalize_line_tokenizer(text or "")
    out: list[str] = []
    buf: list[str] = []

    def flush():
        nonlocal buf
        if buf:
            out.append("".join(buf))
            buf = []

    for ch in s:
        if ch == " ":
            flush()
            continue
        if ch == _QUOTE:
            flush()
            out.append(_QUOTE)
            continue
        if ch in _PUNCT:
            flush()
            out.append(ch)
            continue
        buf.append(ch)

    flush()
    return out


def force_final_dot(line: str) -> str:
    """
    Exigence: chaque fin de ligne doit être un point '.' (même si finit par ? ! , ; :)
    + normalise quotes/espaces de façon stable.
    """
    s = normalize_line_tokenizer((line or "").strip())
    if not s:
        return s

    m = FINAL_ANY_PUNCT_RE.search(s)
    if m:
        tail = m.group(2) or ""
        s = s[: m.start(1)] + "." + tail
    else:
        s = s + "."

    s = re.sub(r"\s+", " ", s).strip()
    return s


def build_phrases(lines: Iterable[str]) -> list[str]:
    out: list[str] = []
    for raw in lines:
        s = (raw or "").strip()
        if not s:
            continue
        out.append(force_final_dot(s))
    return out


def read_lines_from_corpus_or_fallback() -> list[str]:
    """
    Option A:
    - si CORPUS_TXT existe, on lit le .txt (1 ligne = 1 phrase)
    - sinon on utilise VERSES (fallback)
    """
    if CORPUS_TXT.exists():
        raw_lines = CORPUS_TXT.read_text(encoding="utf-8").splitlines()
        return [ln for ln in raw_lines if normalize_line_tokenizer(ln)]
    return VERSES[:]


@dataclass
class TokenRow:
    token_n_src: int
    token_n_reord: int
    mot: str
    marker7: str


def compute_reorder(rows: list[TokenRow]) -> list[TokenRow]:
    """
    Réordonnancement stable:
    - tri par marker7 rank, puis token_n_src
    - on assigne token_n_reord = 1..N dans cet ordre
    """
    rows_sorted = sorted(rows, key=lambda r: (MARKER7_RANK.get(r.marker7, 99), r.token_n_src))
    for i, r in enumerate(rows_sorted, start=1):
        r.token_n_reord = i
    return rows_sorted


# ----------------------------
# DB helpers
# ----------------------------
def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON;")
    con.execute("PRAGMA busy_timeout=30000;")
    return con


def table_exists(con: sqlite3.Connection, name: str) -> bool:
    row = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (name,),
    ).fetchone()
    return row is not None


def require_tables(con: sqlite3.Connection, tables: list[str]) -> None:
    missing = [t for t in tables if not table_exists(con, t)]
    if missing:
        raise RuntimeError(
            "Schéma manquant. Tables absentes: "
            + ", ".join(missing)
            + "\nAppliquez d'abord: sqlite3 instance/latin.db < scripts/schema.sql"
        )


def select_id(con: sqlite3.Connection, sql: str, params: tuple) -> int:
    row = con.execute(sql, params).fetchone()
    if not row:
        raise RuntimeError("Impossible de récupérer l'id.")
    return int(row["id"])


# ----------------------------
# Upserts AMONT + USER
# ----------------------------
def upsert_user(con: sqlite3.Connection, slug: str, display_name: str, email: str) -> int:
    """
    Upsert robuste sur contrainte UNIQUE(email) et UNIQUE(slug).

    Canon "user-first" ici:
    - le slug est l'identité stable: si slug existe, on stabilise email+display_name.
    - sinon si email existe, on stabilise slug+display_name.
    - sinon insert.

    (NB: users.password_hash a DEFAULT '', donc pas besoin de le fournir ici.)
    """
    slug = (slug or "").strip()
    email = (email or "").strip()
    display_name = (display_name or "User").strip() or "User"

    if not email:
        raise ValueError("upsert_user: email vide")
    if not slug:
        raise ValueError("upsert_user: slug vide")

    # 1) slug existe déjà -> update email + display_name
    row = con.execute("SELECT id FROM users WHERE slug=?", (slug,)).fetchone()
    if row:
        con.execute(
            """
            UPDATE users
            SET email = ?, display_name = ?
            WHERE slug = ?
            """,
            (email, display_name, slug),
        )
        return int(row["id"])

    # 2) email existe déjà -> update slug + display_name
    row = con.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
    if row:
        con.execute(
            """
            UPDATE users
            SET slug = ?, display_name = ?
            WHERE email = ?
            """,
            (slug, display_name, email),
        )
        return int(row["id"])

    # 3) insert
    con.execute(
        "INSERT INTO users(email, slug, display_name) VALUES(?, ?, ?)",
        (email, slug, display_name),
    )
    return select_id(con, "SELECT id FROM users WHERE email=?", (email,))


def upsert_author(con: sqlite3.Connection, slug: str, name: str) -> int:
    con.execute(
        """
        INSERT INTO authors(slug, name)
        VALUES(?, ?)
        ON CONFLICT(slug) DO UPDATE SET name=excluded.name
        """,
        (slug, name),
    )
    return select_id(con, "SELECT id FROM authors WHERE slug=?", (slug,))


def upsert_work(con: sqlite3.Connection, author_id: int, slug: str, title: str) -> int:
    con.execute(
        """
        INSERT INTO works(author_id, slug, title, meta_json)
        VALUES(?, ?, ?, ?)
        ON CONFLICT(author_id, slug) DO UPDATE SET
          title=excluded.title,
          meta_json=excluded.meta_json
        """,
        (author_id, slug, title, ""),
    )
    return select_id(con, "SELECT id FROM works WHERE author_id=? AND slug=?", (author_id, slug))


def upsert_part(con: sqlite3.Connection, work_id: int, slug: str, title: str, n: int | None) -> int:
    con.execute(
        """
        INSERT INTO parts(work_id, slug, title, n)
        VALUES(?, ?, ?, ?)
        ON CONFLICT(work_id, slug) DO UPDATE SET
          title=excluded.title,
          n=excluded.n
        """,
        (work_id, slug, title, n),
    )
    return select_id(con, "SELECT id FROM parts WHERE work_id=? AND slug=?", (work_id, slug))


def upsert_paragraph(
    con: sqlite3.Connection,
    part_id: int,
    slug: str,
    title: str,
    n: int | None,
    note: str | None = None,
) -> int:
    con.execute(
        """
        INSERT INTO paragraphs(part_id, slug, title, n, note)
        VALUES(?, ?, ?, ?, ?)
        ON CONFLICT(part_id, slug) DO UPDATE SET
          title=excluded.title,
          n=excluded.n,
          note=excluded.note
        """,
        (part_id, slug, title, n, note),
    )
    return select_id(con, "SELECT id FROM paragraphs WHERE part_id=? AND slug=?", (part_id, slug))


def ensure_user_author_selected(con: sqlite3.Connection, user_id: int, author_id: int) -> None:
    con.execute(
        """
        INSERT INTO user_library_authors(user_id, author_id)
        VALUES(?, ?)
        ON CONFLICT(user_id, author_id) DO NOTHING
        """,
        (user_id, author_id),
    )


# ----------------------------
# Lexemes (V4.1.2)
# ----------------------------
def normalize_lemme(s: str) -> str:
    s = (s or "").strip().lower()
    s = re.sub(r"\s+", " ", s)
    return s


def upsert_lexeme(
    con: sqlite3.Connection,
    lang: str,
    lemme: str,
    categorie: str,
    sens_ref: str = "",
    gloss: str = "",
) -> int:
    lemme = (lemme or "").strip()
    categorie = (categorie or "").strip()
    if not lemme:
        raise ValueError("upsert_lexeme: lemme vide")

    lemme_norm = normalize_lemme(lemme)

    con.execute(
        """
        INSERT INTO lexemes(lang, lemme, lemme_norm, categorie, sens_ref, gloss, tags_json, meta_json)
        VALUES(?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(lang, lemme_norm, categorie) DO UPDATE SET
          lemme=excluded.lemme,
          sens_ref=CASE
            WHEN excluded.sens_ref<>'' THEN excluded.sens_ref
            ELSE lexemes.sens_ref
          END,
          gloss=CASE
            WHEN excluded.gloss<>'' THEN excluded.gloss
            ELSE lexemes.gloss
          END,
          updated_at=datetime('now')
        """,
        (lang, lemme, lemme_norm, categorie, sens_ref or "", gloss or "", "", ""),
    )
    return select_id(
        con,
        "SELECT id FROM lexemes WHERE lang=? AND lemme_norm=? AND categorie=?",
        (lang, lemme_norm, categorie),
    )


def touch_user_lexeme_state(con: sqlite3.Connection, user_id: int, lexeme_id: int) -> None:
    con.execute(
        """
        INSERT INTO user_lexeme_state(user_id, lexeme_id, seen_count, last_seen_at)
        VALUES(?, ?, 1, datetime('now'))
        ON CONFLICT(user_id, lexeme_id) DO UPDATE SET
          seen_count = user_lexeme_state.seen_count + 1,
          last_seen_at = datetime('now'),
          updated_at = datetime('now')
        """,
        (user_id, lexeme_id),
    )


def maybe_seed_lexemes_from_gr(con: sqlite3.Connection, user_id: int, paragraph_id: int) -> int:
    if not table_exists(con, "grammatical_reference") or not table_exists(con, "lexemes"):
        return 0

    rows = con.execute(
        """
        SELECT gr.lemme, gr.categorie, gr.sens_ref
        FROM grammatical_reference gr
        JOIN phrases ph ON ph.id = gr.phrase_id
        WHERE ph.paragraph_id = ?
          AND gr.lemme <> ''
        """,
        (paragraph_id,),
    ).fetchall()

    touched = 0
    for r in rows:
        lemme = str(r["lemme"] or "").strip()
        categorie = str(r["categorie"] or "").strip()
        sens_ref = str(r["sens_ref"] or "").strip()
        if not lemme:
            continue
        lexeme_id = upsert_lexeme(con, "la", lemme, categorie, sens_ref=sens_ref, gloss="")
        touch_user_lexeme_state(con, user_id, lexeme_id)
        touched += 1

    return touched


# ----------------------------
# Sync phrases + tokens
# ----------------------------
def sync_phrases(con: sqlite3.Connection, paragraph_id: int, lines: list[str]) -> list[int]:
    wanted = build_phrases(lines)

    existing = con.execute(
        "SELECT id, n, content FROM phrases WHERE paragraph_id=? ORDER BY n",
        (paragraph_id,),
    ).fetchall()
    by_n = {int(r["n"]): (int(r["id"]), str(r["content"])) for r in existing}

    phrase_ids: list[int] = []
    for n, content in enumerate(wanted, start=1):
        if n in by_n:
            pid, old = by_n[n]
            if old != content:
                con.execute("UPDATE phrases SET content=?, meta_json=? WHERE id=?", (content, "", pid))
            phrase_ids.append(pid)
        else:
            con.execute(
                "INSERT INTO phrases(paragraph_id, n, content, meta_json) VALUES(?, ?, ?, ?)",
                (paragraph_id, n, content, ""),
            )
            pid = select_id(con, "SELECT id FROM phrases WHERE paragraph_id=? AND n=?", (paragraph_id, n))
            phrase_ids.append(pid)

    max_n = len(wanted)
    extras = [int(r["id"]) for r in existing if int(r["n"]) > max_n]
    if extras:
        con.executemany("DELETE FROM phrases WHERE id=?", [(pid,) for pid in extras])

    return phrase_ids


def rebuild_tokens_for_phrase(con: sqlite3.Connection, phrase_id: int, content: str) -> None:
    """
    Reconstruit tokens pour phrase_id depuis content (tokenisation V1-A).
    Conserve marker7 best-effort si token au même token_n_src a même mot.
    """
    toks = tokenize(content)

    old = con.execute(
        "SELECT token_n_src, mot, marker7 FROM tokens WHERE phrase_id=? ORDER BY token_n_src",
        (phrase_id,),
    ).fetchall()
    old_map: dict[int, tuple[str, str]] = {}
    for r in old:
        old_map[int(r["token_n_src"])] = (str(r["mot"]), str(r["marker7"] or ""))

    rows: list[TokenRow] = []
    for i, tok in enumerate(toks, start=1):
        marker7 = ""
        if i in old_map:
            old_mot, old_mk = old_map[i]
            if old_mot == tok and old_mk in MARKER7_SET:
                marker7 = old_mk
        rows.append(TokenRow(token_n_src=i, token_n_reord=0, mot=tok, marker7=marker7))

    rows_reord = compute_reorder(rows)

    con.execute("DELETE FROM tokens WHERE phrase_id=?", (phrase_id,))
    con.executemany(
        "INSERT INTO tokens(phrase_id, token_n_src, token_n_reord, mot, marker7) VALUES(?, ?, ?, ?, ?)",
        [(phrase_id, r.token_n_src, r.token_n_reord, r.mot, r.marker7) for r in rows_reord],
    )


def rebuild_tokens(con: sqlite3.Connection, paragraph_id: int) -> None:
    phrases = con.execute(
        "SELECT id, content FROM phrases WHERE paragraph_id=? ORDER BY n",
        (paragraph_id,),
    ).fetchall()
    for p in phrases:
        rebuild_tokens_for_phrase(con, int(p["id"]), str(p["content"]))


# ----------------------------
# MAIN
# ----------------------------
def main() -> None:
    con = connect(DB_PATH)
    try:
        require_tables(
            con,
            [
                "authors",
                "works",
                "parts",
                "paragraphs",
                "phrases",
                "tokens",
                "users",
                "user_library_authors",
            ],
        )

        con.execute("BEGIN;")

        # user par défaut (utile pour GA/progress/memory et landing)
        user_id = upsert_user(con, DEFAULT_USER_SLUG, DEFAULT_USER_DISPLAY_NAME, DEFAULT_USER_EMAIL)

        author_id = upsert_author(con, AUTHOR_SLUG, AUTHOR_NAME)
        ensure_user_author_selected(con, user_id, author_id)

        work_id = upsert_work(con, author_id, WORK_SLUG, WORK_TITLE)

        part_ids: dict[str, int] = {}
        for slug, title, n in BOOKS:
            part_ids[slug] = upsert_part(con, work_id, slug, title, n)

        livre_id = part_ids["l1"]

        paragraph_id = upsert_paragraph(
            con,
            part_id=livre_id,
            slug=FABLE_SLUG,
            title=FABLE_TITLE,
            n=FABLE_N,
            note=None,
        )

        lines = read_lines_from_corpus_or_fallback()
        phrase_ids = sync_phrases(con, paragraph_id, lines)
        rebuild_tokens(con, paragraph_id)

        # (V4.1.2) Optionnel: si GR existe et est rempli, seed lexemes + user_lexeme_state
        lex_touched = 0
        if table_exists(con, "lexemes") and table_exists(con, "user_lexeme_state"):
            lex_touched = maybe_seed_lexemes_from_gr(con, user_id, paragraph_id)

        con.execute("COMMIT;")

        print("OK — seed terminé (users + bibliothèque + amont + phrases + tokens)")
        print(f"DB:           {DB_PATH}")
        print(
            f"user_id:      {user_id} "
            f"(email={DEFAULT_USER_EMAIL}, slug={DEFAULT_USER_SLUG}, name={DEFAULT_USER_DISPLAY_NAME})"
        )
        print(f"author_id:    {author_id} ({AUTHOR_NAME})")
        print(f"work_id:      {work_id} ({WORK_TITLE}, slug={WORK_SLUG})")
        print(f"part_id:      {livre_id} (slug=l1)")
        print(f"paragraph_id: {paragraph_id} ({FABLE_TITLE}, slug={FABLE_SLUG})")
        print(f"phrases:      {len(phrase_ids)}")
        if CORPUS_TXT.exists():
            print(f"corpus_txt:   {CORPUS_TXT}")
        else:
            print("corpus_txt:   (absent) fallback VERSES utilisé")
        if lex_touched:
            print(f"lexemes:      {lex_touched} (depuis grammatical_reference)")
        else:
            print("lexemes:      0 (GR absent/vide ou lexemes non activé)")

        print("NOTE: grammatical_reference / grammatical_analysis / progress / cards(SRS) non modifiées par ce seed.")

    except Exception:
        con.execute("ROLLBACK;")
        raise
    finally:
        con.close()


if __name__ == "__main__":
    main()
