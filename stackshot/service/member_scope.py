"""member_scope.py: which sessions a caller may name.

The fleet's session list, the transcripts on the server box and the push to a session are shared by every board of an instance. A caller who is no admin of the instance reaches
through this board only the board's own sessions: the agents its roster places on it, written as a name, an alias, a transcript id or a permanent id. Such a caller sends no message (service/messaging.py), save between the two agents of their VM (`vm_pair`) and from their own sign-in to their own cos back (`own_back`); a quote is looked up in no other's transcript (service/gates.py), no other is listed (web/tools/sessions.py) and the board does not say
it holds one (web/routes/door_owns.py). What their machine reads from the server (`GET /client/<read>`, service/client_reads.py) carries this board's own sessions, agents and projects alone. Such a caller writes only under their own name (`may_send_as`), and an item they write names no other board's session (`foreign`, service/gates.py). A cloud session id (cse_) is in no roster, so it is never one of them.
What such a caller's machine token may write through the client API is judged in web/routes/client_api.py (`_held_refusal`), by the functions here. The pass of a key approved with
`--member` (service/caller_pass.py) is judged as a machine token of that member, under the name `machine:pass:<fingerprint>`.

`restricted(who)` says whether `who` is held to this, and it is the one answer to that: service/member_sources.py asks it too. `who` is the signed-in identity as `oauth._who` answers it, or `machine:<name>`
for a call a machine token made. Held: a member who is no admin of the instance, an agent signed in by its key and listed as such a member's (`[[members]] agents`), a machine token or a key pass that records such a member,
an agent whose key records such a member (`agent_keys.member_of`, vm/keys.py), and a machine token or a key store that cannot be read. That last kind of agent reaches less than the board's own sessions:
its member's own alone (`_reach`), itself only when nothing else says which are theirs. Not held: the instance's admin and the agents listed as theirs, an agent no member lists, a machine token that records no member or an admin, the server's own
sends and a board with auth off.

One hold is no member's (`_board_only`): a board that serves its client API at its own name ([web] client_api_under_name) holds every machine token and key pass on a call that came in there, and each machine [vm_github] names on every call, to the
board's own sessions. The fleet's one session list, transcripts and push are every board's, and a board's own token would reach them all. A machine token held this way also opens only the client routes web/member_reach.py names (`VM_TOKEN_ROUTES`), polls, acks, has
recorded and reports the agent state of only the session names `[vm_github] sessions` gives that machine (`_assigned`, `state_names`), and reads through service/vm_reads.py.

A service module: imports point down only."""
from __future__ import annotations

import contextvars
import json
import os
import sys
from typing import Any, Callable

from stackshot.core import board_fields as _bf
from stackshot.core import boards as _boards
from stackshot.core import config as _cfg
from stackshot.core import filecache as _filecache
from stackshot.core import members as _members
from stackshot.core import passmemo as _passmemo
from stackshot.core import store as _store
from stackshot.core.store import _item_files
from stackshot.fleet import caller_keys as _keys
from stackshot.fleet import clients as _clients
from stackshot.fleet import sessions_registry as _sr
from stackshot.model import needs as _nd
from stackshot.model import nextlines as _nl
from stackshot.model import steps as _st
from stackshot.projects import project_registry as _pr
from stackshot.projects import projects as _prj
from stackshot.projects import roster_read as _roster_read
from stackshot.service import agent_keys as _agent_keys
from stackshot.service import jobs as _jobs
from stackshot.model.item import is_open, meta_of

# the signed-in identity of the tool call in hand (web/middleware.py sets it), for what looks a session up far below the tool
CALLER: contextvars.ContextVar[str] = contextvars.ContextVar("caller", default="")
# true for a tool call of a connection the front door holds to some backends (web/middleware.py sets it): the caller is held to this board's own, an admin of the instance included
OWN_ONLY: contextvars.ContextVar[bool] = contextvars.ContextVar("own_only", default=False)
# true for a call that came in on the board's client API at its own name (web/app.py BoardAddress)
BY_NAME: contextvars.ContextVar[bool] = contextvars.ContextVar("by_name", default=False)
SERVER, AGENT, MACHINE = "server", "agent:", "machine:"      # what an identity that is no person's reads (oauth.AGENT_LABEL, service/wait_gates.py, web/routes/client_api.py)


def person(who: str) -> _members.Person | None:
    """The member `who` stands for: the member an agent is listed as, else the one with that address, else the one of exactly that name, else of that name or alias."""
    if who.startswith(AGENT):
        return _members.agent_member(who.removeprefix(AGENT))
    return _members.person_of_email(who) or next((p for p in _members.members() if p.name == who), None) or _members.person_of(who)


def _admin_names() -> set[str]:
    return {n.casefold() for p in _members.instance_admins() for n in (p.name, *p.aliases)}


def _runs_instance(p: _members.Person) -> bool:
    """Whether the member `p` of this board is an admin of the instance: by an address, or by name for an entry that has none."""
    if any(_members.is_instance_admin_email(e) for e in p.emails):
        return True
    return not p.emails and p.name.casefold() in _admin_names()


def opens_sessions(viewer: str) -> bool:
    """Whether a page drawn for `viewer` (web/board_home.viewer: the member's name, "" for the shared page) may link a session's view: for the instance's admin alone. "" on a board of one member is that member."""
    ps = _members.members()
    p = next((p for p in ps if p.name == viewer), None) if viewer else (ps[0] if len(ps) == 1 else None)
    return p is not None and _runs_instance(p)


