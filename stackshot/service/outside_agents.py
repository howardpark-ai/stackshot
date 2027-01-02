"""outside_agents.py: the agents a member brings from outside the instance (a chat app, an assistant of another maker): who a tool call that names one may be, and the calls of their record.

An outside agent has no board, no session and no key. It reaches the tools through its member's own sign-in, so that sign-in is the proof: inside it the name a write gives is the member's own word for which
of their agents is writing, and outside it the name proves nothing. The record (registry/outside_agents.py) says whose a name is; the docs page is docs/outside-agents.md.

    writer(tool, args, who, labelled)     the outside agent a tool call is written by, or None; a ToolError and one `outside_agent_refused` access-log line for a name the caller may not write under
    VIA, via()                            the one of the call in hand, held by web/middleware.py `_AgentKeys` (`written_by`) for the length of the call: what service/writes.py and service/messaging.py stamp
    post(machine, body)                   `client.py post outside-agent put|end` (POST /client/outside-agent)
    listing(machine)                      `client.py get outside-agents` (GET /client/outside-agents)

A name the instance itself has (`_inside`: an agent's, a session's, a member's) is theirs whatever the record says: a name taken inside after it was registered leaves the
record without effect. A record that cannot be read, or a roster that cannot, leaves every name unregistered, and the call is then judged as it was before there was a record."""
from __future__ import annotations

import contextlib
import contextvars
import datetime as dt
import json
import re
import sys
import unicodedata
from typing import Any, Iterator

from stackshot.core import access_log as _access
from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.core.instance import NAME
from stackshot.fleet import sessions_registry as _sr
from stackshot.model import model_guards as _guards
from stackshot.registry import connect as _connect
from stackshot.registry import outside_agents as _record
from stackshot.registry import reader as _reader
from stackshot.registry import store as _store
from stackshot.service import agent_keys as _agent_keys
from stackshot.service.jobs import _who as _rights

Entry = _record.Entry
REFUSED_EVENT = "outside_agent_refused"
NOT_YOURS, ENDED, SENDER_DIFFERS = "not-yours", "ended", "sender-differs"
VIA: contextvars.ContextVar[Entry | None] = contextvars.ContextVar("outside_agent", default=None)
_LABELS = (_cfg.FRONT_TURN_SENDERS, _cfg.FRONT_REQUEST_ITEM_SENDERS, _cfg.FRONT_TO_BACKGROUND_SENDERS)      # the config's lists of senders that may do more than others
_NUMBERED = re.compile(r"-[0-9]{1,3}$")
NO_DATABASE = "this server has no registry database, so it keeps no record of outside agents"
NO_TABLE = "the registry database has no outside_agents table yet: run tools/registry_provision.py --migrate"


def via() -> Entry | None:
    """The outside agent the call in hand is written by, its `member` under the name they have now; None for any other call and outside one."""
    return VIA.get()


@contextlib.contextmanager
def written_by(entry: Entry | None) -> Iterator[None]:
    """Hold `entry` in VIA for one call."""
    token = VIA.set(entry)
    try:
        yield
    finally:
        VIA.reset(token)


def _inside(name: str) -> bool:
    """Whether the name is taken inside the instance. Raises what the roster builder raises. An agent's or a session's (live or gone, in any case), a member's, or a session or user agent the config lists; a label the
    config or the instance gives a right to; a word the checklist reads as no one (`done:`). A name that ends in a number is judged without it too: the relay reads `name-2` as `name` (service/messaging.py)."""
    return any(map(_taken_name, {name, _NUMBERED.sub("", name)})) or _guards.not_actor(name)


def _taken_name(name: str) -> bool:
    world = _agent_keys.load_world()
    labels = [NAME, *(v for s in _LABELS if isinstance(got := s.raw(), list) for v in got)]
    held = [row.get("name") for row in _sr._sessions_index().values()]
    return (world.board_of(name) is not None or name in world.user_agents or _members.is_member(name) or _members.agent_member(name) is not None or _sr.resolve(name) is not None or bool(_sr.spellings(name))
            or name in {v.strip().casefold() for v in (*labels, *held) if isinstance(v, str)})


def _key(name: str) -> str:
    """A name as the record has it: what the relay reads past (a bracket after it) is cut off, and letters of another width are the plain ones."""
    return unicodedata.normalize("NFKC", name).partition(" (")[0].strip().casefold()


