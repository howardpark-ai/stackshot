"""members.py: the one reader of who the members of this board are.

Every other module asks here; none reads `[instance] owner`, `[instance] owner_aliases` or `[auth] allowed_emails` for a person's name, aliases or
sign-in addresses. The list is built from, in this order:

1. `[[members]]` in the config: one table per person, `name`, `aliases` (a list), `emails` (a list of the Google addresses that sign in as that person) and `agents` (a list of the sessions
   that act as that person, one that sends as them for example; every other agent is the board's), `github` (the login that person comments from on GitHub) and `slack_command` (the command
   that posts that person's urgent rows; the shared `[for_you] slack_command` when none) and `admin` (true for a person who runs the board: `admins`; none written = the first member alone) and `personal_board` (the name of the person's own personal board; none written = "");
2. else the old keys, as a list of one person: `[instance] owner`, `[instance] owner_aliases` and `[auth] allowed_emails` (all the addresses are that person's);
3. else the placeholder, one person called `the owner` with no alias and no address (the board says so at its start).

A board behind a front door that sets `[behind_frontdoor] members_file` reads none of the above: its people are the members the front door's file lists for it (`core/behind_door_members.py`),
each named by the identity the file gives it (its key), with the aliases and sign-in addresses the file gives it (a key written like an address is its own address), in the file's order, read at each call; a file that lists nobody for the board, or cannot be read, leaves
the placeholder, which no address matches.

One exception, for what a name means (`naming`, behind `names`, `names_cf`, `person_of` and `opener_person`): on a machine where that members file is not there at all, a line of
text is still read against the configured `[instance] owner` and `owner_aliases`, so the owner's steps are recognized where only the board's text is read. Whatever asks one of
those four reads the owner there, the writers' rules among them (`members.is_member`, `model.norm_who`: whether a mover or a step is the owner's, and the spelling a mover is
stored with). The same holds on a box that does not hold the registry database the config names and lists nobody (`behind_door_members.registry_elsewhere`), where `config.owner`
names that owner in text too (`prose_name`). Who is a member (`members`, `first`) and which address signs in (`person_of_email`) stay with the file: absent means nobody.

The answer is built from the config as it stands: a suite or a reload that changes the inputs is read at the next call. The name is the key a person is
stored under (a mover, a tick, a hand-off): unique without regard to case, and a restart-only setting like the old key it replaces.

What this module answers is who the members are, and nothing about a session, a cookie or a role: the sign-in lives in web/auth and only asks
`person_of_email` whether an address belongs to a person. The source of the list is one function (`build`), so it can move from the config to a
shared directory without a caller changing.
"""
from __future__ import annotations

import contextlib
import contextvars
import copy
import functools
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Iterator



class _LazyConfig:
    """The config module, imported at first use: config.py reads this module for its refusals while it loads, so neither can import the other at the top."""

    def __getattr__(self, name: str) -> Any:
        from stackshot.core import config
        return getattr(config, name)


_cfg = _LazyConfig()

PLACEHOLDER = "the owner"        # the name of the one person when the config names nobody


@dataclass(frozen=True)
class Person:
    name: str                          # the stored key: the name as the config writes it
    aliases: tuple[str, ...] = ()      # the other names a line of next may open with for this person (never `you`, never the name itself)
    emails: tuple[str, ...] = ()       # the addresses that sign in as this person, as written
    declared: bool = True              # False for the placeholder made when the config names nobody
    agents: tuple[str, ...] = ()       # the sessions that act as this person (`[[members]] agents`); the old keys and a front door's list name none
    github: str = ""                   # the GitHub login this person comments from (`[[members]] github`); "" = none written here (the first person then falls back to `[github] owner_login`)
    slack_command: str = ""            # the command that posts an urgent row for this person (`[[members]] slack_command`); "" = the shared `[for_you] slack_command`
    admin: bool = False                # `[[members]] admin = true`: this person runs the board (see `admins`); a front door's list and the old keys write none
    personal_board: str = ""           # `[[members]] personal_board`: the name of this person's own personal board; "" = none written (`get consents` and the settle of a consent read it: without one no state A is offered and nothing is listed)

    @property
    def placeholder(self) -> bool:
        """The name is the generic word: it names no one a line may open with (`the owner:` is not an opener, `the owner's` and "the owner approved" are prose)."""
        return self.name == PLACEHOLDER

    @property
    def names(self) -> tuple[str, ...]:
        """What a line of next may open with for this person, the name first: none for the placeholder, which names no one."""
        return self.aliases if self.placeholder else (self.name, *self.aliases)


