"""brains.py: the rows of the registry's `brains` table (migration 0010): one record for each board's brain, which the ops jobs and the backup loop over.

    has_table(conn)
    put(conn, board, kind, fields, keep=False)   write the board's record (a field that is None keeps what the row holds; `keep`: a row already there is left whole) -> "written" or "kept"
    rows(conn)                                   every record, by board, each with `owners`: the members who hold the board with the role owner

Writes take the registry password, which only the server's own programs have (board-create, board-personal, `stackshot brains seed`): no route or tool calls `put`."""
from __future__ import annotations

from typing import Any

FIELDS = ("mode", "cluster", "database", "login", "port", "url", "daily_cap_usd", "maintenance", "backup_destination")


def has_table(conn) -> bool:
    return conn.execute("SELECT to_regclass('public.brains') IS NOT NULL").fetchone()[0]


def put(conn, board: str, kind: str, fields: dict[str, Any], keep: bool = False) -> str:
    """`kind` names the board's row in `boards` where the registry has none yet (a row already there keeps its kind)."""
    given = [f for f in FIELDS if fields.get(f) is not None]
    with conn.transaction():
        conn.execute("INSERT INTO boards (name, kind) VALUES (%s, %s) ON CONFLICT (name) DO NOTHING", (board, kind))
        have = conn.execute("SELECT 1 FROM brains WHERE board = %s FOR UPDATE", (board,)).fetchone()
        if have and keep:
            return "kept"
        if have:
            sets = ", ".join(f"{f} = %s" for f in given)
            conn.execute(f"UPDATE brains SET {sets}, updated = now() WHERE board = %s", (*(fields[f] for f in given), board))
        else:
            cols = ", ".join(("board", *given))
            conn.execute(f"INSERT INTO brains ({cols}) VALUES ({', '.join(['%s'] * (len(given) + 1))})", (board, *(fields[f] for f in given)))
    return "written"


def rows(conn) -> list[dict[str, Any]]:
    owners: dict[str, list[str]] = {}
    for board, name in conn.execute("SELECT l.board, m.name FROM member_boards l JOIN members m ON m.id = l.member_id WHERE l.role = %s ORDER BY m.ord", ("owner",)).fetchall():
        owners.setdefault(board, []).append(name)
    out = []
    for row in conn.execute(f"SELECT board, {', '.join(FIELDS)} FROM brains ORDER BY board").fetchall():
        rec = dict(zip(("board", *FIELDS), row))
        if rec["daily_cap_usd"] is not None:
            rec["daily_cap_usd"] = float(rec["daily_cap_usd"])
        rec["owners"] = owners.get(rec["board"], [])
        out.append(rec)
    return out
