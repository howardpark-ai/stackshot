"""jobs.py: the rows of the registry's `jobs` and `job_machines` tables (migration 0009): the record of every scheduled job and the rules a write of it keeps.

    put(conn, name, given, member, admins)              create the job, or change it (a field not given is kept), and its row on one machine -> (job, created, notes); Refused says why nothing was written
    remove(conn, name, machine, member, admins)         delete the job and every machine's row, or with `machine` (None: not named) that machine's row alone -> whether there was one
    rows(conn, machine, member, admins)                 the jobs the token may read, each with its machines and what no longer holds: member_now, member_left, runs_as_gone
    walls(conn, address)                                the job walls whose sign-ins the person who signs in as `address` registers, with the names their jobs sign in with
    has_table(conn)

The rules: a job's board is stored as its id, and a write may name it by its web name. A job has a class. `user`: a board, a member of it and an agent of it to run as. `operations`: a board, no member,
and an agent of it if one is named. `server`: none of the three. The author is the member who created the job and never changes. A `repeating` job has a schedule. A new job is on a machine.
Who may do what is the table RIGHTS, the same for reads and writes. `member` is the server's record of the caller's token and `admins` the names of the instance's admins, given only when that
record holds the operations mark: never the request's words. A token with no member reads and writes nothing. The caller is the admin when their member is one of `admins`; a board's owner and
the boards they are on are the registry's memberships; a job's member counts only while on the job's board. `switch` is on or off on a machine the job is already on, `change` every other write
(a new job included), `remove` the job or a machine's row. A new job's author, and a new user job's member, are the token's member, and a user job's member never changes. No write moves a job
into or out of class user. A change must be allowed on the job as it was and as it becomes. A stored member name is resolved (a renamed member's old name is kept as an alias) before it is compared.
member, runs_as and switched_by are stored as names and checked when a write sets them (member and runs_as also when it moves the job to another board or class); a read reports a member or an agent that has
stopped holding and names the board's owner in place of a member who left (`member_now`). `sign_ins` holds names of sign-ins, never a value."""
from __future__ import annotations

import datetime as dt
import re
from typing import Any, NamedTuple

from stackshot.core import boards as _boards
from stackshot.core import machine_names as _mn

TEXT = ("description", "description_ko", "class", "trigger", "board", "author", "member", "runs_as", "lane", "project", "repo", "script", "args")
LISTS = ("schedule", "sign_ins")
FIELDS = (*TEXT, *LISTS)
OPTIONAL = ("description_ko", "board", "member", "runs_as", "lane", "project", "repo", "script", "args")     # an empty value is none; the class says which of these it needs
NEEDED = ("description", "author", "class", "trigger")     # what a new job cannot do without, whatever its class
CLASSES = ("user", "operations", "server")
# (the job's class, a standing the caller holds) -> what that standing allows; a caller has every right of every standing they hold
_ALL = ("read", "switch", "change", "remove")
RIGHTS = {
    ("user", "member"): _ALL, ("user", "owner"): ("read", "switch", "change"), ("user", "admin"): ("read", "remove"),
    ("operations", "board"): ("read",), ("operations", "owner"): ("read", "switch"), ("operations", "admin"): _ALL,
    ("server", "admin"): _ALL,
}
TRIGGERS = ("repeating", "on-demand", "one-off")
NOT_OF_CLASS = {"user": (), "operations": ("member",), "server": ("board", "member", "runs_as")}
TIMER_KEYS = ("OnCalendar", "OnBootSec", "OnStartupSec", "OnActiveSec", "OnUnitActiveSec", "OnUnitInactiveSec")
MACHINE = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
ACCOUNT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}")
SIGN_IN = re.compile(r"[a-z0-9][a-z0-9_.-]{0,47}")
NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:@() -]*")     # a unit file's name, or a Windows task's with its spaces: no `/`, no leading `-` or `.`; `..` is refused beside it
# A whole calendar expression: a shorthand, or weekdays, a date and a time (each optional, one at least), then a time zone (`UTC` or `Area/City`).
_DAY = r"(?:mon|tue|wed|thu|fri|sat|sun)(?:day|sday|nesday|rsday|urday)?"
_PART = r"[0-9*,./]+"
CALENDAR = re.compile(rf"(?i)(?:(?:minutely|hourly|daily|weekly|monthly|quarterly|semiannually|yearly|annually) |(?:{_DAY}(?:(?:,|\.\.|-){_DAY})*,? )?(?:{_PART}(?:[-~]{_PART}){{1,2}} )?(?:{_PART}(?::{_PART}){{1,2}} )?(?<=\S ))"
                      r"(?:(?:UTC|[A-Za-z_]+(?:/[A-Za-z0-9_+-]+)+) )?")