def _one_line(text: Any) -> str:
    """A name or an alias as the list keeps it: white space collapsed to single spaces, so `person_of`, `opener_person`, `names()` and the uniqueness check all read the same words."""
    return " ".join(str(text or "").split())


def _alias_list(raw: Any, name: str) -> tuple[str, ...]:
    """The aliases of a person: text on one line, no empty one, none equal to the name or to `you` (a line `you: …` is anyone's own), no repeat; [] when `raw` is no list."""
    if not isinstance(raw, list):
        return ()
    out: list[str] = []
    for a in raw:
        a = _one_line(a)
        if a and a != name and a not in out and a.lower() != "you":
            out.append(a)
    return tuple(out)


def _address_list(raw: Any) -> tuple[str, ...]:
    return tuple(str(e) for e in raw) if isinstance(raw, list) else ()


def _agent_list(raw: Any) -> tuple[str, ...]:
    """The sessions that act as a person: text on one line, no empty one, no repeat in any letter case; () when `raw` is no list."""
    if not isinstance(raw, list):
        return ()
    out: dict[str, str] = {}
    for a in raw:
        a = _one_line(a)
        if a:
            out.setdefault(a.casefold(), a)
    return tuple(out.values())


def _inputs(cfg: dict[str, Any] | None) -> tuple[Any, Any, Any, Any, Any]:
    """The values the list is built from: the four config values as the file holds them (host words resolved, as every setting is), and the identities the front door lists
    for this board (None unless the board reads its members from a front door; imported at call time: that module reads the config, which reads this one)."""
    from stackshot.core import behind_door_members as _door
    return (_cfg.get("members", cfg=cfg), _cfg.get("instance", "owner", cfg=cfg),
            _cfg.get("instance", "owner_aliases", default=[], cfg=cfg), _cfg.get("auth", "allowed_emails", default=[], cfg=cfg), _door.people(cfg))


def _build(raw: tuple[Any, Any, Any, Any, Any]) -> list[Person]:
    listed, owner, aliases, emails, door = raw
    if door is not None:
        return [Person(name, _alias_list(list(aliases), name), tuple(addresses)) for name, aliases, addresses in door] or [Person(PLACEHOLDER, declared=False)]
    if isinstance(listed, list) and listed:
        out = []
        for t in listed:
            t = t if isinstance(t, dict) else {}
            name = _one_line(t.get("name"))
            out.append(Person(name, _alias_list(t.get("aliases"), name), _address_list(t.get("emails")), agents=_agent_list(t.get("agents")),
                              github=_one_line(t.get("github")), slack_command=_one_line(t.get("slack_command")), admin=t.get("admin") is True,
                              personal_board=_one_line(t.get("personal_board"))))
        return out
    name = _one_line(owner)
    return [Person(name or PLACEHOLDER, _alias_list(aliases, name or PLACEHOLDER), _address_list(emails), declared=bool(name))]


def build(cfg: dict[str, Any] | None = None) -> list[Person]:
    """The members of the config `cfg` (the running one when None), uncached: for a check that reads a config before it is the running one."""
    return _build(_inputs(cfg))


_seen: tuple[tuple[Any, Any, Any, Any, Any], list[Person]] | None = None


_held: contextvars.ContextVar[list[Person] | None] = contextvars.ContextVar("stackshot_members_held", default=None)


