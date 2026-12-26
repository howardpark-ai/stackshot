"""outside_park.py: an idle item whose every open step waits on someone outside is parked as that wait (server_fixes.OUTSIDE_PARK), not alarmed every hour.

The hourly audit marks an item `idle, nothing verified` (kind `audit_idle`) and the idle passes (`_hourly_tick`, `_hand_idle_tick`, `_mover_tell_tick`) go on asking its session mover to move it. When the only
open steps are an outsider's (a vendor, a person, an upstream maintainer: a name that is no session and no member) there is nothing for any session to do, and nothing in the record says the item waits. This module
decides; the server writes (service/wait_fixes `_outside_park`, run by audit_run.outside_park_pass in the ten-minute filing pass).

  plan(items, gid, now, names, anchored, is_session)   {"who", "token", "step", "mover"} when the item is to be parked now, else None; reads only

An item is parked when ALL of these hold: it is open and on an agent as the board shows it (`silence.reading`), its mover is a session the registry knows (`names`: `audit_checks.session_names`; None, a registry that
cannot be read, parks nothing); it holds nothing, has no wake or until, no wait_kind and no after link; no decision is asked; the newest audit line on it is `audit_idle` and nothing has moved the item since that line;
no subagent runs on it and no anchor is scoped to it (`anchored`: a build or a pull request may be in flight); it has at least one open step, and EVERY open step (a bare sub-step is part of the line above) opens with a
NAMED actor that is no member, no session and no label (`status:`; a session is a name of `names` or one `is_session` knows: a role page's agent, the roster, an id or a short id), so a step that names nobody, the owner or any session is no outsider's; and the mover has not sent this step text back (`server_fixes.declined`).
A wait a session words in its own step ("after upstream replies") is not this module's: it stays with the wait-end rule, which asks."""
from __future__ import annotations

import hashlib
from typing import Any, Callable

from stackshot.audit import audit_checks as _ac
from stackshot.audit import hourly as _hourly
from stackshot.audit import silence as _silence
from stackshot.core import members as _members
from stackshot.model import states as _states
from stackshot.model import steps as _steps
from stackshot.model import model_guards as _mg
from stackshot.waits import server_fixes as _sf
from stackshot.waits import waiting as _wt
from stackshot.core.text import one_line

MAX_DAYS = 14.0      # the longest an outside park runs, whatever the board's wake cap is (the park uses the lower of the two)
GENERIC = frozenset({"you", "me", "i", "we", "us", "he", "she", "they", "everyone", "anyone", "someone", "somebody", "nobody", "none", "team", "agent", "session", "the agent", "the session"})      # words that open a line the way a name would but name no outsider


def _waits_already(it: dict[str, Any], meta: dict[str, Any]) -> bool:
    """Is a wait or a hold on the item already: a hold flag, a park, a wake or until, a wait kind, an after link."""
    return bool(meta.get("hold") or _wt.is_parked(it) or _wt.wake_value(meta) or _wt.stored_until(meta) or str(meta.get("wait_kind") or "").strip() or _wt.after_of(meta))


def _asks_decision(meta: dict[str, Any]) -> bool:
    return "decision" in _states.kinds_of(meta)


def _idle_since_line(it: dict[str, Any], meta: dict[str, Any], mover: str, now: float) -> bool:
    """The newest audit line is `audit_idle` and nothing moved the item after it."""
    if not _hourly.idle_marked(meta, now):
        return False
    line = _hourly.last_line(meta, now)
    return line is not None and _silence.clock(it, mover) <= line["at"]


def _subagent(it: dict[str, Any], now: float) -> bool:
    return _silence.subagent_running(it, now)


def _outsider(name: str, names: set[str]) -> bool:
    """Is `name`, the opener of a step, someone outside: named, no label, no member, no session of the registry (by its name or the label the board shows for it)."""
    nm = one_line(name)
    if not nm or _mg.not_actor(nm) or nm.casefold() in GENERIC or _members.is_member(nm):
        return False
    return nm.casefold() not in names and _ac._norm(nm) not in names


def _known_session(name: str, is_session: "Callable[[str], bool] | None") -> bool:
    try:
        return bool(is_session and is_session(name))
    except Exception:  # noqa: BLE001
        return True


def _open_steps(meta: dict[str, Any]) -> list[dict[str, Any]]:
    """The item's open steps in line order; a bare sub-step (a bullet that names no one) belongs to the line above and is not counted. [] when the record cannot be read."""
    try:
        opens = _steps.open_in_line_order(_steps.view(meta, keeper=str(meta.get("owner") or "")))
        return [s for s in opens if s.get("status") == _steps.OPEN and not _steps.is_bare(s["text"])]
    except Exception:  # noqa: BLE001
        return []


def _actors(meta: dict[str, Any], names: set[str], is_session: "Callable[[str], bool] | None" = None) -> tuple[list[str], list[str]]:
    """([the outsiders the open steps name, once each, in order], [the open steps' texts]); ([], …) as soon as a step is no outsider's (no actor, a member, a session, a label).
    `is_session(name)` is the rest of the code's own reading of a session (a role page, a roster, a permanent, transcript or short id); one that raises counts as true (a name that cannot be judged is no outsider)."""
    steps = _open_steps(meta)
    who: list[str] = []
    for s in steps:
        nm = _steps.opener(s["text"])
        if not _outsider(nm, names) or _known_session(nm, is_session):
            return [], []
        if nm.casefold() not in {w.casefold() for w in who}:
            who.append(" ".join(nm.split()))
    return who, [s["text"] for s in steps]


def token_of(texts: list[str]) -> str:
    """The fact a decline is bound to: the open steps' words (a changed step is a new fact)."""
    return "steps:" + hashlib.sha1("\n".join(_steps.key(t) for t in texts).encode("utf-8")).hexdigest()[:12]


def _declined(meta: dict[str, Any], token: str) -> bool:
    return _sf.declined(meta, _sf.OUTSIDE_PARK, token)


def plan(items: dict[str, dict[str, Any]], gid: str, now: float, names: "set[str] | None", anchored: Callable[[str, dict[str, Any]], bool], is_session: "Callable[[str], bool] | None" = None) -> "dict[str, Any] | None":
    """What to park the open item `gid` as, or None (see the module doc). `anchored(gid, item)` says a build or a pull request may be in flight on it; one that raises counts as true.
    `is_session(name)` says the code elsewhere takes `name` for a session (a name the registry lacks but a role page or the roster has, an id, a short id): such a step is no outsider's."""
    if names is None or (items.get(gid) or {}).get("status") != "open":
        return None
    it, meta, after_open, mover = _ac._item_view(items, gid)
    if _silence.reading(it, mover, after_open, now) != "agent" or _ac.check_mover_no_session(mover, names) or _members.is_member(mover):
        return None
    if _waits_already(it, meta) or _asks_decision(meta) or not _idle_since_line(it, meta, mover, now) or _subagent(it, now):
        return None
    try:
        if anchored(gid, it):
            return None
    except Exception:  # noqa: BLE001
        return None
    who, texts = _actors(meta, names, is_session)
    if not who:
        return None
    token = token_of(texts)
    if _declined(meta, token):
        return None
    return {"who": ", ".join(who), "token": token, "step": _steps.first_line(texts[0]), "mover": mover}
