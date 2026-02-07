#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
ref_tool.py — Outil CLI unique (export/import/sync/reset) aligné sur schema.sql (V4.1 clean)

Tables (V4.1):
- authors/works/parts/paragraphs/phrases/tokens
- users
- grammatical_reference (GR)
- grammatical_analysis  (GA)

Règles:
- tokens = vérité “texte”
- GR = vérité “référence” (canon)
- GA = travail utilisateur (miroir) indexé par user_id
- sens_ref = canon (GR)
- sens = champ de travail (GA) ; dans GR, sens est optionnel (note lexicale éventuelle)
- token_n_reord: si fourni dans CSV (>0), on respecte ; sinon calcul via marker7 + token_n_src

Commandes:
  export-skeleton  -> CSV depuis DB (tokens DB = vérité)
  import-reference -> CSV -> grammatical_reference (+ MAJ tokens marker7/reord)
  sync-analysis    -> copie GR -> GA (2 modes: canvas | overwrite) [user-scopé]
  reset-analysis   -> remet GA à inconnu/vide sur un paragraphe [user-scopé]

PATCHES IMPORTANTES:
- Import: vérifie cohérence CSV vs tokens (tokens = vérité texte)
  * strict: erreur si token_n_src absent ou mot != tokens.mot
  * non-strict: patch mot depuis DB et ignore les token_n_src inexistants
