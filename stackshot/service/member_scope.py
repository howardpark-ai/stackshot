"""member_scope.py: which sessions a caller may name.

The fleet's session list, the transcripts on the server box and the push to a session are shared by every board of an instance. A caller who is no admin of the instance reaches
through this board only the board's own sessions: the agents its roster places on it, written as a name, an alias, a transcript id or a permanent id. A message goes to
no other (service/messaging.py), a quote is looked up in no other's transcript (service/gates.py), no other is listed (web/tools/sessions.py) and the board does not say
it holds one (web/routes/door_owns.py). A cloud session id (cse_) is in no roster, so it is never one of them.

`restricted(who)` says whether `who` is held to this. `who` is the signed-in identity as `oauth._who` answers it, or `machine:<name>` for a call a machine token made. The
instance's admin, an agent signed in by its key, a machine token that records no member or an admin, the server's own sends and a board with auth off are not held.

A service module: imports point down only."""
from __future__ import annotations

import contextvars
import sys
from typing import Any

from stackshot.core import members as _members
from stackshot.fleet import sessions_registry as _sr
from stackshot.projects import roster_read as _roster_read
from stackshot.service import jobs as _jobs

# the signed-in identity of the tool call in hand (web/middleware.py sets it), for what looks a session up far below the tool
CALLER: contextvars.ContextVar[str] = contextvars.ContextVar("caller", default="")
SERVER, AGENT, MACHINE = "server", "agent:", "machine:"      # what an identity that is no person's reads (oauth.AGENT_LABEL, service/wait_gates.py, web/routes/client_api.py)


def restricted(who: str) -> bool:
    """Whether `who` reaches only this board's own sessions (the module's docstring)."""
    if not who or who == SERVER or who.startswith(AGENT):
        return False
    admins = _members.instance_admins()
    if who.startswith(MACHINE):
        member = _jobs._rights(who.removeprefix(MACHINE))[0]
        return bool(member) and member.casefold() not in {n.casefold() for p in admins for n in (p.name, *p.aliases)}
    return not (_members.is_instance_admin_email(who) or any(who == p.name and not p.emails for p in admins))      # a person with no address signs in by name


def own_names() -> frozenset[str]:
    """The names and aliases of this board's own sessions. A roster that cannot be read gives none, with one line: nothing is then anyone's to reach."""
    try:
        roster = _roster_read.load_roster()
        return frozenset(n for name, e in roster.entries.items() if e.board == roster.board for n in (name, *e.aliases))
    except Exception as e:  # noqa: BLE001
        print(f"member scope: roster unread: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return frozenset()


def own(ref: Any) -> bool:
    """Whether `ref` (a name, an alias, a transcript id or a permanent id) is one of this board's own sessions. The session registry says whose an id is; an id it
    does not hold is judged by the name the heartbeat gives it."""
    ref, names = str(ref or "").strip(), own_names()
    if ref in names:
        return True
    sid = _sr.resolve(ref)
    if sid:
        return any(n in names and _sr.resolve(n) == sid for n in _sr.names_of(sid))
    row = dict.get(_sr._sessions_index(), ref)
    return bool(row) and row.get("name") in names


def own_rows(index: Any) -> Any:
    """The heartbeat index (`sessions_registry._sessions_index`) with the rows of this board's own sessions alone."""
    names = own_names()
    mine = _sr._Index({k: v for k, v in index.items() if v.get("name") in names})
    mine.unreadable = index.unreadable
    return mine


def caller_may_name(ref: Any) -> bool:
    """Whether the caller of the tool call in hand may name the session `ref`."""
    return not restricted(CALLER.get()) or own(ref)