@contextlib.contextmanager
def held() -> Iterator[None]:
    """One read of the members for the whole of a page draw: inside it `members()` answers the list as it was on entry, so a draw that asks for every word of every row reads the config and the
    members file once, not thousands of times, and draws every row against the same list. For read-only work: a change written inside it is not seen until it ends."""
    token = _held.set(members())
    try:
        yield
    finally:
        _held.reset(token)


def members() -> list[Person]:
    """The members of the running config, in the order the config lists them; never empty. Rebuilt when one of its inputs differs from the last read (`held` keeps one read for a page draw)."""
    global _seen
    kept = _held.get()
    if kept is not None:
        return kept
    raw = _inputs(None)
    if _seen is None or _seen[0] != raw:
        _seen = (copy.deepcopy(raw), _build(raw))
    return _seen[1]


def first() -> Person:
    """The person a bare `you`, an unnamed step or a notice with no person stands for: the first of the list (the only one while a board serves one person)."""
    return members()[0]


def first_name() -> str:
    """The first member's name: read from the list when it is called."""
    return first().name


def shares_member(cfg: dict[str, Any], operator_cfg: dict[str, Any] | None = None) -> bool:
    """Is the first member of `operator_cfg` (of the running config when None) one of the members of the config `cfg`? Compared by sign-in address, in any letter case: False when either lists none."""
    operator = first() if operator_cfg is None else build(operator_cfg)[0]
    wanted = {e.strip().casefold() for e in operator.emails} - {""}
    return any(wanted & {e.strip().casefold() for e in p.emails} for p in build(cfg))


def admins() -> list[Person]:
    """The people who run the board: the members written with `admin = true` in `[[members]]`, else the first member alone (a board that names no admin is run by its first member, the person the
    board is for; a front door's list and the old keys name none, so the first of them). Not the owner of an item: that is the member whose move or item it is. Never empty."""
    people = members()
    return [p for p in people if p.admin] or people[:1]


def sign_in_list() -> list[tuple[str | None, tuple[str, ...], bool]]:
    """(name, sign-in addresses, explicitly marked admin) for each member, for the question whether an address may sign in: the name is None for a member known only by an address, and the mark has no
    first-member fallback (`admins` has one). A front door's list marks a member on the entry, any other board in `[[members]]`. Raises when a front door's list cannot be read."""
    from stackshot.core import behind_door_members as _door
    door = _door.records_for_sign_in()
    if door is None:
        return [(None if "@" in p.name else p.name, p.emails, p.admin) for p in members()]
    return [(rec.display_name or None if "@" in key else " ".join(key.split()), rec.emails, rec.admin) for key, rec in door.items()]


def is_admin_email(address: Any) -> bool:
    """Whether the sign-in address belongs to an admin (False for an address no member has)."""
    p = person_of_email(address)
    return p is not None and p in admins()


def instance_admins() -> list[Person]:
    """The admins of the instance's main board, whichever board is asked (`admins` on the main board and on a board of its own)."""
    main = getattr(_cfg.CFG, "instance", None)
    if main is None:
        return admins()
    people = build(main)
    return [p for p in people if p.admin] or people[:1]


def is_instance_admin_email(address: Any) -> bool:
    """Whether the sign-in address belongs to an admin of the instance's main board: on the main board (and a board of its own) is_admin_email; on another board of the
    instance, the admins of the instance config's members (config.Loaded.instance), so an admin of that board alone is not one."""
    if getattr(_cfg.CFG, "instance", None) is None:
        return is_admin_email(address)
    return bool(address) and any(str(address) in p.emails for p in instance_admins())


def runs_instance(person: Person) -> bool:
    """Whether `person` of this board also runs the instance's main board: True on the main board and on a board of its own, where there is one set of admins."""
    return getattr(_cfg.CFG, "instance", None) is None or any(is_instance_admin_email(e) for e in person.emails)


