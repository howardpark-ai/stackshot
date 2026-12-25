"""brain_records.py: what a board's brain record (registry/brains.py) says, read from the board's own config, and the one place a server program writes it.

    of_board(name, config, backends)   the fields of the board's record, or None for a board with no brain: a `[brain_db]` table makes it hosted; else the front door's brain backend of the board makes it attached
    write(records, keep)               write [(board, kind, fields)] -> [(board, what happened)]; Unavailable (with words to print) where there is no registry database or no `brains` table
"""
from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from stackshot.registry import brains, connect

MIGRATE = "the registry database has no brains table yet: run tools/registry_provision.py --migrate"


class Unavailable(Exception):
    pass


def of_board(name: str, config: Path, backends: tuple[Any, ...]) -> dict[str, Any] | None:
    try:
        doc = tomllib.loads(config.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        doc = {}
    db = doc.get("brain_db")
    if isinstance(db, dict) and db.get("url"):
        u = urlsplit(str(db["url"]))
        port, cap = db.get("serve_port"), db.get("spend_cap_usd_per_day")
        port = port if isinstance(port, int) else None
        return {"mode": "hosted", "cluster": f"{u.hostname or ''}:{u.port or 5432}", "database": u.path.lstrip("/") or None, "login": u.username, "port": port,
                "url": f"http://127.0.0.1:{port}/mcp" if port else None, "daily_cap_usd": cap if isinstance(cap, (int, float)) and cap > 0 else None, "maintenance": True}
    brain = next((b for b in backends if b.kind == "brain" and b.label == name), None)
    if brain is None:
        return None
    return {"mode": "attached", "url": brain.url, "maintenance": False}


def open_registry():
    """A connection to the registry database that has the `brains` table. Unavailable says why there is none."""
    s = connect.settings()
    if s is None:
        raise Unavailable("no registry database is set up ([registry_database] of the config)")
    try:
        conn = connect.connect(s, statement_timeout=30)
        try:
            if not brains.has_table(conn):
                raise Unavailable(MIGRATE)
        except BaseException:
            conn.close()
            raise
    except Unavailable:
        raise
    except Exception as e:      # noqa: BLE001  (a driver's text can hold an address: its class only)
        raise Unavailable(str(e) if isinstance(e, connect.PasswordError) else f"the registry database was not reached ({type(e).__name__})") from None
    return conn


def write(records: list[tuple[str, str, dict[str, Any]]], keep: bool = False) -> list[tuple[str, str]]:
    conn = open_registry()
    out = []
    with conn:
        for board, kind, fields in records:
            try:
                out.append((board, brains.put(conn, board, kind, fields, keep)))
            except Exception as e:      # noqa: BLE001
                out.append((board, f"not written ({type(e).__name__}: {getattr(getattr(e, 'diag', None), 'constraint_name', None) or 'see the registry log'})"))
    return out
