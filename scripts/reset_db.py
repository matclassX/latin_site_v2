#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
reset_db.py — reset DB (portable, python-only) + options
Usage:
  (venv) python scripts/reset_db.py
  (venv) python scripts/reset_db.py --backup
  (venv) python scripts/reset_db.py --db instance/latin.db --schema scripts/schema.sql
  (venv) python scripts/reset_db.py --keep   # n'efface pas, ré-applique juste le schéma (dev)
"""

from __future__ import annotations

import argparse
import datetime as _dt
import shutil
import sqlite3
from pathlib import Path


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _timestamp() -> str:
    return _dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def _remove_if_exists(p: Path) -> None:
    try:
        if p.exists():
            p.unlink()
    except Exception:
        # best-effort
        pass


def reset_db(db_path: Path, schema_path: Path, *, keep: bool = False, backup: bool = False) -> None:
    db_path = db_path.resolve()
    schema_path = schema_path.resolve()

    db_path.parent.mkdir(parents=True, exist_ok=True)

    if not schema_path.exists():
        raise FileNotFoundError(f"Schema introuvable: {schema_path}")

    # backup si demandé
    if backup and db_path.exists():
        bkp = db_path.with_suffix(f".bkp-{_timestamp()}.db")
        shutil.copy2(db_path, bkp)
        print("Backup:", bkp)

    # reset fichiers DB (+ WAL/SHM)
    if not keep:
        _remove_if_exists(db_path)
        _remove_if_exists(db_path.with_suffix(db_path.suffix + "-wal"))
        _remove_if_exists(db_path.with_suffix(db_path.suffix + "-shm"))

    schema_sql = _read_text(schema_path)

    # exécution transactionnelle (python sqlite3) + fail-fast
    con = sqlite3.connect(str(db_path))
    try:
        con.execute("PRAGMA foreign_keys = ON;")
        # pendant la création, WAL n'apporte rien et peut gêner en dev
        con.execute("PRAGMA journal_mode = DELETE;")
        con.execute("PRAGMA synchronous = NORMAL;")

        cur = con.cursor()

        try:
            # executescript exécute plusieurs statements. On commit/rollback via sqlite3 API.
            cur.executescript(schema_sql)
            con.commit()
        except Exception:
            try:
                con.rollback()
            except Exception:
                pass
            raise

        # sanity check minimal
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name;")
        tables = [r[0] for r in cur.fetchall()]
        print(f"DB reset OK: {db_path}")
        print(f"Tables: {len(tables)}")
    finally:
        con.close()


def main() -> int:
    ap = argparse.ArgumentParser(description="Reset SQLite DB from schema.sql (python-only).")
    ap.add_argument("--db", default="instance/latin.db", help="Chemin DB SQLite (défaut: instance/latin.db)")
    ap.add_argument("--schema", default="scripts/schema.sql", help="Chemin schema.sql (défaut: scripts/schema.sql)")
    ap.add_argument("--keep", action="store_true", help="Ne supprime pas la DB, ré-applique juste le schéma (dev)")
    ap.add_argument("--backup", action="store_true", help="Sauvegarde la DB actuelle avant reset")

    args = ap.parse_args()

    reset_db(Path(args.db), Path(args.schema), keep=args.keep, backup=args.backup)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