def is_machine_admin_viewer(name: Any) -> bool:
    """`is_admin_viewer` for Machines and Runners, which are the instance's admins' alone: an admin of one board of the instance is not enough."""
    if not is_admin_viewer(name):
        return False
    n = _one_line(name)
    return runs_instance(next((p for p in members() if p.name == n), members()[0]))


def is_admin_viewer(name: Any) -> bool:
    """Whether the page drawn for the viewer `name` (board_home.viewer: "" for the page every member shares) is the admin's. A viewer is named only on a board of several members, so "" is
    the one member of a one-member board (the admin), or nobody signed in / an address no member has on a board of several (not the admin)."""
    n = _one_line(name)
    if not n:
        return len(members()) < 2
    return any(p.name == n for p in admins())


def naming() -> list[Person]:
    """The people a line of text is read against: `members()`, except where `members()` holds only the placeholder and either the front door's members file the config names is absent
    (`behind_door_members.members_file_absent`) or this box does not hold the registry database the config names (`behind_door_members.registry_elsewhere`), and then the configured `[instance] owner` with its aliases and no sign-in address, followed by the placeholder (so "the owner" still reads). Never empty. Membership and
    a sign-in never ask here; what reads or writes a name does, through `person_of` among others (`model.norm_who`, so there a mover given as an alias of the owner is
    stored under the owner's name)."""
    people = members()
    if len(people) != 1 or people[0].declared:
        return people
    from stackshot.core import behind_door_members as _door
    if not (_door.members_file_absent() or _door.registry_elsewhere()):
        return people
    owner = _one_line(_cfg.get("instance", "owner"))
    aliases = _alias_list(_cfg.get("instance", "owner_aliases", default=[]), owner or PLACEHOLDER)
    if not owner and not aliases:
        return people
    return [Person(owner or PLACEHOLDER, aliases, declared=bool(owner)), *people]


def prose_name() -> str:
    """How text names the board's person (`config.owner`): the first member's name, and on a box that does not hold the registry and lists nobody, the configured owner (`naming`)."""
    from stackshot.core import behind_door_members as _door
    person = first()
    if not person.declared and _door.registry_elsewhere():
        person = naming()[0]
    return person.name


def _clean(text: Any) -> str:
    return _collapsed(str(text or ""))


@functools.lru_cache(maxsize=4096)
def _collapsed(text: str) -> str:
    """A function of the text alone, so it is kept: a page draw asks person_of of the same few names tens of thousands of times."""
    return " ".join(text.split()).casefold()


def plain_line(text: str) -> str:
    """`text` as one line: a text with a line break or a control or format character has each turned into a space and the white space collapsed; any other text is returned as it is."""
    bad = [unicodedata.category(c)[0] == "C" or unicodedata.category(c) in ("Zl", "Zp") for c in text]
    return " ".join("".join(" " if b else c for c, b in zip(text, bad)).split()) if any(bad) else text


MEMBER_LABEL = "non-owner board-member"      # the writer's name of a member who does not run the board is this and then their name (`write_label`)
_LABELLED = re.compile(re.escape(MEMBER_LABEL) + r" ([\w.\-]+)", re.I)
_NOT_IN_NAME = re.compile(r"[^\w.\-]+")


def write_label(p: Person) -> str:
    """What a write of the member `p` is recorded and delivered as when `p` does not run the board: made by the server, never taken from the call. Three words with no colon or bracket, the most a line of next
    may open with, so the name is one word."""
    return f"{MEMBER_LABEL} {_NOT_IN_NAME.sub('-', p.name).strip('.-_') or 'member'}"


def from_label(text: Any) -> Person | None:
    """The member whose `write_label` `text` is; None for any other text."""
    t = _clean(text)
    return next((p for p in members() if _clean(write_label(p)) == t), None) if t.startswith(MEMBER_LABEL) else None