# The other keys take a time span, such as `20s` or `1h 30min`. Every repeat is possessive: a number takes all its digits and nothing is tried again, so a bad value is refused in one pass.
SPAN = re.compile(r"(?:[0-9]++(?:\.[0-9]++)?+ *+(?:usec|us|msec|ms|seconds|second|sec|s|minutes|minute|min|months|month|M|m|hours|hour|hr|h|days|day|d|weeks|week|w|years|year|y)?+ *+)++")
NAME_MAX, TEXT_MAX, LIST_MAX = 120, 1000, 20
_COLUMNS = ("name", *FIELDS, "created", "updated", "archived")
_PLACE = ("machine", "account", "enabled", "switched_by", "switched_at")


class Refused(Exception):
    pass


def has_table(conn) -> bool:
    return conn.execute("SELECT to_regclass('public.job_machines') IS NOT NULL").fetchone()[0]


def _line(what: str, value: Any, limit: int = TEXT_MAX) -> str:
    if not isinstance(value, str) or len(value.strip()) > limit or any(ord(c) < 32 or ord(c) == 127 for c in value.strip()):
        raise Refused(f"{what} is one line of at most {limit} characters")
    return value.strip()


def _lines(what: str, value: Any) -> list[str]:
    """A list of lines, empty ones left out (`[""]` empties the list)."""
    if not isinstance(value, list) or len(value) > LIST_MAX:
        raise Refused(f"{what} is a list of at most {LIST_MAX} lines")
    return [s for s in (_line(f"a {what} line", v, 200) for v in value) if s]


def _flag(what: str, value: Any) -> bool | None:
    if value is not None and not isinstance(value, bool):
        raise Refused(f"{what} is true or false")
    return value


def name_of(value: Any) -> str:
    name = _line("name", value, NAME_MAX)
    if not name:
        raise Refused("name is the job's timer name without `.timer`")
    if not NAME.fullmatch(name) or ".." in name:
        raise Refused("name is a unit file's or a task's name: letters, digits, spaces, `_`, `.`, `:`, `@`, `-`, `(` and `)`, no `..`, and it starts with a letter, a digit or `_`")
    return name


def machine_of(value: Any) -> str:
    machine = _line("machine", value, 63).lower()
    if not MACHINE.fullmatch(machine):
        raise Refused("machine is a host's short name: letters, digits and `-`")
    return machine


def _account(value: Any) -> str:
    account = _line("account", value, 64)
    if not ACCOUNT.fullmatch(account):
        raise Refused("account is a system account's name (`root` for a system timer)")
    return account


def schedule_of(value: Any) -> list[str]:
    """The timer's lines: each `OnXxx=value` as written, a bare expression as `OnCalendar=`."""
    out = []
    for s in _lines("schedule", value):
        key, eq, val = s.partition("=")
        if eq and key.strip() in TIMER_KEYS:
            key, val = key.strip(), val.strip()
        elif s.startswith("On") and eq:
            raise Refused(f"schedule: {key} is none of {', '.join(TIMER_KEYS)}")
        else:
            key, val = "OnCalendar", s
        if not val:
            raise Refused("a schedule line has no value")
        calendar = key == "OnCalendar"
        if not (CALENDAR.fullmatch(" ".join(val.split()) + " ") if calendar else SPAN.fullmatch(val)):     # a Windows trigger such as AtLogOn must not be stored as a timer line
            raise Refused(f"schedule: {val} is no {'calendar expression' if calendar else 'time span'}, and a logon or startup trigger is no timer line, so it is not recorded")
        out.append(f"{key}={val}")
    return out


def sign_ins_of(value: Any) -> list[str]:
    names = _lines("sign_ins", value)
    if not all(SIGN_IN.fullmatch(n) for n in names):      # the refused text is not repeated: it may be a secret pasted by mistake
        raise Refused("sign_ins holds the names of sign-ins, never their values: lower-case letters, digits, `.`, `_` and `-`, at most 48")
    return list(dict.fromkeys(names))