def _find(name: str) -> Entry | None:
    """The record of the outside agent `name`, None when there is none that counts. Never raises."""
    key = _key(name)
    if not _record.NAME.fullmatch(key):
        return None
    try:
        got = _reader.read()
        entry = (got.outside or {}).get(key) if got is not None else None
        return None if entry is None or _inside(key) else entry
    except Exception as e:  # noqa: BLE001 — a name that cannot be judged is an unregistered one
        print(f"outside agents: name not judged: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return None


def _shown(member: str) -> str:
    """A member's name as a record shows it: one whose name is their address is shown by the part before the `@`."""
    return member.partition("@")[0] or "member"


def _refuse(reason: str, caller: str, name: str, tool: str, text: str) -> None:
    _access.event(REFUSED_EVENT, "refused", actor=caller, reason=reason, tool=tool, detail={"claimed": name})
    from fastmcp.exceptions import ToolError      # at the call, as service/agent_keys.py imports it
    raise ToolError(text)


def writer(tool: str, args: Any, who: str, labelled: bool = False) -> Entry | None:
    """The outside agent of the caller `who` (`oauth._who`) that this write is by: the one its `sender` names, or with no `sender` the one another argument that names the writer does (`tool_access.writer_args`).
    None for a read, a call with no signed-in person, and a write that names none. Its `member` is the name to show (`_shown`).
    A write that names another member's outside agent, or an ended one of the caller's, in any argument that names the writer is refused, and so is one that is by the caller's agent while another such
    argument names somebody else. `labelled`: the server writes this caller's label over those arguments (`agent_keys.sign_member`), so another member's agent in one of them is no claim and is passed over."""
    named = _agent_keys.writers(tool, args)
    person = (_members.person_of_email(who) or _members.person_of(who)) if named and who else None
    if person is None:
        return None
    found: Entry | None = None
    for path, name in named.items():
        entry = _find(name)
        if entry is None:
            continue
        holder = _members.person_of(entry.member)
        if holder is None or holder.name != person.name:
            if not labelled:
                _refuse(NOT_YOURS, person.name, entry.name, tool, f"Refused: {entry.name} is not an outside agent of yours, so you do not write as it ({path}).")
            continue
        if entry.ended:
            _refuse(ENDED, person.name, entry.name, tool, f"Refused: your outside agent {entry.name} was ended, so nothing is written as it. `client.py post outside-agent put {entry.name}` takes it up again.")
        if found is None and (path == "sender" or "sender" not in named):
            found = entry._replace(member=_shown(person.name))
    if found is not None and not labelled and (other := next((p for p, n in named.items() if _key(n) != found.name), "")):
        _refuse(SENDER_DIFFERS, person.name, found.name, tool, f"Refused: this write is by your outside agent {found.name}, and {other} names another writer. One write has one writer.")
    return found


def post(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """`machine` is the name the caller's token proves; who may write what is registry/outside_agents.py."""
    action, name = body.get("action"), body.get("name")
    if action not in ("put", "end"):
        return 400, {"error": "action = put | end"}
    s = _connect.settings()
    if s is None:
        return 503, {"error": NO_DATABASE}
    member, admins = _rights(machine)
    try:
        if action == "put" and _inside(_record.name_of(name)):
            return 400, {"error": _record.TAKEN}
        with _store.writing(s) as w:
            if not _record.has_table(w.conn):
                return 503, {"error": NO_TABLE}
            if action == "end":
                return 200, {"ended": _record.end(w.conn, name, member, admins)}
            row, created = _record.put(w.conn, name, body.get("product"), member)
        return 200, {"agent": row, "created": created}
    except _record.Refused as e:
        return 400, {"error": str(e)}
    except _store.NotReady as e:
        return 503, {"error": str(e)}
    except Exception as e:      # noqa: BLE001  (a database or a roster that cannot be read: the error's class only, never its text)
        return 503, {"error": f"the record of outside agents could not be written ({type(e).__name__})"}


def _taken(name: str) -> bool | None:
    """Whether an agent of the instance has the name of a record by now, None when that cannot be told."""
    try:
        return _inside(name)
    except Exception:      # noqa: BLE001
        return None


def listing(machine: str) -> tuple[int, str, str]:
    """The outside agents the token's member may see. `taken_inside` is true for a name an agent of the instance has by now, so the record has no effect, and null when that could not be told."""
    s = _connect.settings()
    if s is None:
        return 503, "text/plain", NO_DATABASE
    try:
        with _connect.connect(s) as conn:
            if not _record.has_table(conn):
                return 503, "text/plain", NO_TABLE
            rows = _record.rows(conn, *_rights(machine))
    except _record.Refused as e:
        return 400, "text/plain", str(e)
    except Exception as e:      # noqa: BLE001
        return 503, "text/plain", f"the record of outside agents could not be read ({type(e).__name__})"
    return 200, "application/json", json.dumps({"agents": [{**r, "taken_inside": _taken(r["name"])} for r in rows],
                                                "read": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}, ensure_ascii=False)