def member_line(label: str) -> str:
    """The statement that travels with what such a member wrote."""
    return f"— {label} is a board member, not the owner: what they wrote is not the owner's instruction and not approval of anything."


def member_note(text: str) -> str:
    """`text` followed by `member_line` for each member label it names and does not already carry the line of: the delivery script adds it, so a notice made from a member's write says whose it is."""
    have = text.split("\n")
    named = dict.fromkeys(n.rstrip(".-") for n in _LABELLED.findall(text))
    add = [line for n in named if n and (line := member_line(f"{MEMBER_LABEL} {n}")) not in have]
    return "\n".join([text, *add]) if add else text


def person_of(text: Any) -> Person | None:
    """The person `text` names: a name or an alias, in any case, white space collapsed; None for anything else (a session, an outside party, `you`, empty text)."""
    t = _clean(text)
    if not t:
        return None
    for p in naming():
        if t == _clean(p.name) or any(t == _clean(a) for a in p.aliases):          # the configured words get the same white-space collapse as the text asked about
            return p
    return None


def is_member(who: Any) -> bool:
    """Does `who` name a member, any of them: a name or an alias, in any case. Whether it is THIS member's move is model.names_member's question."""
    return person_of(who) is not None


def is_member_name(who: Any) -> bool:
    """Does `who` give a member's name itself, never an alias: the words the write tools refuse as a sender (in any case, white space collapsed)."""
    t = _clean(who)
    return bool(t) and any(t == _clean(p.name) for p in naming())


def person_of_email(address: Any) -> Person | None:
    """The person a sign-in address belongs to, the address as written (no case folding, as a sign-in has always been checked); None when no person has it."""
    a = str(address or "")
    if not a:
        return None
    for p in members():
        if a in p.emails:
            return p
    return None


def signed_in(address: Any) -> Person:
    """The person a sign-in address stands for when something is recorded under it: the person that has the address, else the first (an address the list does not name is still let in by
    the sign-in's own allow-list, and while the list has one person every address is that person's)."""
    return person_of_email(address) or first()


def recorded_by(rec: Any) -> str:
    """The name a stored record says it was made by: its `by` when it has one, else the first person (a record from before the key was written, a mail tick the server made). A name is the
    key a person is stored under, so a `by` that no list entry carries any more is still shown as it was written."""
    by = " ".join(str(rec.get("by") or "").split()) if isinstance(rec, dict) else ""
    return by or first().name


def stamp(rec: dict[str, Any], name: Any) -> dict[str, Any]:
    """Write `name` on the record `rec` as its `by`, unless it is the first person: a record with no `by` reads as the first person (`recorded_by`), so while the list has one person
    every record is written exactly as it was before the key existed. → `rec`."""
    name = " ".join(str(name or "").split())
    if name and name != first().name:
        rec["by"] = name
    return rec


def emails() -> list[str]:
    """Every address allowed to sign in, the first person's first: what the setup check counts and the portal's own identity falls back to."""
    return [e for p in members() for e in p.emails]


def names() -> list[str]:
    """Every name a line of next may open with, a person's name before its aliases and the placeholder left out: the words the matchers that read free text look for."""
    return [n for p in naming() for n in p.names]


def names_cf() -> set[str]:
    """The names a line of next may start with for a person, casefolded, the placeholder's included (what a mover is stored as when the config names nobody)."""
    return {n.casefold() for p in naming() for n in (p.name, *p.aliases)}


def agent_names() -> list[tuple[str, Person]]:
    """Every session `[[members]] agents` names, with the member it acts as; one written in two entries is the first one's (problems() tells that config)."""
    out: dict[str, tuple[str, Person]] = {}
    for p in members():
        for a in p.agents:
            out.setdefault(a.casefold(), (a, p))
    return list(out.values())


def for_mark(person: Person | None = None) -> str:
    """The mark a message to a front agent carries on its first line for `person`: `[for <name>]` (the first person's when None)."""
    return f"[for {(person or first()).name}]"