def _members(conn, board: str) -> tuple[dict[str, str], str]:
    """({lower-cased name or alias: name} of the board's members, the name of its owner: the first listed one)."""
    found: dict[str, str] = {}
    first = ""
    for name, role, aliases in conn.execute("SELECT m.name, mb.role, ARRAY(SELECT alias FROM member_aliases a WHERE a.member_id = m.id) FROM member_boards mb JOIN members m ON m.id = mb.member_id "
                                            "WHERE mb.board = %s ORDER BY m.ord", (board,)).fetchall():
        for n in (*aliases, name):
            found[n.lower()] = name
        if role == "owner" and not first:
            first = name
    return found, first


def _member_name(conn, value: str) -> str:
    row = conn.execute("SELECT m.name FROM members m WHERE lower(m.name) = lower(%s) OR EXISTS (SELECT 1 FROM member_aliases a WHERE a.member_id = m.id AND lower(a.alias) = lower(%s)) ORDER BY m.ord LIMIT 1",
                       (value, value)).fetchone()
    return "" if row is None else row[0]


def _member_id(conn, value: str) -> int | None:
    """The id of the member a stored name denotes: the one whose name it is, and only when it is nobody's name, the one who lists it as an alias (after a rename)."""
    row = conn.execute("SELECT id FROM members WHERE lower(name) = lower(%s) ORDER BY ord LIMIT 1", (value,)).fetchone() or conn.execute(
        "SELECT m.id FROM members m JOIN member_aliases a ON a.member_id = m.id WHERE lower(a.alias) = lower(%s) ORDER BY m.ord LIMIT 1", (value,)).fetchone()
    return None if row is None else row[0]


class Caller(NamedTuple):
    name: str
    admin: bool
    boards: frozenset[str]      # the boards the member is on
    owns: frozenset[str]        # those they are an owner of


def _caller(conn, member: str, admins: tuple[str, ...], verb: str) -> Caller:
    own = _member_name(conn, member) if member else ""
    if not own:
        raise Refused(f"this token is no member's, so it {verb} no job: on the server box mint it with `client.py mint <name> --rotate --member <member>`")
    roles = conn.execute("SELECT mb.board, mb.role FROM member_boards mb JOIN members m ON m.id = mb.member_id WHERE m.name = %s", (own,)).fetchall()
    return Caller(own, any(_member_name(conn, a) == own for a in admins), frozenset(b for b, _ in roles), frozenset(b for b, role in roles if role == "owner"))


def _allowed(conn, who: Caller, job: dict[str, Any]) -> set[str]:
    """What the caller may do to the job, judged on a stored or normalized record, never on the request's words."""
    on = job["board"] in who.boards
    held = {"admin": who.admin, "owner": job["board"] in who.owns, "board": on,
            "member": on and job["member"] is not None and _member_name(conn, job["member"]) == who.name}
    return {right for standing, holds in held.items() if holds for right in RIGHTS.get((job["class"], standing), ())}


HIDDEN = "the name is taken by a job this token may neither see nor write"
NOT_WRITER = ("this token may not switch or change the job: a user job is switched and changed by its member and its board's owner, "
              "an operations job is switched by its board's owner and changed by the admin")
NOT_DEFINER = "an operations job is changed by the admin alone: its board's owner switches it on or off"


def _job(conn, name: str) -> dict[str, Any] | None:
    row = conn.execute(f"SELECT {', '.join(_COLUMNS)} FROM jobs WHERE name = %s FOR UPDATE", (name,)).fetchone()
    return None if row is None else dict(zip(_COLUMNS, row))


def _shown(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v.isoformat(timespec="seconds") if isinstance(v, dt.datetime) else v for k, v in row.items()}


def _machines(conn, name: str = "", machine: str = "") -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    former = _mn.renamed()
    for job, *values in conn.execute(f"SELECT job, {', '.join(_PLACE)} FROM job_machines WHERE (%s = '' OR job = %s) AND (%s = '' OR machine = ANY(%s)) ORDER BY job, machine",
                                     (name, name, machine, _mn.aliases(machine) if machine else [])).fetchall():
        row = _shown(dict(zip(_PLACE, values)))
        row["machine"] = _mn.current_name(row["machine"], former).lower()
        out.setdefault(job, []).append(row)
    return out


def _stored(conn, name: str, machine: str) -> str:
    """The name the job's row has for `machine`: itself, or a former or coming name the row was written under."""
    on = [m for (m,) in conn.execute("SELECT machine FROM job_machines WHERE job = %s AND machine = ANY(%s) ORDER BY machine", (name, _mn.aliases(machine))).fetchall()]
    return machine if not on or machine in on else on[0]


