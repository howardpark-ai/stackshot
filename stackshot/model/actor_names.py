"""actor_names.py: a session's name or id never shows in a view a member reads.

A line of next, a checklist step or a timeline row opens with the actor that owns it (`<name>: <step>`), and a step is marked by the actor that checked it. Sessions read those names back (the tools
keep them, and so does the store). A member reads the board without them: a session actor is dropped from the line (a permanent id, a transcript id or the name of a session the fleet tool knows),
whether the registry can place it or not (a deleted session still shows nothing, never its raw id). A person (the owner, any member) keeps the opener or the label as written.

Display only: nothing here changes what is stored. Callers are the member-facing renderers; the tools a session reads (get, the client item list, the audits) do not call it."""
from __future__ import annotations

import re
from typing import Any

from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.core import passmemo as _passmemo
from stackshot.fleet import fleet as _fleet
from stackshot.fleet import sessions_registry as _sr
from stackshot.core.text import one_line

UUID_RX = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
_OPENER = re.compile(r"^(?P<pre>\s*(?:(?:[-*+•]|\d+[.)])\s+)?\*{0,2})" + _cfg.actor_name() + r"(?P<post>\*{0,2}(?:\s*\([^)\n]{1,40}\))?\*{0,2}\s*:)[ \t]*")


def is_agent(name: Any) -> bool:
    """Does `name` name a session or an agent, not a person: a uuid, or what the fleet tool's registry places (an id, an old name, a short id, a name two sessions carry)? A member is never one."""
    n = one_line(name)
    if not n or _members.is_member(n):
        return False
    return bool(UUID_RX.fullmatch(n)) or _sr.resolve(n) is not None or n in _sr.load().by_name or n in _fleet_names()


def _fleet_names() -> set[str]:
    """The names of the sessions the fleet view holds (a board with no registry still knows its panes by these). A page draw asks for every row and reads them once (passmemo.drawn)."""
    return _passmemo.drawn("actor_names.fleet_names", _fleet_names_read)


def _fleet_names_read() -> set[str]:
    try:
        view = _fleet.view()                  # built again only when a sessions file was written
        return _passmemo.once("actor_names.fleet", lambda: {" ".join(n.split()) for n in view.names.values()} - {""}, stamp=lambda: view)
    except Exception: return set()


def drop_opener(line: Any) -> str:
    """One line without the `<actor>: ` that opens it when the actor is a session; the line as it came otherwise."""
    s = str(line or "")
    m = _OPENER.match(s)
    if m and is_agent(m.group("name")):
        return m.group("pre") + s[m.end():]
    return s


def text(value: Any) -> str:
    """A multi-line text with the opener of each line that opens with a session actor dropped."""
    return "\n".join(drop_opener(x) for x in str(value or "").split("\n"))


def label(name: Any) -> str:
    """An actor as a label (who marked a step, who wrote an entry): "" for a session, the name as given for anyone else."""
    return "" if is_agent(name) else str(name or "")