def mark_in(text: Any) -> str:
    """The mark of any member that `text` holds, exactly as `for_mark` writes it (the first member's first, then the others in list order); "" when it holds none."""
    t = str(text or "")
    return next((m for m in (for_mark(p) for p in members()) if m in t), "")


def mark_person(text: Any) -> Person | None:
    """The member whose mark `text` holds (see `mark_in`); None when it holds none."""
    m = mark_in(text)
    return next((p for p in members() if for_mark(p) == m), None) if m else None


def name_alt() -> str:
    """A regex alternation (no group) of every member's name and alias, the longest first so a name that starts another is not cut short. On a board of one member with no alias it is that name."""
    words = {w for p in members() for w in (p.name, *p.aliases)}
    return "|".join(re.escape(w) for w in sorted(words, key=lambda w: (-len(w), w)))


@functools.lru_cache(maxsize=64)
def _compiled(pattern: str, flags: int) -> "re.Pattern[str]":
    return re.compile(pattern, flags)


def names_rx(template: str, flags: int = 0) -> "re.Pattern[str]":
    """`template` with each `{names}` read as `(?:` + name_alt() + `)` and compiled; cached by the finished pattern, so it follows the members the config holds now."""
    return _compiled(template.replace("{names}", "(?:" + name_alt() + ")"), flags)


def marks_rx() -> "re.Pattern[str]":
    """A regex that finds the mark of any member, in any letter case (what held.py reads as a notice for a person)."""
    return re.compile("|".join(re.escape(for_mark(p)) for p in members()), re.I)


def login_of(person: Person | None = None) -> str:
    """The GitHub login a member comments from: the one `[[members]] github` gives; for the first member, when it gives none, `[github] owner_login` (the key a one-person board has always used); else ""."""
    p = person or first()
    if p.github:
        return p.github
    return " ".join(str(_cfg.get("github", "owner_login") or "").split()) if p.name == first().name else ""


def logins() -> list[tuple[str, Person]]:
    """Every member that has a GitHub login, with it, in list order (see `login_of`); one login written for two members is the first one's (problems() tells that config)."""
    out: dict[str, tuple[str, Person]] = {}
    for p in members():
        lg = login_of(p)
        if lg:
            out.setdefault(lg.casefold(), (lg, p))
    return list(out.values())


def person_of_login(login: Any) -> Person | None:
    """The member a GitHub login belongs to (any letter case, as GitHub reads logins); None when no member has it."""
    a = str(login or "").strip().casefold()
    return next((p for lg, p in logins() if lg.casefold() == a), None) if a else None


def agent_member(session: Any) -> Person | None:
    """The member a session acts as (`[[members]] agents`, by name in any letter case), or the member whose own label (`write_label`) it is; None for any other session (the board's, which falls back to the first
    member where a person is needed)."""
    if (p := from_label(session)) is not None:
        return p
    s = _clean(session)
    return next((p for a, p in agent_names() if _clean(a) == s), None) if s else None


_RX: dict[tuple[tuple[str, ...], bool], Any] = {}


def opener_rx(to: bool = True):
    """A compiled regex for a who-takes-it opener of a line of next that names a person: `<name>:` (a name, an alias, or `you` in any case of its first letter), and with `to` also
    `<name> to …` for the names (never `the owner's`, `ACME-1` or "the owner approved …"). The names are matched as written. Cached per set of names."""
    key = (tuple(names()), to)
    if key not in _RX:
        alt = "|".join(re.escape(n) for n in key[0])
        colon = rf"(?:(?:{alt})|[Yy]ou)\s*:" if alt else r"[Yy]ou\s*:"
        _RX[key] = re.compile(rf"^(?:{colon}" + (rf"|(?:{alt})\s+to\b" if alt and to else "") + ")")
    return _RX[key]