def _board_id(conn, board: str) -> str:
    """The id of the board `board` names: the id itself, else the board whose web name it is (core/boards.py address_of; case aside); else `board` as given."""
    ids = [r[0] for r in conn.execute("SELECT name FROM boards ORDER BY name").fetchall()]
    if board in ids:
        return board
    return next((i for i in ids if _boards.address_of(i).lower() == board.lower()), board)


def _fields(conn, old: dict[str, Any] | None, given: dict[str, Any], own: str, notes: list[str]) -> dict[str, Any]:
    """The job's fields as the write leaves them: `old` (None: a new job) with what `given` names, held to the class's rules."""
    want: dict[str, Any] = {k: _line(k, given[k]) for k in TEXT if given.get(k) is not None}
    if want.get("board"):
        want["board"] = _board_id(conn, want["board"])     # stored and judged by id from here on
    if given.get("schedule") is not None:
        want["schedule"] = schedule_of(given["schedule"])
    if given.get("sign_ins") is not None:
        want["sign_ins"] = sign_ins_of(given["sign_ins"])
    for k, v in want.items():
        if not v and k in NEEDED:
            raise Refused(f"{k} cannot be empty")
    if old is None:
        missing = [k for k in NEEDED if k not in want]
        if missing:
            raise Refused("a new job needs " + ", ".join(missing))
    new = {**dict.fromkeys(FIELDS), "sign_ins": [], **{k: old[k] for k in FIELDS if old}, **want}
    for k in OPTIONAL:
        new[k] = new[k] or None
    new["schedule"] = new["schedule"] or None
    cls = new["class"]
    if cls not in CLASSES:
        raise Refused(f"class is one of {', '.join(CLASSES)}")
    if new["trigger"] not in TRIGGERS:
        raise Refused(f"trigger is one of {', '.join(TRIGGERS)}")
    if new["trigger"] == "repeating" and not new["schedule"]:
        raise Refused("a repeating job needs schedule")
    for k in NOT_OF_CLASS[cls]:
        if want.get(k):
            raise Refused(f"a job of class {cls} has no {k}")
        if new[k]:
            notes.append(f"a job of class {cls} has no {k}: {new[k]} is taken off")
            new[k] = None

    if old is None:
        new["author"] = _member_name(conn, want["author"])
        if not new["author"]:
            raise Refused(f"author {want['author']!r} is no member")
    else:
        if "author" in want and want["author"].lower() != old["author"].lower():
            notes.append(f"the author stays {old['author']}: it is set once, when the job is created")
        new["author"] = old["author"]

    if cls == "server":
        return new
    if not new["board"]:
        raise Refused(f"a job of class {cls} needs board")
    changed = old is None or new["board"] != old["board"] or cls != old["class"]
    if changed and conn.execute("SELECT 1 FROM boards WHERE name = %s", (new["board"],)).fetchone() is None:
        raise Refused(f"no board {new['board']!r}")
    if cls == "user":
        new["member"] = new["member"] or own
        if changed or "member" in want:
            members = _members(conn, new["board"])[0]
            if new["member"].lower() not in members:
                raise Refused(f"member {new['member']!r} is no member of the board {new['board']}")
            new["member"] = members[new["member"].lower()]
        if not new["runs_as"]:
            raise Refused("a job of class user needs runs_as")
    if new["runs_as"] and (changed or "runs_as" in want):
        agent = conn.execute("SELECT name FROM agents WHERE lower(name) = lower(%s) AND board = %s", (new["runs_as"], new["board"])).fetchone()
        if agent is None:
            raise Refused(f"runs_as {new['runs_as']!r} is no agent of the board {new['board']}")
        new["runs_as"] = agent[0]
    return new