def plain(name: Any) -> str:
    """`name` as two writings of one member's name are compared: single spaces, no case."""
    return " ".join(str(name or "").split()).casefold()


def has_board(member: str) -> bool:
    """Whether the member a machine token names has this board now: one of its members by name, alias or sign-in address, or an admin who runs the instance. A member registry that cannot
    be read names nobody, so no member has the board then."""
    want = plain(member)
    return any(p.declared and want in {plain(t) for t in (p.name, *p.aliases, *p.emails)} for p in (*_members.members(), *_members.instance_admins()))


def _recorded(member: str) -> _members.Person | None:
    """The person a machine token or a key records as `member`: `person`, else the one with that sign-in address in any letter case (it is kept as it was typed; `has_board` reads it so too)."""
    return person(member) or next((p for p in _members.members() if plain(member) in {plain(e) for e in p.emails}), None)


def _token_member(machine: str) -> str | None:
    """The member the clients file records for the token `machine`: "" for none, None when the file is there and cannot be read. For a key's pass (`pass:<fingerprint>`), the member
    on the key's entry (`keys approve --member`)."""
    if machine.startswith(_keys.PASS_MACHINE):
        return str((_keys.lookup_approved(machine.removeprefix(_keys.PASS_MACHINE)) or {}).get("member") or "")
    try:
        return str((json.loads(_jobs._CLIENTS.read_text(encoding="utf-8")).get(machine) or {}).get("member") or "")
    except FileNotFoundError:
        return ""
    except Exception as e:  # noqa: BLE001
        print(f"member scope: clients file unread: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return None


def _key_member(who: str) -> str | None:
    """The member the key of the agent `who` records: "" for none, None when the key store cannot be read."""
    try:
        return _agent_keys.member_of(who.removeprefix(AGENT))
    except _agent_keys.StoreError as e:
        print(f"member scope: key store unread: {e}", file=sys.stderr, flush=True)
        return None


def vm_pair(who: str, sender: str, to: str) -> bool:
    """Whether the message of the held member `who` to `to` is one between their VM's cos front and cos back, the one message of a member that reaches a session (service/messaging.py). Read from what vm/keys.py
    recorded on the two keys: `who` is signed in by the one and writes as itself, `to` holds the other, both for one member, one VM and this board, and both agents are still that member's. What the VM reports
    only narrows it: every session that goes by `to` is one its token reports. Anything that cannot be read is a no."""
    if not who.startswith(AGENT) or sender != who.removeprefix(AGENT) or not to:
        return False
    try:
        a, b = _agent_keys.live_entry(sender), _agent_keys.live_entry(to)
        if not a or not b or {a.get("side"), b.get("side")} != {"front", "back"} or b["agent"] != to:
            return False
        member, machine = a.get("member"), a.get("machine")
        if not member or b.get("member") != member or b.get("machine") != machine:
            return False
        if not (owns_agent(member, a["agent"]) and owns_agent(member, b["agent"])):
            return False
        return _runs_on(to, str(machine))
    except Exception as e:  # noqa: BLE001
        print(f"member scope: VM pair not judged: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return False


class _Board:
    """What `_token_person` answers for a token held to the board and to no member (`_board_only`): no name, and every agent of the board is one its machine runs."""
    name, aliases, agents, emails = "", (), (), ()


_BOARD: Any = _Board()


def _board_only(who: str) -> bool:
    """Whether the machine token or key pass `who` is held to this board's own whoever it names: its call came in by the board's name, or it is a machine [vm_github] names on a board that serves its client API there."""
    if not who.startswith(MACHINE):
        return False
    if BY_NAME.get():
        return True
    return _cfg.vm_token_held(who.removeprefix(MACHINE))


def board_held() -> bool:
    """Whether the caller of this write (`CALLER`) is a board-held machine token or key pass (`_board_only`)."""
    return _board_only(CALLER.get())


def _assigned(name: str, machine: str) -> bool:
    """Whether [vm_github] `sessions` gives the session name `name` to `machine`, a machine [vm_github] names: the only names a board-held token polls, acks or has recorded. It is read from the board's own
    file, so no token writes it; a machine that is not named is assigned none. `sessions` is a table of one list a machine, or one list while one machine is named: with several, a list cannot say
    whose each name is, so it assigns none."""
    named, names = _cfg.VM_GITHUB_MACHINE.value(), _cfg.VM_GITHUB_SESSIONS.value()
    if isinstance(names, dict):
        names = names.get(machine)
    elif len(named) != 1:
        return False
    return bool(name) and machine in named and isinstance(names, list) and name in names


def _runs_on(name: str, machine: str) -> bool:
    """Whether a session goes by `name` and every one that does is one `machine` reports."""
    there = _clients.sessions_on(machine)
    rows = [sid for sid, v in _sr._sessions_index().items() if v.get("name") == name]
    return bool(rows) and all(sid in there for sid in rows)


def own_back(who: str, to: str) -> bool:
    """Whether the message of the held member `who` to `to` is one from a signed-in member to their own cos back, the one message of a member's own sign-in that reaches a session (service/messaging.py).
    Every answer leaves one log line. Anything that cannot be read is a no."""
    try:
        why = _not_own_back(who, to)
    except Exception as e:  # noqa: BLE001
        why = f"not judged: {e.__class__.__name__}"
    verdict = f"may not message {to[:80]!r}: {why}" if why else f"may message {to[:80]!r}, their own cos back"
    print(f"member scope: {who!r} {verdict}", file=sys.stderr, flush=True)
    return not why


def _not_own_back(who: str, to: str) -> str:
    """Why `own_back` says no, "" when it says yes. Read live: the board's kind, the key `to` holds, whose agent it is, the VM's token and the sessions that go by `to`."""
    if who.startswith((AGENT, MACHINE)):
        return "the caller is no signed-in member"
    if _cfg.board_kind() != "personal":
        return "the board is not personal"
    p, entry = person(who), _agent_keys.live_entry(to)
    if p is None or not entry or entry.get("agent") != to:
        return "no working key of this board names it"
    if entry.get("side") != "back":
        return "its key does not record the side back"
    member, machine = str(entry.get("member") or ""), str(entry.get("machine") or "")
    if not member or _recorded(member) != p:
        return "its key does not record this member"
    if not owns_agent(member, to):
        return "it is not this member's agent"
    if not machine or not (vm := _token_member(machine)) or _recorded(vm) != p:
        return "its key records no VM of this member"
    index = _sr._sessions_index()
    if index.unreadable or not _runs_on(to, machine):
        return "its sessions are not all on this member's VM"
    return ""


def restricted(who: str) -> bool:
    """Whether `who` is held to what is this board's own (the module's docstring)."""
    if not who or who == SERVER:
        return False
    if OWN_ONLY.get() and who == CALLER.get():      # the caller of this call only: what it asks about another name is answered as ever
        return True
    return _board_only(who) or held_member(who)


def closed_out(who: str) -> bool:
    """Whether `who` is refused the routes not opened to a held caller (web/app.py). Not one the board's name alone holds (`_board_only`): it is no member's, so those routes stay open to it and each answer is narrowed."""
    return restricted(who) and (held_member(who) or not _board_only(who))


def held_member(who: str) -> bool:
    """Whether `who` is a member who is no admin of the instance. `restricted` without the hold on a connection (`OWN_ONLY`): an admin on a held connection is kept to the board's own, and is no member here,
    so their message, their notice passed on and the links they had stay theirs."""
    if not who or who == SERVER:
        return False
    if who.startswith(MACHINE):
        member = _token_member(who.removeprefix(MACHINE))
        if member is None:
            return True
        if not member or member.casefold() in _admin_names():
            return False
        p = _recorded(member)
    elif who.startswith(AGENT):
        p = person(who)
        if p is None:      # a board behind a front door lists no `[[members]] agents`: the key says whose the agent is
            member = _key_member(who)
            if member is None:
                return True
            if not member or member.casefold() in _admin_names():
                return False
            p = _recorded(member)
    else:
        if _members.is_instance_admin_email(who):
            return False
        p = person(who)
    return p is None or not _runs_instance(p)


def is_board_owner(who: str) -> bool:
    """Whether the caller `who` is the board's first member, the person a bare `you` stands for: on a board of a member's own, that member, admin of the instance or not."""
    if who.startswith(MACHINE):
        member = _token_member(who.removeprefix(MACHINE))
        p = _recorded(member) if member else None
    else:
        p = person(who) if who else None
        if p is None and who.startswith(AGENT) and (member := _key_member(who)):
            p = _recorded(member)
    return p is not None and p.name == _members.first_name()


def reach(who: str) -> list[str] | None:
    """For an agent whose key records a member who is held: the writings of that member's own sessions (itself, the agents whose keys record the member, and `_member_sessions`), which
    is all of the board's it may reach. None for every other caller: no narrower than the board's own."""
    if not who.startswith(AGENT) or _key_member(who) == "" or not restricted(who):
        return None
    mine = [who.removeprefix(AGENT)]
    if not (member := _key_member(who)):
        return mine
    prev = CALLER.set("")      # what `_member_sessions` asks `own` is about the board, not about this caller
    try:
        mine += [str(k["agent"]) for k in _agent_keys.listing() if plain(k.get("member")) == plain(member)]
        mine += _member_sessions(_recorded(member))
    except Exception as e:  # noqa: BLE001
        print(f"member scope: {who} reaches no other session: {e.__class__.__name__}", file=sys.stderr, flush=True)
    finally:
        CALLER.reset(prev)
    return mine


@_passmemo.drawing()      # reads only: one build of the roster for the whole answer
def own_names(who: str = "") -> frozenset[str]:
    """The names and aliases of this board's own sessions; for a caller `reach` narrows (`who`, else the one of the tool call in hand), those of them that are their member's. A roster
    that cannot be read gives none, with one line: nothing is then anyone's to reach."""
    mine = reach(who or CALLER.get())
    try:
        roster = _roster_read.load_roster()
        return frozenset(n for name, e in roster.entries.items() if e.board == roster.board
                         and (mine is None or any(_same(x, m) for x in (name, *e.aliases) for m in mine)) for n in (name, *e.aliases))
    except Exception as e:  # noqa: BLE001
        print(f"member scope: roster unread: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return frozenset()


def own(ref: Any, who: str = "") -> bool:
    """Whether `ref` (a name, an alias, a transcript id or a permanent id) is one of this board's own sessions. The session registry says whose an id is. An id it
    does not hold is judged by the name the heartbeat gives it, and only while the registry gives that name to no session."""
    ref = str(ref or "").strip()
    return ref in (names := own_names(who)) or _own_id(ref, names, _sr._sessions_index())


def _own_id(ref: str, names: frozenset[str], index: Any) -> bool:
    sid = _sr.resolve(ref)
    if sid:
        return any(n in names and _sr.resolve(n) == sid for n in _sr.names_of(sid))
    name = str((dict.get(index, ref) or {}).get("name") or "")
    return name in names and not _sr.resolve(name)


@_passmemo.drawing()      # reads only: one build of the roster for the whole answer
def own_rows(index: Any) -> Any:
    """The heartbeat index (`sessions_registry._sessions_index`) with the rows of this board's own sessions alone."""
    names = own_names()
    mine = _sr._Index({k: v for k, v in index.items() if v.get("name") in names and _own_id(k, names, index)})
    mine.unreadable = index.unreadable
    return mine


def _known(ref: str, roster: Any = None) -> bool:
    """Whether `ref` is a session the registry or the heartbeat holds, or an agent the roster places on a board."""
    index = _sr._sessions_index()
    if _sr.resolve(ref) or ref in index or any(v.get("name") == ref for v in index.values()):
        return True
    try:
        return (roster or _roster_read.load_roster()).board_of(ref) is not None      # an agent that runs nowhere is still its board's
    except Exception as e:  # noqa: BLE001
        print(f"member scope: roster unread: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return True


def _spellings(ref: str, roster: Any) -> list[str]:
    """`ref` as written, and each name the registry, the heartbeat or `roster` (None: not read) holds that differs from it in case alone. What a held caller names is judged
    under each of them: a lookup further on may not tell them apart."""
    names = [str(v.get("name") or "") for v in _sr._sessions_index().values()]
    if roster is not None:
        names += [n for name, e in roster.entries.items() for n in (name, *e.aliases)]
    low = ref.casefold()
    return list(dict.fromkeys([ref, *_sr.spellings(ref), *(n for n in names if n.casefold() == low)]))


@_passmemo.drawing()      # reads only: one build of the roster for the whole answer
def foreign(ref: Any) -> bool:
    """Whether `ref`, in any case, is a session, and not one of this board's own."""
    ref = str(ref or "").strip()
    if not ref:
        return False
    try:
        roster = _roster_read.load_roster()
    except Exception as e:  # noqa: BLE001
        print(f"member scope: roster unread: {e.__class__.__name__}", file=sys.stderr, flush=True)
        roster = None
    return any(_known(s, roster) and not own(s) for s in _spellings(ref, roster))


def _same(ref: str, name: str) -> bool:
    return ref.casefold() == name.casefold() or bool((sid := _sr.resolve(ref)) and sid == _sr.resolve(name))


def _anothers_agent(name: str, p: _members.Person | None) -> bool:
    """Whether `name`, in any case, is an agent of this board that is not the member `p`'s: one the record lists or holds pending, or the roster places here. A record entry names the member it
    belongs to (`member`, written when their machine listed it). The front the board's record writes is one of them too, though the roster lists the name its session has now. An agent that names none is the board owner's, who is a member here only on a personal board. One listed as `p`'s (`[[members]] agents`)
    is theirs. A record or a roster that cannot be read makes every name someone else's. For a token held to the board and no member (`_BOARD`) none is."""
    if p is _BOARD:
        return False
    if p is not None and any(_same(name, a) for a in p.agents):
        return False
    try:
        if not (entries := _pr.entries()) and _pr.record_error():      # entries() answers {} for a record it cannot read
            return True
        roster = _roster_read.load_roster()
        low = {s.casefold() for s in _spellings(name, roster)}
        listed = _records_of(low, entries)
        if not listed and _bf.stored_front().casefold() not in low and not any(e.board == roster.board and low & {x.casefold() for x in (n, *e.aliases)} for n, e in roster.entries.items()):
            return False
        owner = p is not None and _cfg.board_kind() == "personal" and p == _members.first()
        return p is None or any(_members.person_of(m) != p if (m := str(a.get("member") or "")) else not owner for a in listed or [{}])
    except Exception as e:  # noqa: BLE001
        print(f"member scope: agents unread: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return True


@_passmemo.drawing()      # reads only: one build of the roster for the whole answer
def owns_agent(member: str, name: str) -> bool:
    """Whether `name` is an agent of the member `member`, as a key or a token names them: listed as theirs (`[[members]] agents`), or one this board's record or roster holds and
    `_anothers_agent` leaves to them. A name the board holds nowhere is nobody's, and so is every name while the record or the roster cannot be read. vm/keys.py and
    tools/agent_keys.py ask before a key is bound to a member."""
    p = _recorded(member)
    if p is None or _members.agent_member(name) not in (None, p) or _anothers_agent(name, p):
        return False
    if any(_same(name, a) for a in p.agents):
        return True
    try:
        roster = _roster_read.load_roster()
        spellings = _spellings(name, roster)
        return bool(_records_of({s.casefold() for s in spellings}, _pr.entries())) or any(roster.board_of(s) == roster.board for s in spellings)
    except Exception as e:  # noqa: BLE001
        print(f"member scope: agents unread: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return False


def _records_of(low: set[str], entries: dict[str, Any]) -> list[dict[str, Any]]:
    """The record entries, listed or pending, of the agents written as one of `low` (case-folded names)."""
    maps = [*(e.get("agents") or {} for e in entries.values()), *_prj._pending_all().values()]
    return [a for agents in maps for n, a in agents.items() if n.casefold() in low]


def held_names(strict: bool = False) -> tuple[frozenset[str], frozenset[str]]:
    """The sessions the open items hold: each item's mover and `then`, its `needs`, `observers` and `tell_him`, its contact and the head of each `next` line -> (the writings, case
    folded; the ids the registry gives them). One read of every item file, so a caller that asks about many names reads it once (`may_report`'s `held`). A file that cannot be read is passed
    over; with `strict` it raises, as does a folder of item files that cannot be listed (the glob would pass over it)."""
    refs: set[str] = set()
    if strict:
        for d in _store.STORE.iterdir():
            if d.is_dir() and len(d.name) == 1 and d.name.isalpha():
                os.listdir(d)
    for _gid, path in _item_files():
        try:
            item = _filecache.read_json_copy(path)
        except (OSError, ValueError):
            if strict:
                raise
            continue
        if not is_open(item):
            continue
        meta = meta_of(item)
        held = [meta.get("mover"), meta.get("then"), meta.get("contact"), *_nd._needs_of(meta), *_nd._observers_of(meta), *_nd._tell_him_of(meta),
                *(_st.opener(line) for line, _writer in _nl.resolve(meta, str(meta.get("owner") or "")))]
        refs.update(str(x) for x in held if x)
    return frozenset(x.casefold() for x in refs), frozenset(sid for x in refs if (sid := _sr.resolve(x)))


Held = Callable[[], tuple[frozenset[str], frozenset[str]]]      # `held_names`, or one reading of it


def _on_open_item(ref: str, held: Held) -> bool:
    """Whether an open item holds the session written `ref` (`held_names`; the same session under another writing counts, as `_same` judges)."""
    names, ids = held()
    return ref.casefold() in names or bool((sid := _sr.resolve(ref)) and sid in ids)


def _takes_held(sid: str, name: str, rows: dict[str, Any], p: _members.Person | None, held: Held = held_names) -> bool:
    """Whether recording (`sid`, `name`) would give a member's machine a transcript id or a name that an open item already holds and that nothing else says is the member's: not the
    machine's records, not the registry, not the record of agents (`_anothers` has refused every agent there that is not theirs)."""
    if sid and sid not in rows and not _sr.resolve(sid) and _on_open_item(sid, held):
        return True
    if not name or any(str(v.get("name") or "").casefold() == name.casefold() for v in rows.values()):
        return False
    if (known := _sr.resolve(name)) and known == _sr.resolve(sid):
        return False
    if (p is not None and any(_same(name, a) for a in p.agents)) or _records_of({name.casefold()}, _pr.entries()):
        return False
    return _on_open_item(name, held)


def lists_held(who: str, name: str) -> bool:
    """Whether listing `name` as an agent would give the held caller `who` a name an open item holds and that is not theirs already: not one their machine's records give, not the
    registry's name for a session the machine reports, not one the record of agents has (`anothers_agent` has refused every agent there that is not theirs). An agent's name is kept
    against every report (`may_report`), so listing one first would take it."""
    machine = who.removeprefix(MACHINE)
    rows = _clients.sessions_on(machine)
    if (known := _sr.resolve(name)) and any(_sr.resolve(sid) == known for sid in rows):
        return False
    return _takes_held("", name, rows, _token_person(machine))


def reports_alone(who: str, name: str) -> bool:
    """Whether the session name `name`, in any case, is reported by machines of the held caller `who`'s member alone and nothing else holds it: `post project-agent` then lists it,
    though `foreign` says yes until a roster places it here. A report counts for the member its token named when it sent that name (`by`, `clients._vouch`), and only while the token
    still names them. Nothing else holds it: no registry row has the name or a reporting id, no other board has it, no open item holds it. What cannot be read answers no."""
    p = _token_person(who.removeprefix(MACHINE))
    index = _sr._sessions_index()
    if p is None or index.unreadable or _sr.unreadable():
        return False
    rows, low = _clients.load()["sessions"], name.casefold()
    ids = {sid for sid, v in (*rows.items(), *index.items()) if str(v.get("name") or "").casefold() == low}
    if not ids or not all((r := rows.get(sid) or {}).get("member") and (by := r.get("by")) and by["name"].casefold() == low and by["member"] == p.name
                          and _token_person(by["token"]) == p for sid in ids):
        return False
    if _sr.spellings(name) or any(_sr.resolve(x) for x in (name, *ids)):
        return False
    if any(_anothers(name, sid, p) for sid in ids) or _boards.other_board_of(name):
        return False
    try:      # the readers above and below pass over a file they cannot read; a name is not handed out past one
        if unread := _boards.unread_others():
            raise OSError(": ".join(unread[0]))
        return not _on_open_item(name, lambda: held_names(strict=True))
    except Exception as e:  # noqa: BLE001
        print(f"member scope: {name} not listed, a file is unread: {e}", file=sys.stderr, flush=True)
        return False


def _anothers(name: str, sid: str, p: _members.Person | None) -> bool:
    """Whether the session name `name`, reported for the id `sid`, is someone else's than the member `p`'s: another member's name, label or listed agent, a session the registry
    holds under another id, a transcript id other than `sid` itself (a waiting line is matched by it, and a session known from a heartbeat alone has nothing else to tell it by), an
    agent of this board that is not theirs (`_anothers_agent`), or an agent another board's roster places or record writes as its front. Case tells no name apart. A roster that cannot be read makes every name someone else's."""
    if (low := name.strip().lower()) != sid.strip().lower() and _clients.UUID.match(low):
        return True
    if any(q is not None and q != p for q in (_members.person_of(name), _members.agent_member(name))):
        return True
    if name.strip().casefold().startswith(_members.MEMBER_LABEL.casefold()):      # a member's own label is taken by name in may_send_as
        return True
    if _anothers_agent(name, p) or name.casefold() in _boards.stored_fronts():
        return True
    try:
        roster = _roster_read.load_roster()
        held = _sr.resolve(sid)
        # the board's own machine restarts the board's agents: an agent the roster places here may come back under a new transcript id
        return any(roster.board_of(s) not in (None, roster.board) or _sr.resolve(s) not in (None, held) and not (p is _BOARD and roster.board_of(s) == roster.board)
                   for s in _spellings(name, roster))
    except Exception as e:  # noqa: BLE001
        print(f"member scope: roster unread: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return True


def _anothers_id(sid: str, rows: dict[str, Any], p: _members.Person | None) -> bool:
    """Whether the transcript id `sid`, reported by a member's machine whose records are `rows`, is someone else's: a session the registry holds that is none of this board's (one
    listed as the member's is taken by that list) or that goes by the name of an agent that is not theirs (`_anothers_agent`), or an id this machine holds no record of while another does, its claim lapsed or not, or lists it in its heartbeat. While a
    session file cannot be read, every id is: what would say whose it is may be in that file."""
    index = _sr._sessions_index()
    if index.unreadable or _sr.unreadable():
        return True
    held = _sr.resolve(sid)
    if held and not own(sid) and not (p and any(_sr.resolve(a) == held for a in p.agents)):
        return True
    if held and any(_anothers_agent(n, p) for n in _sr.names_of(held)):
        return True
    return sid not in rows and (sid in _clients.load()["sessions"] or sid in index)


def _theirs(sid: str, name: str, rows: dict[str, Any], p: _members.Person | None) -> bool:
    """Whether the session a member's machine reports as (`sid`, `name`) is the member's to act as; `rows` = the records of that machine. A report is the box's own word, so it counts
    for nothing when its id is another's (`_anothers_id`), or when its name, the reported one or the one on record, is one `_anothers` judges or a session's that this machine
    does not report."""
    if _anothers_id(sid, rows, p):
        return False
    elsewhere = {str(v.get("name") or "").casefold() for k, v in _sr._sessions_index().items() if k not in rows}
    return all(n.casefold() not in elsewhere and not _anothers(n, sid, p) for n in (name, str((rows.get(sid) or {}).get("name") or "")) if n)


def _reported(machine: str, p: _members.Person | None) -> list[str]:
    """The ids and names a member's token may send under out of the sessions its machine reports (`_theirs`)."""
    rows = _clients.sessions_on(machine)
    return [ref for sid, row in rows.items() if _theirs(sid, name := str(row.get("name") or ""), rows, p) for ref in (sid, name) if ref]


def _token_person(machine: str) -> _members.Person | None:
    member = _token_member(machine)
    p = _recorded(member) if member else None
    if _board_only(MACHINE + machine) and (member == "" or p is not None and _runs_instance(p)):
        return _BOARD
    return p


@_passmemo.drawing()      # reads only: one build of the roster for the whole answer
def anothers_agent(who: str, name: str) -> bool:
    """Whether `name` is an agent of this board that the held machine token `who` may not list (`_anothers_agent`)."""
    return _anothers_agent(name, _token_person(who.removeprefix(MACHINE)))


@_passmemo.drawing()      # reads only: one build of the roster for the whole answer
def agent_member_of(who: str) -> str:
    """The member an agent that the machine token `who` lists belongs to; "" for a caller who is not held."""
    p = _token_person(who.removeprefix(MACHINE)) if restricted(who) else None
    return p.name if p else ""


@_passmemo.drawing()      # reads only: one build of the roster for the whole answer
def may_take(who: str, sid: str, name: str) -> bool:
    """Whether what waits for the session `sid`, named `name`, may be handed to the machine token `who` (`machine:<name>`): a held one takes for sessions of its own alone (`_theirs`)."""
    if not restricted(who):
        return True
    machine = who.removeprefix(MACHINE)
    if _board_only(who) and not _assigned(name, machine):
        return False
    return _theirs(sid, name, _clients.sessions_on(machine), _token_person(machine))


@_passmemo.drawing()      # reads only: one build of the roster for the whole answer
def state_names(who: str) -> frozenset[str]:
    """The session names, as recorded, whose agent state a board-held machine token `who` may report (`POST /client/agent-state`): those on this server's record for its machine that it may take for (`may_take`).
    Read from the server's records, never from the push. Empty for a token that is not board-held."""
    if not _board_only(who):
        return frozenset()
    rows = _clients.sessions_on(who.removeprefix(MACHINE))
    return frozenset(name for sid, row in rows.items() if (name := str(row.get("name") or "")) and may_take(who, sid, name))


@_passmemo.drawing()      # reads only: one build of the roster for the whole answer
def may_claim(who: str, sid: str) -> bool:
    """Whether the report of the session `sid` by the machine token `who` may be written down. A held one's is not when it would take the id from someone else (`_anothers_id`); an
    id already on this machine's record moves nothing."""
    if not restricted(who):
        return True
    machine = who.removeprefix(MACHINE)
    sid = sid.strip().lower()
    rows = _clients.sessions_on(machine)
    return sid in rows or not _anothers_id(sid, rows, _token_person(machine))


@_passmemo.drawing()      # reads only: one build of the roster for the whole answer
def may_report(who: str, sid: str, name: str, held: Held = held_names) -> bool:
    """Whether the server may record what the machine token `who` says of a session: its id (`may_claim`) and its name. A held one records none under another's name, one
    that would move what is stored under it: a name another machine's record or heartbeat row has, one `_anothers` judges, or a name or id that an open item holds already
    (`_takes_held`). An agent listed as the member's keeps its name. `held`: one reading of `held_names` for a caller that asks about many sessions."""
    if not may_claim(who, sid):
        return False
    if not restricted(who):
        return True
    if _board_only(who) and not _assigned(name, who.removeprefix(MACHINE)):
        return False
    machine, sid = who.removeprefix(MACHINE), sid.strip().lower()
    p, rows = _token_person(machine), _clients.sessions_on(machine)
    if name and not (p is not None and any(_same(name, a) for a in p.agents)):
        elsewhere = [*_clients.load()["sessions"].items(), *_sr._sessions_index().items()]
        taken = {str(v.get("name") or "").casefold() for k, v in elsewhere if k not in rows and k != sid}
        if name.casefold() in taken or _anothers(name, sid, p):
            return False
    return not _takes_held(sid, name, rows, p, held)


@_passmemo.drawing()      # reads only: one build of the roster for the whole answer
def as_reported(who: str, rec: dict[str, Any], held: bool | None = None) -> dict[str, Any]:
    """`rec`, a session the machine token `who` reports, as the server writes it down. A held one's is marked `member`, which makes its word give way to a later report that is no member's
    (`clients._yield_to`), is marked `unfollowed` when the name on record is another's agent (no rename of it is followed), and loses a cloud session id (`bridge`) that another machine's report named first. A report cannot set the mark itself. `held`: `restricted(who)` where the
    caller has read it already."""
    rec = {k: v for k, v in rec.items() if k not in ("member", "unfollowed", "reporter")}
    if not (restricted(who) if held is None else held):
        return rec
    rec["member"] = True
    machine = who.removeprefix(MACHINE)
    if p := _token_person(machine):      # who the token names at this report (clients._vouch): minted again for another member, it hands them nothing
        rec["reporter"] = p.name
    rows = _clients.sessions_on(machine)
    was = str((rows.get(str(rec.get("uuid") or rec.get("sessionId") or "").strip().lower()) or {}).get("name") or "")
    if was and _anothers_agent(was, _token_person(machine)):      # the name on record is an agent's that is not theirs: a rename moves nothing stored under it
        rec["unfollowed"] = True
    if any(u not in rows for u in _clients.bridged(str(rec.get("bridge") or ""))):
        rec.pop("bridge", None)
    return rec


@_passmemo.drawing()      # reads only: one build of the roster for the whole answer
def own_lines(who: str, lines: list[dict[str, Any]]) -> list[str]:
    """The ids of the waiting inbox lines `who` may remove or hand back: a held machine token's are those addressed to a session it may take for (`may_take`)."""
    if not restricted(who):
        return [str(x["id"]) for x in lines]
    refs: set[str] = set()
    for sid, row in _clients.sessions_on(who.removeprefix(MACHINE)).items():
        name = str(row.get("name") or "")
        if may_take(who, sid, name):
            refs |= {sid, name} if _board_only(who) else {sid, name, _sr.resolve(sid) or "", *_sr.names_of(sid)}      # a board-held token's: the assigned name, no other the registry gives the id
    refs.discard("")
    return [str(x["id"]) for x in lines if any(str(x.get(k) or "") in refs for k in ("to", "uuid", "pid"))]


@_passmemo.drawing()      # reads only: one build of the roster for the whole answer
def takes_every(who: str, keys: list[str]) -> bool:
    """Whether each of `keys` is the transcript id or the name of a session on record for the machine token `who` whose lines it may take (`may_take`)."""
    mine: set[str] = set()
    for sid, row in _clients.sessions_on(who.removeprefix(MACHINE)).items():
        name = str(row.get("name") or "")
        if may_take(who, sid, name):
            mine |= {sid, name}
    return all(k in mine for k in keys)


@_passmemo.drawing()      # reads only: one build of the roster for the whole answer
def may_hold(who: str, key: str) -> bool:
    """Whether `who` may hold or release the inbox of the session `key` names: a held one, only of a session they may send as, so of no other session of this board."""
    return not restricted(who) or may_send_as(who, key)


@_passmemo.drawing()      # reads only: one build of the roster for the whole answer
def may_send_as(who: str, sender: str) -> bool:
    """Whether `who` may send under the label `sender`. A caller who is not held may use any. A held one uses their own: their name or an alias, an agent listed as theirs, the agent's own name for a key,
    a session their machine reports for a token (unless its id or name is another's), or a cloud session id that neither the registry nor the heartbeat holds."""
    if not restricted(who):
        return True
    ref = sender.strip()
    mine: list[str] = [who.removeprefix(AGENT)] if who.startswith(AGENT) else []
    p = None
    if who.startswith(MACHINE):
        machine = who.removeprefix(MACHINE)
        p = _token_person(machine)
        mine += _reported(machine, p)
    else:
        p = person(who)
    if p is not None and p is not _BOARD:
        if ref.casefold() in {n.casefold() for n in (p.name, *p.aliases, _members.write_label(p))}:      # the label is what the server puts for a signed-in member's writes (web/middleware.py)
            return True
        mine += p.agents
    return any(_same(ref, n) for n in mine) or (ref.startswith("cse_") and not _known(ref))


@_passmemo.drawing()      # reads only: one build of the roster for the whole answer
def may_prompt(who: str, session: str) -> bool:
    """Whether `who` may raise or clear the terminal prompt of `session`, repoint what it holds or mark a recycle on an item it holds. A held machine token's is a session its machine reports or an agent listed as theirs: not a name of
    the member's own, and no cloud session id the server does not hold, both of which `may_send_as` takes."""
    if not restricted(who):
        return True
    machine = who.removeprefix(MACHINE)
    p = _token_person(machine)
    return any(_same(session, n) for n in [*(p.agents if p else ()), *_reported(machine, p)])


def _former(machine: str, p: _members.Person | None) -> list[str]:
    """The names the sessions of a member's machine went by before their last rename (the record's `previous_name`): one that no session outside the machine goes by now, and that
    `_theirs` would take from the machine."""
    rows = _clients.sessions_on(machine)
    elsewhere = {str(v.get("name") or "").casefold() for k, v in (*_clients.load()["sessions"].items(), *_sr._sessions_index().items()) if k not in rows}
    return [was for sid, row in rows.items() if (was := str(row.get("previous_name") or "")) and was.casefold() not in elsewhere and _theirs(sid, was, rows, p)]


@_passmemo.drawing()      # reads only: one build of the roster for the whole answer
def may_end_wait(who: str, session: str) -> bool:
    """Whether a report from the machine token `who` may end a wait on an item `session` holds: a session it may prompt (`may_prompt`), or the name one of its sessions had before a
    rename (`_former`), which the items written before the rename still carry."""
    if may_prompt(who, session):
        return True
    machine = who.removeprefix(MACHINE)
    return any(_same(session, n) for n in _former(machine, _token_person(machine)))


def _machines_of(p: _members.Person) -> list[str]:
    """The machine tokens that record the member `p`; none when the clients file cannot be read."""
    try:
        doc = json.loads(_jobs._CLIENTS.read_text(encoding="utf-8"))
        return [m for m, v in doc.items() if (named := str((v or {}).get("member") or "")) and _recorded(named) == p]
    except FileNotFoundError:
        return []
    except Exception as e:  # noqa: BLE001
        print(f"member scope: clients file unread: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return []


def _sessions_of(who: str) -> list[str]:
    """The names and ids of the own sessions of the held caller `who`, a signed-in member or an agent by its key: the agent itself, the agents listed as the member's (`[[members]]
    agents`, and the record's `member`), and what each of their machines reports, under its name now or before its last rename."""
    mine = [who.removeprefix(AGENT)] if who.startswith(AGENT) else []
    return mine + _member_sessions(person(who))


def _member_sessions(p: _members.Person | None) -> list[str]:
    """The sessions that are the member `p`'s by what the board holds: listed as theirs, recorded with them, or reported by a machine of theirs."""
    if p is None:
        return []
    mine = list(p.agents)
    maps = [*(e.get("agents") or {} for e in _pr.entries().values()), *_prj._pending_all().values()]
    mine += [n for agents in maps for n, a in agents.items() if (m := str(a.get("member") or "")) and _members.person_of(m) == p and not _anothers_agent(n, p)]
    for machine in _machines_of(p):
        mine += [*_reported(machine, p), *_former(machine, p)]
    return mine


@_passmemo.drawing()      # reads only: one build of the roster for the whole answer
def members_session(ref: str) -> bool:
    """Whether `ref` (a session's name or id) is a session of a member who is no admin of the instance: what a server pass, which has no caller to judge, asks about the session it is about to tell."""
    ref = str(ref or "").strip()
    if not ref:
        return False
    refs = [ref]
    if not _sr.resolve(ref):      # an id the session registry does not hold: the name the heartbeat gives it too
        refs.append(str((dict.get(_sr._sessions_index(), ref) or {}).get("name") or ""))
    held = [p for p in _members.members() if not _runs_instance(p)]
    try:
        keyed = _agent_keys.listing() if held else []      # an agent may be the member's by its key's record alone (`reach`)
    except _agent_keys.StoreError as e:
        print(f"member scope: key store unread: {e}", file=sys.stderr, flush=True)
        return True
    theirs = [(str(k["agent"]), _recorded(str(k["member"]))) for k in keyed if k.get("member")]
    return any(_same(r, n) for p in held for n in (*_member_sessions(p), *(agent for agent, whose in theirs if whose == p)) for r in refs if r)


@_passmemo.drawing()      # reads only: one build of the roster for the whole answer
def may_rule(who: str, recipient: str) -> bool:
    """Whether `who` may rule a notice delivered to `recipient` (one session's name, or several with commas): a caller who is not held may rule any; a held one a notice whose every
    recipient is a session of their own (`_sessions_of`). A ruling can release the items that wait on the notice's anchor, so no other member's notice is theirs to rule."""
    if not restricted(who):
        return True
    to = [t.strip() for t in recipient.split(",") if t.strip()]
    mine = _sessions_of(who)
    return bool(to) and all(any(_same(t, n) for n in mine) for t in to)


def members_item(member: str, mover: str, holder: str) -> bool:
    """Whether an item is the held caller `member`'s: its stored `mover` names them; when it names no member, `holder`, the session its notices go to, is one of their own (`_sessions_of`)."""
    if _members.is_member(mover):
        p = person(member)
        return p is not None and _members.person_of(mover) == p
    return bool(holder) and any(_same(holder, n) for n in _sessions_of(member))


def own_name_of(who: str) -> str:
    """What a refusal tells `who` to send as; "" when the member list has no name for them."""
    if who.startswith(AGENT):
        return who.removeprefix(AGENT)
    if who.startswith(MACHINE):
        who = _token_member(who.removeprefix(MACHINE)) or ""
    p = person(who) if who else None
    return p.name if p else ""


def caller_may_name(ref: Any) -> bool:
    """Whether the caller of the tool call in hand may name the session `ref`."""
    return not restricted(CALLER.get()) or own(ref)