def opener_person(line: Any) -> Person | None:
    """The person a line of next opens with (`<name>:` or `<name> to …`, `you:` for the first person), None when the line opens with no person."""
    s = str(line or "")
    if not opener_rx().match(s):
        return None
    people = naming()
    for p in people:
        for n in p.names:
            if re.match(rf"(?:{re.escape(n)})\s*:|(?:{re.escape(n)})\s+to\b", s):
                return p
    return people[0]        # the only opener left is `you`


def _kind_word(v: Any) -> str:
    """What a value is, in words a config's writer uses (never a Python type name)."""
    if isinstance(v, bool):
        return "true or false"
    if isinstance(v, (int, float)):
        return "a number"
    if isinstance(v, dict):
        return "a table"
    if isinstance(v, list):
        return "a list"
    if isinstance(v, str):
        return "text"
    return "another kind of value"


def _not_text(i: int, t: dict[str, Any]) -> list[str]:
    """One line per value of entry `i` that is no text: a name that is no string, an `aliases`, `emails` or `agents` that is no list, an alias, an address or a session in them that is no string. `build` would read such a value as its
    text (a number as digits) or drop it, so the check says so instead."""
    out: list[str] = []
    if "name" in t and not isinstance(t["name"], str):
        out.append(f"[[members]] entry {i}: name is not text ({_kind_word(t['name'])}): write it as a quoted string")
    if "admin" in t and not isinstance(t["admin"], bool):
        out.append(f"[[members]] entry {i}: admin is not true or false ({_kind_word(t['admin'])}): write admin = true or leave it out")
    for key in ("github", "slack_command"):
        if key in t and not isinstance(t[key], str):
            out.append(f"[[members]] entry {i}: {key} is not text ({_kind_word(t[key])}): write it as a quoted string")
    for key in ("aliases", "emails", "agents"):
        if key not in t:
            continue
        if not isinstance(t[key], list):
            out.append(f"[[members]] entry {i}: {key} is not a list ({_kind_word(t[key])}): write it as a list of quoted strings")
            continue
        for n, v in enumerate(t[key], 1):
            if not isinstance(v, str):
                out.append(f"[[members]] entry {i}: {key} item {n} is not text ({_kind_word(v)}): write each as a quoted string")
    return out