def _place(conn, name: str, new_job: bool, given: dict[str, Any], own: str, may: set[str], notes: list[str]) -> bool:
    """Write the job's row on one machine when the call names something of it, and always for a new job -> whether it changed.
    `here` = {machine, account} of the caller: the machine when none is named, the account of a new row when none is named."""
    enabled = _flag("enabled", given.get("enabled"))
    if not new_job and all(given.get(k) is None for k in ("machine", "account", "enabled", "switched_by")):
        return False
    here = given.get("here") if isinstance(given.get("here"), dict) else {}
    named = given["machine"] if given.get("machine") is not None else here.get("machine")     # an empty name is refused, never read as this machine
    if not named:
        raise Refused("a new job needs a machine" if new_job else "name the machine")
    machine = _stored(conn, name, machine_of(named))
    row = conn.execute("SELECT account, enabled, switched_by FROM job_machines WHERE job = %s AND machine = %s", (name, machine)).fetchone()
    if row is None and not new_job and enabled is False:
        raise Refused(f"the job is not on {machine}, so there is nothing to switch off there")
    account = given.get("account") if given.get("account") is not None else row[0] if row else here.get("account")
    if not account:
        raise Refused(f"the job needs an account on {machine}")
    account = _account(account)
    if enabled is None:
        enabled = row[1] if row else True
    by = None
    if given.get("switched_by") is not None:
        value = _line("switched_by", given["switched_by"], NAME_MAX)
        agent = conn.execute("SELECT name FROM agents WHERE lower(name) = lower(%s)", (value,)).fetchone()
        by = _member_name(conn, value)
        if by and by != own:
            raise Refused(f"switched_by is the token's member {own} or an agent, never another member")
        by = by or (agent[0] if agent else "")
        if not by:
            raise Refused(f"switched_by {value!r} is no member and no agent")
    switched = enabled != row[1] if row else (not enabled or by is not None)
    if (row is None or account != row[0]) and "change" not in may:
        raise Refused(NOT_DEFINER)
    if switched and "switch" not in may:
        raise Refused(NOT_WRITER)
    if by and not switched:
        notes.append("switched_by is kept only when the job is switched on or off")
    if row is None:
        conn.execute("INSERT INTO job_machines (job, machine, account, enabled, switched_by, switched_at) VALUES (%s, %s, %s, %s, %s, CASE WHEN %s THEN now() END)",
                     (name, machine, account, enabled, by, switched))
    elif switched:
        conn.execute("UPDATE job_machines SET account = %s, enabled = %s, switched_by = %s, switched_at = now() WHERE job = %s AND machine = %s", (account, enabled, by, name, machine))
    elif account != row[0]:
        conn.execute("UPDATE job_machines SET account = %s WHERE job = %s AND machine = %s", (account, name, machine))
    else:
        return False
    return True


def put(conn, name: Any, given: dict[str, Any], member: str = "", admins: tuple[str, ...] = ()) -> tuple[dict[str, Any], bool, list[str]]:
    name = name_of(name)
    who = _caller(conn, member, admins, "writes")
    own = who.name
    old = _job(conn, name)
    may = set(_ALL)
    if old is None:
        given = {**given, "author": given.get("author") or own}
    else:       # before the fields are judged: a refusal of theirs would tell of the record
        may = _allowed(conn, who, old)
        if "read" not in may:
            raise Refused(HIDDEN)
        if not may & {"switch", "change"}:
            raise Refused(NOT_WRITER)
    notes: list[str] = []
    archived = _flag("archived", given.get("archived"))
    new = _fields(conn, old, given, own, notes)
    if old is not None and (old["class"] == "user") != (new["class"] == "user"):
        raise Refused("a job is not moved into or out of class user, which would change its member: remove it and record a new one")
    if new["class"] == "user":
        new["member"] = _member_name(conn, new["member"]) or new["member"]     # the same person under a new name is no member change
        keeps = own if old is None else _member_name(conn, old["member"]) or old["member"]
        if new["member"] != keeps:
            raise Refused(f"a new job's member is the token's member {own}, and a job's member never changes")
    if old is None and new["author"] != own:
        raise Refused(f"a new job's author is the token's member {own}, never another")
    edited = old is not None and any(new[c] != old[c] for c in FIELDS)
    archives = archived is not None and archived != bool(old and old["archived"])
    if old is None and "change" not in _allowed(conn, who, new):
        raise Refused("an operations or server job is defined by the admin alone (`client.py mint <name> --rotate --member <the admin> --operations`)")
    if old is not None and (edited or archives):
        if "change" not in may:
            raise Refused(NOT_DEFINER)
        if "change" not in _allowed(conn, who, new):
            raise Refused(NOT_WRITER)
    if old is None:
        columns = ("name", *FIELDS)
        conn.execute(f"INSERT INTO jobs ({', '.join(columns)}) VALUES ({', '.join(['%s'] * len(columns))})", [name, *(new[c] for c in FIELDS)])
    changed = _place(conn, name, old is None, given, own, may, notes)
    if edited:
        conn.execute(f"UPDATE jobs SET {', '.join(f'{c} = %s' for c in FIELDS)} WHERE name = %s", [new[c] for c in FIELDS] + [name])
        changed = True
    if archives:
        conn.execute("UPDATE jobs SET archived = CASE WHEN %s THEN now() END WHERE name = %s", (archived, name))
        changed = True
    if old is not None and changed:
        conn.execute("UPDATE jobs SET updated = now() WHERE name = %s", (name,))
    return {**_shown(_job(conn, name)), "machines": _machines(conn, name).get(name, [])}, old is None, notes


