"""db.py: the migrations of the registry database, and of a board's database.

    apply_migrations(conn)             -> the versions applied by this call (empty when the database is already current)
    apply_migrations(conn, BOARD_DIR)  -> the same for a board's database (docs/design/010-board-database.md): `board_migrations/`

`conn` is an open psycopg 3 connection to the `registry` database, or to a board's. The migrations are the numbered files of `migrations/` (`0001_registry.sql`: the version is the number); each one runs in
one transaction with the line that records it in `schema_migrations`, so a migration is applied whole or not at all, and a second call changes nothing. An advisory lock held for the call keeps two
callers from applying one migration twice. A file whose number was applied under another name is refused (a migration is never edited after it ran: a change is a new file).

This module imports no driver: the base install has no dependencies, and the connection's owner brings psycopg (the `server` extra).
"""
from __future__ import annotations

import pathlib
import re

DIR = pathlib.Path(__file__).resolve().parent / "migrations"
BOARD_DIR = pathlib.Path(__file__).resolve().parent / "board_migrations"      # a board's database has its own numbers from 0001
LOCK_KEY = 0x5245474D  # "REGM": the advisory lock the migrations hold


class MigrationError(Exception):
    pass


def migrations(directory: pathlib.Path = DIR) -> list[tuple[int, str, str]]:
    """[(version, file name, SQL text)] of the numbered files, in version order. A name that is not `NNNN_name.sql`, or two files with one number, is refused."""
    out: list[tuple[int, str, str]] = []
    for p in sorted(directory.glob("*.sql")):
        m = re.fullmatch(r"(\d{4})_[a-z0-9_]+\.sql", p.name)
        if not m:
            raise MigrationError(f"{p.name}: a migration is named NNNN_name.sql")
        out.append((int(m.group(1)), p.name, p.read_text(encoding="utf-8")))
    versions = [v for v, _n, _t in out]
    if len(set(versions)) != len(versions):
        raise MigrationError("two migrations carry one number")
    return sorted(out)


def apply_migrations(conn, directory: pathlib.Path = DIR, through: int | None = None) -> list[int]:
    """Apply the pending migrations, up to the version `through` when it is given (a step that needs a backfill in between: 0003, then tools/registry_boards_backfill.py, then 0004)."""
    found = [m for m in migrations(directory) if through is None or m[0] <= through]
    done: list[int] = []
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK_KEY,))
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations ("
                     "version integer PRIMARY KEY, name text NOT NULL, applied_at timestamptz NOT NULL DEFAULT now())")
        have = {v: n for v, n in conn.execute("SELECT version, name FROM schema_migrations").fetchall()}
        for version, name, text in found:
            if version in have:
                if have[version] != name:
                    raise MigrationError(f"migration {version} was applied as {have[version]!r}, the file is now {name!r}")
                continue
            conn.execute(text)
            conn.execute("INSERT INTO schema_migrations (version, name) VALUES (%s, %s)", (version, name))
            done.append(version)
    return done