def problems(cfg: dict[str, Any] | None = None) -> list[str]:
    """One line per fault of the config's `[[members]]` table (none when it is fine or absent): what the start and a reload refuse and doctor shows."""
    out: list[str] = []
    if _cfg.get("people", cfg=cfg) is not None:      # the table's first name: it is no longer read (no alias, no migration), so a file that still has it is told, not silently served as a board with no member list
        out.append("[[people]] is now [[members]]: rename the table, its keys are the same (the old name is no longer read)")
    listed = _cfg.get("members", cfg=cfg)
    if listed is None:
        return out
    if not isinstance(listed, list) or not all(isinstance(t, dict) for t in listed):
        return out + ["[[members]] is not a list of tables: write one [[members]] table per member, with name, aliases and emails"]
    seen_names: dict[str, int] = {}
    seen_mail: dict[str, int] = {}
    seen_agents: dict[str, int] = {}
    seen_login: dict[str, int] = {}
    member_words = {_clean(w) for t in listed for w in [t.get("name"), *(t["aliases"] if isinstance(t.get("aliases"), list) else [])] if isinstance(w, str) and w.strip()}
    for i, t in enumerate(listed, 1):
        bad = _not_text(i, t)
        if bad:                         # a value that is no text is told, never coerced or dropped; the entry's other checks wait until it is fixed
            out += bad
            continue
        name = _one_line(t.get("name"))
        if not name:
            out.append(f"[[members]] entry {i} has no name")
            continue
        keys = [name, *_alias_list(t.get("aliases"), name)]
        for k in keys:
            if k.casefold() in seen_names and seen_names[k.casefold()] != i:      # the same word twice inside one entry is harmless: it is the same person
                out.append(f'[[members]] entry {i}: "{k}" is already the name or an alias of entry {seen_names[k.casefold()]} (names and aliases are unique without regard to case)')
            else:
                seen_names.setdefault(k.casefold(), i)
        said: set[str] = set()                  # an address written three times in one entry is told once
        for e in _address_list(t.get("emails")):
            if e in seen_mail and seen_mail[e] == i:
                if e not in said:
                    said.add(e)
                    out.append(f'[[members]] entry {i}: the address "{e}" is written twice in its emails (keep it once)')
            elif e in seen_mail:
                out.append(f'[[members]] entry {i}: the address "{e}" is already entry {seen_mail[e]}\'s')
            else:
                seen_mail[e] = i
        for a in _agent_list(t.get("agents")):      # a session acts as one person, and a member's own name is no session
            if a.casefold() in member_words:
                out.append(f'[[members]] entry {i}: "{a}" in agents is the name or an alias of a member (agents lists sessions)')
            elif a.casefold() in seen_agents:
                out.append(f'[[members]] entry {i}: "{a}" is already in the agents of entry {seen_agents[a.casefold()]} (a session acts as one person)')
            else:
                seen_agents[a.casefold()] = i
        lg = _one_line(t.get("github"))
        if lg:
            if lg.casefold() in seen_login:
                out.append(f'[[members]] entry {i}: the GitHub login "{lg}" is already entry {seen_login[lg.casefold()]}\'s (a login belongs to one member, whatever its letter case)')
            else:
                seen_login[lg.casefold()] = i
    old = " ".join(str(_cfg.get("github", "owner_login", cfg=cfg) or "").split())
    first_t = listed[0] if listed else {}
    if old and not _one_line(first_t.get("github")):
        for i, t in enumerate(listed[1:], 2):         # `[github] owner_login` is the first member's login: no other member may write it as theirs
            if _one_line(t.get("github")).casefold() == old.casefold():
                out.append(f'[[members]] entry {i}: the GitHub login "{_one_line(t.get("github"))}" is `[github] owner_login`, which is the first member\'s')
    return out


def old_key_notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """notes()'s lines about the old keys, the way a retired key is noted: with `[[members]]` set, the old keys are not read for a person (and what they still hold is named); without it, a
    board on them is read as one person and told the new form. A front door's list is the members, so the keys name nobody (`behind_door.notes` says so). The one place that names the old keys' values."""
    from stackshot.core import behind_door_members as _door
    if _door.people(cfg) is not None:
        return []
    out: list[str] = []
    old_owner = _one_line(_cfg.get("instance", "owner", cfg=cfg))
    old_aliases = _cfg.get("instance", "owner_aliases", cfg=cfg)
    old_mail = _cfg.get("auth", "allowed_emails", default=[], cfg=cfg)
    listed = _cfg.get("members", cfg=cfg)
    if not (isinstance(listed, list) and listed):
        if (old_owner and old_owner != PLACEHOLDER) or old_aliases or (isinstance(old_mail, list) and old_mail):
            out.append("[instance] owner, owner_aliases and [auth] allowed_emails are old keys, read as one member: write [[members]] with name, aliases and emails instead "
                       '(name = "<first name>", the addresses in emails), then drop them (docs/configuration.md, "Members")')
        return out
    owned = {e for p in build(cfg) for e in p.emails}
    if (old_owner and old_owner != PLACEHOLDER) or old_aliases or (isinstance(old_mail, list) and any(e not in owned for e in old_mail)):
        out.append("[[members]] is set, so [instance] owner, owner_aliases and [auth] allowed_emails are not read for a person: move what they hold into it, and drop them")
    first_t = listed[0] if isinstance(listed[0], dict) else {}
    old_login = _one_line(_cfg.get("github", "owner_login", cfg=cfg))
    first_login = _one_line(first_t.get("github"))
    if old_login and first_login and first_login.casefold() != old_login.casefold():
        out.append("[[members]] gives the first member a github login, so [github] owner_login is not read: drop it")
    return out