- Update tokens depuis GR: n’écrase pas token_n_reord=0 / marker7='' si GR est incomplet
- state NOT NULL dans GR/GA => jamais de NULL (toujours int, défaut 0)
"""

from __future__ import annotations

import argparse
import csv
import sqlite3
from pathlib import Path
from collections import defaultdict
from typing import Dict, List, Tuple, Any


MARKER7 = ("nominatif", "vocatif", "accusatif", "génitif", "datif", "ablatif", "verbes")
MARKER7_SET = set(["", *MARKER7])
MARKER7_RANK = {
    "nominatif": 1,
    "vocatif": 2,
    "accusatif": 3,
    "génitif": 4,
    "datif": 5,
    "ablatif": 6,
    "verbes": 7,
    "": 99,
}


# =========================
# CSV — formats
# =========================

CSV_FIELDS_FULL = [
    "work_slug", "part_slug", "paragraph_slug", "phrase_n",
    "token_n_src", "token_n_reord",
    "mot", "lemme", "sens", "sens_ref", "categorie", "marker7",
    "cas", "nombre", "genre", "degre",
    "mode", "temps", "voix", "personne", "verbe_nombre",
    "pronom_type", "pronom_personne", "pronom_nombre", "pronom_genre",
    "participe_type", "participe_temps", "participe_voix",
    "notes", "role_lat", "state",
]

CSV_FIELDS_MIN = [
    "work_slug", "part_slug", "paragraph_slug", "phrase_n",
    "token_n_src", "token_n_reord",
    "mot", "lemme", "sens_ref", "categorie", "marker7",
    "notes", "role_lat", "state",
]

GR_COLS = [
    "token_n_src", "token_n_reord", "mot", "lemme", "sens", "sens_ref", "categorie", "marker7",
    "cas", "nombre", "genre", "degre",
    "mode", "temps", "voix", "personne", "verbe_nombre",
    "pronom_type", "pronom_personne", "pronom_nombre", "pronom_genre",
    "participe_type", "participe_temps", "participe_voix",
    "notes", "role_lat", "state",
]


# =========================
# Helpers
# =========================

def connect(db_path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON;")
    con.execute("PRAGMA busy_timeout=30000;")
    return con


def norm_int(v: Any, default: int = 0) -> int:
    try:
        if v is None:
            return default
        s = str(v).strip()
        if s == "":
            return default
        return int(s)
    except Exception:
        return default


def norm_text(v: Any) -> str:
    if v is None:
        return ""
    return str(v).strip()


def is_blank_separator_row(r: dict) -> bool:
    """
    Autorise des lignes vides séparatrices dans le CSV.
    On les détecte par "routing vide" + token/mot vides.
    """
    if norm_text(r.get("work_slug")) != "":
        return False
    if norm_text(r.get("part_slug")) != "":
        return False
    if norm_text(r.get("paragraph_slug")) != "":
        return False
    if norm_text(r.get("phrase_n")) != "":
        return False
    return (norm_text(r.get("token_n_src")) == "" and norm_text(r.get("mot")) == "")


def require_tables(con: sqlite3.Connection) -> None:
    required = [
        "works", "parts", "paragraphs", "phrases", "tokens",
        "users",
        "grammatical_reference", "grammatical_analysis",
    ]
    missing = []
    for t in required:
        row = con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            (t,),
        ).fetchone()
        if row is None:
            missing.append(t)

    if missing:
        raise RuntimeError(
            "Schéma manquant. Tables absentes: " + ", ".join(missing) +
            "\nAction: (re)créez la DB via:"
            "\n  python scripts/reset_db.py"
        )


def resolve_user_id(con: sqlite3.Connection, user_slug: str) -> int:
    row = con.execute("SELECT id FROM users WHERE slug=?", (user_slug,)).fetchone()
    if not row:
        raise RuntimeError(f"User introuvable: slug={user_slug!r}")
    return int(row["id"])


def resolve_paragraph_id(con: sqlite3.Connection, work_slug: str, part_slug: str, paragraph_slug: str) -> int:
    row = con.execute(
        """
        SELECT p.id AS paragraph_id
        FROM paragraphs p
        JOIN parts pr ON pr.id = p.part_id
        JOIN works w ON w.id = pr.work_id
        WHERE w.slug=? AND pr.slug=? AND p.slug=?
        """,
        (work_slug, part_slug, paragraph_slug),
    ).fetchone()
    if not row:
        raise RuntimeError(f"Paragraph introuvable: {work_slug}/{part_slug}/{paragraph_slug}")
    return int(row["paragraph_id"])


def resolve_phrase_id(con: sqlite3.Connection, paragraph_id: int, phrase_n: int) -> int:
    row = con.execute(
        "SELECT id FROM phrases WHERE paragraph_id=? AND n=?",
        (paragraph_id, phrase_n),
    ).fetchone()
    if not row:
        raise RuntimeError(f"Phrase introuvable: paragraph_id={paragraph_id} n={phrase_n}")
    return int(row["id"])


def phrase_ids_for_paragraph(con: sqlite3.Connection, paragraph_id: int) -> list[int]:
    rows = con.execute("SELECT id FROM phrases WHERE paragraph_id=? ORDER BY n", (paragraph_id,)).fetchall()
    return [int(r["id"]) for r in rows]


def tokens_for_phrase(con: sqlite3.Connection, phrase_id: int) -> list[sqlite3.Row]:
    return con.execute(
        "SELECT token_n_src, mot FROM tokens WHERE phrase_id=? ORDER BY token_n_src",
        (phrase_id,),
    ).fetchall()


def tokens_map_for_phrase(con: sqlite3.Connection, phrase_id: int) -> Dict[int, str]:
    rows = tokens_for_phrase(con, phrase_id)
    return {int(r["token_n_src"]): str(r["mot"]) for r in rows}


def compute_reord(rows: list[dict]) -> None:
    """
    Respecte token_n_reord si au moins un token_n_reord > 0 est fourni.
    Sinon calcule par (marker7_rank, token_n_src).
    """
    any_pos = any(norm_int(r.get("token_n_reord"), 0) > 0 for r in rows)
    if any_pos:
        return

    rows_sorted = sorted(
        rows,
        key=lambda r: (
            MARKER7_RANK.get(norm_text(r.get("marker7")), 99),
            norm_int(r.get("token_n_src"), 0),
        ),
    )
    for i, r in enumerate(rows_sorted, start=1):
        r["token_n_reord"] = str(i)


def delete_reference_for_paragraph(con: sqlite3.Connection, paragraph_id: int) -> None:
    ids = phrase_ids_for_paragraph(con, paragraph_id)
    if not ids:
        return
    con.execute(
        f"DELETE FROM grammatical_reference WHERE phrase_id IN ({','.join('?'*len(ids))})",
        ids,
    )


def delete_reference_for_phrase(con: sqlite3.Connection, phrase_id: int) -> None:
    con.execute("DELETE FROM grammatical_reference WHERE phrase_id=?", (phrase_id,))


def upsert_gr(con: sqlite3.Connection, phrase_id: int, r: dict) -> None:
    """
    Insert/Update d'une ligne GR.
    """
    sens_ref = norm_text(r.get("sens_ref"))
    sens = norm_text(r.get("sens"))

    # compat: si sens_ref vide mais sens rempli, on copie
    if sens_ref == "" and sens != "":
        sens_ref = sens

    vals = {
        "token_n_src": norm_int(r.get("token_n_src"), 0),
        "token_n_reord": norm_int(r.get("token_n_reord"), 0),
        "mot": norm_text(r.get("mot")),
        "lemme": norm_text(r.get("lemme")),
        "sens": sens,
        "sens_ref": sens_ref,
        "categorie": norm_text(r.get("categorie")) or "inconnu",
        "marker7": norm_text(r.get("marker7")),
        "cas": norm_text(r.get("cas")),
        "nombre": norm_text(r.get("nombre")),
        "genre": norm_text(r.get("genre")),
        "degre": norm_text(r.get("degre")),
        "mode": norm_text(r.get("mode")),
        "temps": norm_text(r.get("temps")),
        "voix": norm_text(r.get("voix")),
        "personne": norm_text(r.get("personne")),
        "verbe_nombre": norm_text(r.get("verbe_nombre")),
        "pronom_type": norm_text(r.get("pronom_type")),
        "pronom_personne": norm_text(r.get("pronom_personne")),
        "pronom_nombre": norm_text(r.get("pronom_nombre")),
        "pronom_genre": norm_text(r.get("pronom_genre")),
        "participe_type": norm_text(r.get("participe_type")),
        "participe_temps": norm_text(r.get("participe_temps")),
        "participe_voix": norm_text(r.get("participe_voix")),
        "notes": norm_text(r.get("notes")),
        "role_lat": norm_text(r.get("role_lat")),
        "state": norm_int(r.get("state"), 0),
    }

    cols = ["phrase_id"] + GR_COLS
    placeholders = ",".join(["?"] * len(cols))
    update_set = ",".join([f"{c}=excluded.{c}" for c in GR_COLS] + ["updated_at=datetime('now')"])

    con.execute(
        f"""
        INSERT INTO grammatical_reference({",".join(cols)})
        VALUES({placeholders})
        ON CONFLICT(phrase_id, token_n_src) DO UPDATE SET {update_set}
        """,
        [phrase_id] + [vals[c] for c in GR_COLS],
    )


def update_tokens_from_gr(con: sqlite3.Connection, phrase_id: int) -> None:
    """
    MAJ tokens depuis GR, mais sans dégrader tokens si GR est incomplet.
    - token_n_reord mis à jour que si >0
    - marker7 mis à jour que si non vide
    """
    gr_rows = con.execute(
        """
        SELECT token_n_src, token_n_reord, marker7
        FROM grammatical_reference
        WHERE phrase_id=?
        ORDER BY token_n_src
        """,
        (phrase_id,),
    ).fetchall()

    if not gr_rows:
        return

    reord_updates = []
    mk_updates = []
    for r in gr_rows:
        tns = int(r["token_n_src"])
        reord = int(r["token_n_reord"] or 0)
        mk = str(r["marker7"] or "")

        if reord > 0:
            reord_updates.append((reord, phrase_id, tns))
        if mk != "":
            mk_updates.append((mk, phrase_id, tns))

    if reord_updates:
        con.executemany(
            """
            UPDATE tokens
            SET token_n_reord=?
            WHERE phrase_id=? AND token_n_src=?
            """,
            reord_updates,
        )

    if mk_updates:
        con.executemany(
            """
            UPDATE tokens
            SET marker7=?
            WHERE phrase_id=? AND token_n_src=?
            """,
            mk_updates,
        )


def sync_ga_from_gr(con: sqlite3.Connection, user_id: int, phrase_ids: list[int], mode: str) -> None:
    if not phrase_ids:
        return

    ph_q = ",".join("?" * len(phrase_ids))

    if mode == "canvas":
        # Idempotent: on ne crée que ce qui manque (ON CONFLICT DO NOTHING)
        con.execute(
            f"""
            INSERT INTO grammatical_analysis(
              user_id,
              phrase_id,
              token_n_src, token_n_reord,
              mot, lemme, sens, sens_ref, categorie, marker7,
              cas, nombre, genre, degre,
              mode, temps, voix, personne, verbe_nombre,
              pronom_type, pronom_personne, pronom_nombre, pronom_genre,
              participe_type, participe_temps, participe_voix,
              notes, role_lat,
              state,
              updated_at
            )
            SELECT
              ?,
              gr.phrase_id,
              gr.token_n_src, gr.token_n_reord,
              gr.mot, '', '', gr.sens_ref, 'inconnu', gr.marker7,
              '', '', '', '',
              '', '', '', '', '',
              '', '', '', '',
              '', '', '',
              '', '',
              0,
              datetime('now')
            FROM grammatical_reference gr
            WHERE gr.phrase_id IN ({ph_q})
            ON CONFLICT(user_id, phrase_id, token_n_src) DO NOTHING
            """,
            [user_id, *phrase_ids],
        )
        return

    if mode == "overwrite":
        con.execute(
            f"""
            INSERT INTO grammatical_analysis(
              user_id,
              phrase_id,
              token_n_src, token_n_reord,
              mot, lemme, sens, sens_ref, categorie, marker7,
              cas, nombre, genre, degre,
              mode, temps, voix, personne, verbe_nombre,
              pronom_type, pronom_personne, pronom_nombre, pronom_genre,
              participe_type, participe_temps, participe_voix,
              notes, role_lat,
              state,
              updated_at
            )
            SELECT
              ?,
              gr.phrase_id,
              gr.token_n_src, gr.token_n_reord,
              gr.mot, '', '', gr.sens_ref, 'inconnu', gr.marker7,
              '', '', '', '',
              '', '', '', '', '',
              '', '', '', '',
              '', '', '',
              '', '',
              0,
              datetime('now')
            FROM grammatical_reference gr
            WHERE gr.phrase_id IN ({ph_q})
            ON CONFLICT(user_id, phrase_id, token_n_src) DO UPDATE SET
              token_n_reord=excluded.token_n_reord,
              mot=excluded.mot,
              lemme='',
              sens='',
              sens_ref=excluded.sens_ref,
              categorie='inconnu',
              marker7=excluded.marker7,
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
            """,
            [user_id, *phrase_ids],
        )
        return

    raise ValueError(f"Mode inconnu: {mode}")


def reset_ga_for_paragraph(con: sqlite3.Connection, user_id: int, paragraph_id: int) -> None:
    ids = phrase_ids_for_paragraph(con, paragraph_id)
    if not ids:
        return
    con.execute(
        f"""
        UPDATE grammatical_analysis
        SET
          token_n_reord=0,
          lemme='',
          sens='',
          sens_ref='',
          categorie='inconnu',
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
        WHERE user_id=?
          AND phrase_id IN ({",".join("?"*len(ids))})
        """,
        [user_id, *ids],
    )


def validate_and_patch_rows_against_tokens(
    con: sqlite3.Connection,
    phrase_id: int,
    rlist: List[dict],
    strict: bool
) -> List[dict]:
    """
    tokens = vérité texte.
    - strict: exige token_n_src ∈ tokens et mot CSV == tokens.mot
    - non-strict: ignore lignes dont token_n_src absent ; remplace mot par tokens.mot si différent
    """
    tmap = tokens_map_for_phrase(con, phrase_id)
    if not tmap:
        raise RuntimeError(
            f"Aucun token en DB pour phrase_id={phrase_id}. "
            f"(seed/fill_tokens manquant?)"
        )

    out: List[dict] = []
    for rr in rlist:
        tns = norm_int(rr.get("token_n_src"), 0)
        if tns <= 0:
            if strict:
                raise RuntimeError(
                    f"token_n_src invalide (>=1): phrase_id={phrase_id} token_n_src={rr.get('token_n_src')!r}"
                )
            continue

        if tns not in tmap:
            if strict:
                raise RuntimeError(f"token_n_src absent dans tokens: phrase_id={phrase_id} token_n_src={tns}")
            continue

        db_mot = tmap[tns]
        csv_mot = norm_text(rr.get("mot"))
        if csv_mot != db_mot:
            if strict:
                raise RuntimeError(
                    f"Mot CSV != tokens.mot (tokens=vérité) : phrase_id={phrase_id} token_n_src={tns} "
                    f"csv={csv_mot!r} db={db_mot!r}"
                )
            rr = dict(rr)
            rr["mot"] = db_mot

        out.append(rr)

    return out


# =========================
# Commands
# =========================

def cmd_export_skeleton(args) -> None:
    con = connect(Path(args.db))
    require_tables(con)
    try:
        paragraph_id = resolve_paragraph_id(con, args.work, args.part, args.paragraph)
        phrase_rows = con.execute(
            "SELECT id, n FROM phrases WHERE paragraph_id=? ORDER BY n",
            (paragraph_id,),
        ).fetchall()

        out_path = Path(args.out)
        fields = CSV_FIELDS_MIN if args.format == "min" else CSV_FIELDS_FULL

        with out_path.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields, delimiter=";")
            w.writeheader()

            for ph in phrase_rows:
                phrase_id = int(ph["id"])
                phrase_n = int(ph["n"])
                toks = tokens_for_phrase(con, phrase_id)

                for t in toks:
                    row = {k: "" for k in fields}
                    row.update({
                        "work_slug": args.work,
                        "part_slug": args.part,
                        "paragraph_slug": args.paragraph,
                        "phrase_n": str(phrase_n),
                        "token_n_src": str(int(t["token_n_src"])),
                        "token_n_reord": "0",
                        "mot": str(t["mot"]),
                        "lemme": "",
                        "categorie": "inconnu",
                        "marker7": "",
                        "notes": "",
                        "role_lat": "",
                        "state": "0",
                    })
                    if "sens" in fields:
                        row["sens"] = ""
                    if "sens_ref" in fields:
                        row["sens_ref"] = ""
                    w.writerow(row)

        print(f"OK export-skeleton -> {out_path}")
    finally:
        con.close()


def cmd_import_reference(args) -> None:
    con = connect(Path(args.db))
    require_tables(con)

    csv_path = Path(args.csv)
    if not csv_path.exists():
        raise FileNotFoundError(f"CSV introuvable: {csv_path}")

    # --- read CSV ---
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        header = [h.strip() for h in (reader.fieldnames or [])]

        must_cols = ["work_slug", "part_slug", "paragraph_slug", "phrase_n", "token_n_src", "mot"]
        for must in must_cols:
            if must not in header:
                raise RuntimeError(f"CSV invalide: colonne obligatoire manquante: {must}")

        rows: list[dict] = []
        for line_no, raw in enumerate(reader, start=2):
            # détecte des colonnes en trop (souvent ';' non échappé)
            if None in raw and raw[None]:
                extra = raw[None]
                if args.strict:
                    raise RuntimeError(
                        f"CSV invalide (trop de colonnes) ligne {line_no}: "
                        f"{len(extra)} champ(s) en trop -> {extra!r}\n"
                        f"Cause typique: un ';' non échappé dans un champ."
                    )
                raw = dict(raw)
                raw.pop(None, None)

            r = {}
            for k, v in raw.items():
                if k is None:
                    continue
                kk = k.strip()
                r[kk] = (v.strip() if isinstance(v, str) else v)

            if is_blank_separator_row(r):
                continue
            if norm_text(r.get("token_n_src")) == "" and norm_text(r.get("mot")) == "":
                continue

            rows.append(r)

    if not rows:
        print("Aucune ligne CSV (hors séparateurs).")
        return

    # --- group by paragraph+phrase_n ---
    groups: dict[tuple[str, str, str, int], list[dict]] = defaultdict(list)
    for r in rows:
        key = (
            norm_text(r.get("work_slug")),
            norm_text(r.get("part_slug")),
            norm_text(r.get("paragraph_slug")),
            norm_int(r.get("phrase_n"), 0),
        )
        groups[key].append(r)

    try:
        con.execute("BEGIN;")

        if args.replace_paragraph:
            seen_paragraphs = sorted({(w, p, par) for (w, p, par, _n) in groups.keys()})
            for (w, p, par) in seen_paragraphs:
                paragraph_id = resolve_paragraph_id(con, w, p, par)
                delete_reference_for_paragraph(con, paragraph_id)

        for (w, p, par, n), rlist in groups.items():
            if args.strict and n <= 0:
                raise RuntimeError(f"phrase_n invalide: {w}/{p}/{par} phrase_n={n}")

            paragraph_id = resolve_paragraph_id(con, w, p, par)
            phrase_id = resolve_phrase_id(con, paragraph_id, n)

            rlist2 = validate_and_patch_rows_against_tokens(con, phrase_id, rlist, args.strict)
            if not rlist2:
                if args.strict:
                    raise RuntimeError(f"Aucune ligne valide pour phrase_id={phrase_id} (après validation tokens).")
                continue

            if args.replace_phrase:
                delete_reference_for_phrase(con, phrase_id)

            # normalisations marker7
            for rr in rlist2:
                mk = norm_text(rr.get("marker7"))
                cat = norm_text(rr.get("categorie"))

                if cat == "ponctuation":
                    rr["marker7"] = ""
                else:
                    if mk not in MARKER7_SET:
                        if args.strict and mk != "":
                            raise RuntimeError(
                                f"marker7 invalide: '{mk}' (phrase_id={phrase_id}, token_n_src={rr.get('token_n_src')})"
                            )
                        rr["marker7"] = ""

            compute_reord(rlist2)

            for rr in sorted(rlist2, key=lambda x: norm_int(x.get("token_n_src"), 0)):
                upsert_gr(con, phrase_id, rr)

            update_tokens_from_gr(con, phrase_id)

        con.execute("COMMIT;")
        print("OK import-reference")
    except Exception:
        con.execute("ROLLBACK;")
        raise
    finally:
        con.close()


def cmd_sync_analysis(args) -> None:
    con = connect(Path(args.db))
    require_tables(con)
    try:
        user_slug = args.user or "default"
        user_id = resolve_user_id(con, user_slug)

        paragraph_id = resolve_paragraph_id(con, args.work, args.part, args.paragraph)
        ids = phrase_ids_for_paragraph(con, paragraph_id)

        con.execute("BEGIN;")
        sync_ga_from_gr(con, user_id, ids, args.mode)
        con.execute("COMMIT;")
        print(f"OK sync-analysis user={user_slug} (id={user_id}) mode={args.mode}")
    except Exception:
        con.execute("ROLLBACK;")
        raise
    finally:
        con.close()


def cmd_reset_analysis(args) -> None:
    con = connect(Path(args.db))
    require_tables(con)
    try:
        user_slug = args.user or "default"
        user_id = resolve_user_id(con, user_slug)

        paragraph_id = resolve_paragraph_id(con, args.work, args.part, args.paragraph)

        con.execute("BEGIN;")
        reset_ga_for_paragraph(con, user_id, paragraph_id)
        con.execute("COMMIT;")
        print(f"OK reset-analysis user={user_slug} (id={user_id})")
    except Exception:
        con.execute("ROLLBACK;")
        raise
    finally:
        con.close()


# =========================
# Parser
# =========================

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="ref_tool.py")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("export-skeleton")
    p1.add_argument("--db", default="instance/latin.db")
    p1.add_argument("--work", required=True)
    p1.add_argument("--part", required=True)
    p1.add_argument("--paragraph", required=True)
    p1.add_argument("--out", required=True)
    p1.add_argument("--format", choices=["min", "full"], default="full")
    p1.set_defaults(func=cmd_export_skeleton)

    p2 = sub.add_parser("import-reference")
    p2.add_argument("--db", default="instance/latin.db")
    p2.add_argument("--csv", required=True)
    p2.add_argument("--replace-paragraph", action="store_true")
    p2.add_argument("--replace-phrase", action="store_true")
    p2.add_argument("--strict", action="store_true")
    p2.set_defaults(func=cmd_import_reference)

    p3 = sub.add_parser("sync-analysis")
    p3.add_argument("--db", default="instance/latin.db")
    p3.add_argument("--work", required=True)
    p3.add_argument("--part", required=True)
    p3.add_argument("--paragraph", required=True)
    p3.add_argument("--mode", choices=["canvas", "overwrite"], default="canvas")
    p3.add_argument("--user", default="default", help="users.slug (default: default)")
    p3.set_defaults(func=cmd_sync_analysis)

    p4 = sub.add_parser("reset-analysis")
    p4.add_argument("--db", default="instance/latin.db")
    p4.add_argument("--work", required=True)
    p4.add_argument("--part", required=True)
    p4.add_argument("--paragraph", required=True)
    p4.add_argument("--user", default="default", help="users.slug (default: default)")
    p4.set_defaults(func=cmd_reset_analysis)

    return ap


def main() -> None:
    ap = build_parser()
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