def remove(conn, name: Any, machine: Any = None, member: str = "", admins: tuple[str, ...] = ()) -> bool:
    name = name_of(name)
    who = _caller(conn, member, admins, "writes")
    old = _job(conn, name)
    if old is not None:
        may = _allowed(conn, who, old)
        if "remove" not in may:
            raise Refused("a job is removed by the admin, and a user job also by its member" if "read" in may else HIDDEN)
    if machine is None:
        return conn.execute("DELETE FROM jobs WHERE name = %s", (name,)).rowcount > 0
    machine = machine_of(machine)
    on = [m["machine"] for m in _machines(conn, name).get(name, [])]
    if set(on) == {_mn.current_name(machine).lower()}:
        raise Refused(f"{machine} is the job's only machine: remove the job itself (no machine named)")
    return conn.execute("DELETE FROM job_machines WHERE job = %s AND machine = ANY(%s)", (name, _mn.aliases(machine))).rowcount > 0


def rows(conn, machine: str = "", member: str = "", admins: tuple[str, ...] = ()) -> list[dict[str, Any]]:
    """The jobs the token may read, in name order; with `machine` those on it, each with that machine's row alone."""
    who = _caller(conn, member, admins, "reads")
    machine = machine.lower()
    places = _machines(conn, machine=machine)
    boards: dict[str, tuple[dict[str, str], str]] = {}
    agents = {(n.lower(), b) for n, b in conn.execute("SELECT name, board FROM agents").fetchall()}
    out = []
    for values in conn.execute(f"SELECT {', '.join(_COLUMNS)} FROM jobs ORDER BY name").fetchall():
        r = _shown(dict(zip(_COLUMNS, values)))
        if machine and r["name"] not in places:
            continue
        if "read" not in _allowed(conn, who, r):
            continue
        if r["board"] is not None and r["board"] not in boards:
            boards[r["board"]] = _members(conn, r["board"])
        members, board_owner = boards.get(r["board"], ({}, ""))
        left = r["member"] is not None and r["member"].lower() not in members
        r["machines"] = places.get(r["name"], [])
        r.update(member_now=board_owner if left else r["member"], member_left=left,
                 runs_as_gone=r["runs_as"] is not None and (r["runs_as"].lower(), r["board"]) not in agents)
        out.append(r)
    return out


def walls(conn, address: str) -> list[dict[str, Any]]:
    """[{machine, board, member, sign_ins}], in that order: the walls whose sign-ins the person who signs in as `address` registers, each with the sign-in names that wall's jobs name
    (a job switched off counts, an archived one does not; a wall whose jobs name none is left out). A wall of a user job is its member's, while that member is on the board, and `member`
    is the name the record holds. A board's operations jobs share one wall on a machine, registered by the board's owner, and `member` is None. The admin gets no other wall than these, and
    a server job has none."""
    row = conn.execute("SELECT member_id FROM member_emails WHERE email = lower(%s)", (address,)).fetchone()
    if row is None:
        return []
    me = row[0]      # the address names the member; their own name is not looked up again, where another member's alias could answer for it
    roles = conn.execute("SELECT board, role FROM member_boards WHERE member_id = %s", (me,)).fetchall()
    boards, owns = {b for b, _ in roles}, {b for b, role in roles if role == "owner"}
    places = _machines(conn)
    found: dict[tuple[str, str, str], set[str]] = {}
    for name, cls, board, member, sign_ins in conn.execute("SELECT name, class, board, member, sign_ins FROM jobs WHERE class IN ('user', 'operations') AND archived IS NULL").fetchall():
        if cls == "user":
            mine = board in boards and _member_id(conn, member) == me
        else:
            mine, member = board in owns, ""
        if mine:
            for place in places.get(name, []):
                found.setdefault((place["machine"], board, member), set()).update(sign_ins)
    return [{"machine": machine, "board": board, "member": member or None, "sign_ins": sorted(names)} for (machine, board, member), names in sorted(found.items()) if names]
