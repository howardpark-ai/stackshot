"""outside_agents.py: the rows of the registry's `outside_agents` table (migration 0011): the agents a member brings from outside the instance, and the rules a write of one keeps.

    put(conn, name, product, member)          register the agent for the member, change its product, or take an ended one up again -> (row, created)
    end(conn, name, member, admins)           stop it: the row stays and its name proves nothing any more -> whether it was in use
    rows(conn, member, admins)                the member's own, or every member's for the admin
    table(conn)                               {name: Entry} of the whole table, for the cached read of registry/reader.py
    has_table(conn)

The rules. `member` is the server's record of the caller's token, never the request's words, and `admins` the names of the instance's admins, given only when that record holds the operations mark. A member
registers and changes their own agents alone; the admin may end anyone's, and registers none for another member. A name is one lower-case word, and is refused while an agent of a board, a member (an alias
included) or a board has it, or another member's outside agent does, an ended one included. The refusal does not say whose it is. At most MAX rows a member."""
from __future__ import annotations

import datetime as dt
import re
from typing import Any, NamedTuple

from stackshot.registry.jobs import _member_name

NAME = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?")
PRODUCT = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9 ._-]{0,38}[A-Za-z0-9])?")
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")      # the shape of a session's id, which is no name
# Words the board gives a meaning of its own where a name may stand: a checklist opener (`you:`), a field that is cleared or names nobody, and the labels of the server's own writes.
RESERVED = frozenset(("you", "none", "null", "nobody", "clear", "owner", "user", "member", "admin", "agent", "all", "board", "server", "stackshot", "router", "cold-call", "migration", "release", "background", "front", "back", "lead", "builder", "keeper"))
MAX = 50
TAKEN = "the name is taken: choose another"
_COLUMNS = ("name", "member", "product", "created", "updated", "ended")


class Refused(Exception):
    pass


class Entry(NamedTuple):
    name: str
    member: str      # as stored: resolve it before it is compared, a renamed member keeps the old name as an alias
    product: str
    ended: bool


def has_table(conn) -> bool:
    return conn.execute("SELECT to_regclass('public.outside_agents') IS NOT NULL").fetchone()[0]


def name_of(value: Any) -> str:
    name = value.strip().lower() if isinstance(value, str) else ""
    if not NAME.fullmatch(name):
        raise Refused("name is one word of at most 40 characters: letters, digits and `-`, with a letter or a digit at each end")
    if UUID.fullmatch(name):
        raise Refused("name is a word of your choice, never a session's id")
    return name


def _product(value: Any) -> str:
    product = value.strip() if isinstance(value, str) else ""
    if not PRODUCT.fullmatch(product):
        raise Refused("product says what the agent is, in at most 40 letters, digits, spaces, `.`, `_` and `-`")
    return product


def _caller(conn, member: str) -> str:
    own = _member_name(conn, member) if member else ""
    if not own:
        raise Refused("this token is no member's, and an outside agent is a member's own: on the server box mint it with `client.py mint <name> --rotate --member <member>`")
    return own


def _is_admin(conn, own: str, admins: tuple[str, ...]) -> bool:
    return any(_member_name(conn, a) == own for a in admins)


def _owner(conn, member: str) -> str:
    """The member a row names, under the name they have now; the stored name for one who is gone."""
    return _member_name(conn, member) or member


def _row(conn, name: str) -> dict[str, Any] | None:
    row = conn.execute(f"SELECT {', '.join(_COLUMNS)} FROM outside_agents WHERE name = %s FOR UPDATE", (name,)).fetchone()
    return None if row is None else dict(zip(_COLUMNS, row, strict=True))


def _shown(conn, row: dict[str, Any]) -> dict[str, Any]:
    out = {k: v.isoformat(timespec="seconds") if isinstance(v, dt.datetime) else v for k, v in row.items()}
    return {**out, "member": _owner(conn, row["member"])}


def _plain(text: str) -> str:
    """A name as the write tools compare a sender with a member's (service/owner_words.py `_sender_not_owner`): `dora-lee` reads as Dora Lee."""
    return re.sub(r"[^0-9a-z]+", " ", text.lower()).strip()


def _inside(conn, name: str) -> bool:
    """Whether the name is reserved, or an agent of a board, a member (or the words that stand for one) or a board has it."""
    people = {_plain(n) for (n,) in conn.execute("SELECT name FROM members UNION ALL SELECT alias FROM member_aliases").fetchall()} - {""}
    if name in RESERVED or people & {_plain(name), _plain(name).removesuffix(" board")}:
        return True
    return conn.execute("SELECT EXISTS (SELECT 1 FROM agents WHERE lower(name) = %s) OR EXISTS (SELECT 1 FROM boards WHERE lower(name) = %s) "
                                                          "OR EXISTS (SELECT 1 FROM board_addresses WHERE lower(address) = %s)", (name, name, name)).fetchone()[0]


def put(conn, name: Any, product: Any, member: str) -> tuple[dict[str, Any], bool]:
    name, own = name_of(name), _caller(conn, member)
    old = _row(conn, name)
    if old is not None and _owner(conn, old["member"]) != own:
        raise Refused(TAKEN)
    if (old is None or old["ended"]) and _inside(conn, name):
        raise Refused(TAKEN)
    if old is None:
        if product is None:
            raise Refused("a new outside agent needs product")
        kept = [m for (m,) in conn.execute("SELECT member FROM outside_agents").fetchall() if _owner(conn, m) == own]
        if len(kept) >= MAX:
            raise Refused(f"a member has at most {MAX} outside agents, ended ones included: take an ended one up again")
        conn.execute("INSERT INTO outside_agents (name, member, product) VALUES (%s, %s, %s)", (name, own, _product(product)))
    else:
        new = old["product"] if product is None else _product(product)
        if new != old["product"] or old["ended"]:
            conn.execute("UPDATE outside_agents SET product = %s, ended = NULL, updated = now() WHERE name = %s", (new, name))
    return _shown(conn, _row(conn, name) or {}), old is None


def end(conn, name: Any, member: str, admins: tuple[str, ...] = ()) -> bool:
    name, own = name_of(name), _caller(conn, member)
    old = _row(conn, name)
    if old is None or (_owner(conn, old["member"]) != own and not _is_admin(conn, own, admins)):
        raise Refused(f"you have no outside agent {name}")
    return conn.execute("UPDATE outside_agents SET ended = now(), updated = now() WHERE name = %s AND ended IS NULL", (name,)).rowcount > 0


def rows(conn, member: str, admins: tuple[str, ...] = ()) -> list[dict[str, Any]]:
    own = _caller(conn, member)
    every = _is_admin(conn, own, admins)
    found = [_shown(conn, dict(zip(_COLUMNS, r, strict=True))) for r in conn.execute(f"SELECT {', '.join(_COLUMNS)} FROM outside_agents ORDER BY name").fetchall()]
    return [r for r in found if every or r["member"] == own]


def table(conn) -> dict[str, Entry]:
    return {n: Entry(n, m, p, ended) for n, m, p, ended in conn.execute("SELECT name, member, product, ended IS NOT NULL FROM outside_agents").fetchall()}
