"""claims.py: which machine holds a session's keys (transcript id, name, permanent id, cloud session id).

A session stays with the machine that first reported it, and moves on the server's own record. Who holds a key, first match:
  1. the owner record in state "owned" (owners.py);
  2. a release pin (clients.release);
  3. a session row that still holds it: its machine is on record and not retired, and the row was reported within the online window, or the machine is offline, its last full poll
     still listed the session and the report is younger than [client] session_ttl_hours. Age counts from the later of the report and this server's start. Of two such rows the
     earlier registered one holds. A member's row holds nothing against a caller who is no member;
  4. nobody.

[client] session_claims: "log" (the default) writes one access-log line for a claim on a key another machine holds and changes no answer and no row; "off" writes none. "enforce" is not
available yet (core/config.py `refused` stops the load). Nothing switches the mode by itself. tools/session_claims_report.py counts the lines.

A line: event `session_claim_would_refuse` (`session_claim_refused` for one the server does refuse), actor the claiming machine, reason held_id | held_name | held_bridge | hold | owner_claim | unmatched_ack,
detail {id, name, holder, route}. The same claim is written once in WINDOW seconds, and its `count` is the times it was made since the previous line. This module reads the clients state it
is handed and never writes it (clients.py imports this module, so it does not import clients)."""
from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any, Callable

from stackshot.core import access_log as _access
from stackshot.core import config as _cfg
from stackshot.fleet import fleet as _flt
from stackshot.fleet import liveness as _lv
from stackshot.fleet import owners as _owners
from stackshot.fleet import sessions_registry as _sr

MODES = ("off", "log", "enforce")
BRIDGE = re.compile(r"(?:session|cse)_([0-9A-Za-z]{20,60})")      # one cloud session in two spellings
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_NAME = re.compile(r"[\w][\w.\-]{0,60}")
WINDOW = 3600.0        # one line per distinct claim in this many seconds
CAP = 500              # distinct claims written one by one in a window; the rest are counted in one `overflow` line
STARTED = time.time()
ON_REFUSED: list[Callable[[str, str, str, str], Any]] = []      # f(session, holder machine, claiming machine, reason), called for a written line once enforcing

log = logging.getLogger("stackshot.claims")
_lock = threading.Lock()
_seen: dict[tuple[str, ...], list[Any]] = {}      # claim -> [when written, times since, the line's fields]
_over = [0.0, 0]                                  # the window's start, the claims past CAP in it


def mode() -> str:
    v = str(_cfg.get("client", "session_claims") or "").strip().lower()
    return v if v in MODES else "log"


def machine_name(st: dict[str, Any], letter: str) -> str:
    named = [(str(m.get("puller") or ""), n) for n, m in st["machines"].items() if m.get("letter") == letter]
    return max(named)[1] if named else "?"


def _holds(st: dict[str, Any], row: dict[str, Any], letter: str, now: float) -> bool:
    if letter in _flt.not_drawn():
        return False
    records = [m for m in st["machines"].values() if m.get("letter") == letter]
    if not records:
        return False
    age = now - max(_lv.ts(row.get("seen")), STARTED)
    if age <= _lv.online_window():
        return True
    return not any(_lv.puller_online(m, now) for m in records) and not row.get("gone") and age < _lv.session_ttl()


def holder(st: dict[str, Any], machine: str, *, sid: str = "", name: str = "", bridge: str = "", member: bool = False, home: dict[str, str] | None = None, now: float | None = None) -> str:
    """The machine that holds the key when it is not `machine`, else "". One of `sid` (a transcript or permanent id), `name` or `bridge`. `member`: the claimant is held as a member's.
    `home`: the letter a sleeper's row is read under (clients.sleeper_homes)."""
    now = time.time() if now is None else now
    home, sid, folded = home or {}, sid.lower(), name.casefold()
    perm = _sr.resolve(sid or name) if sid or name else None
    rows = st["sessions"]
    if bridge:
        want = BRIDGE.fullmatch(bridge)
        hits = [(u, r) for u, r in rows.items() if want and (b := BRIDGE.fullmatch(str(r.get("bridge") or ""))) and b[1] == want[1]]
    else:
        hits = [(u, r) for u, r in rows.items() if (sid and u == sid) or (folded and str(r.get("name") or "").casefold() == folded)
                or (perm and perm in (_sr.resolve(u), _sr.resolve(r.get("name"))))]
        names = [name] if name else list(dict.fromkeys([str(r.get("name") or "") for _u, r in hits] + _sr.names_of(perm or sid)))
        for n in filter(None, names):
            if owner := _owners.owner(n):
                return "" if owner == machine else owner
        for key, pin in st.get("released", {}).items():
            if (folded and key == folded) or (sid and sid in pin["ids"]):
                return "" if pin["to"] == machine else pin["to"]
    held = []
    for u, r in hits:
        letter = home.get(u, r.get("machine"))
        if (member or not r.get("member")) and _holds(st, r, letter, now):
            held.append((str(r.get("registered") or ""), letter))
    if not held:
        return ""
    letter = min(held)[1]
    return "" if letter == st["machines"].get(machine, {}).get("letter") else machine_name(st, letter)


def _write(fields: dict[str, Any], count: int) -> None:
    _access.event(fields["event"], "refused" if fields["event"] == "session_claim_refused" else "observed", actor=fields["actor"], reason=fields["reason"], detail=fields["detail"], count=count)


def note(reason: str, route: str, machine: str, holder_name: str, *, sid: str = "", name: str = "", refused: bool = False) -> None:
    """One claim of `machine` on a key `holder_name` holds. `refused`: the server does refuse it now. Never raises."""
    try:
        if mode() == "off":
            return
        shown = name if _NAME.fullmatch(name) else ("?" if name else "")
        sid = sid if _UUID.match(sid.lower()) else ""
        fields = {"event": "session_claim_refused" if refused else "session_claim_would_refuse", "actor": machine, "reason": reason,
                  "detail": {"id": sid, "name": shown, "holder": holder_name, "route": route}}
        key = (fields["event"], reason, machine, holder_name, sid, shown, route)
        now, lines, first = time.monotonic(), [], False
        with _lock:
            for k in [k for k, v in _seen.items() if now - v[0] >= WINDOW and k != key]:      # what a key held back is written when its window ends
                _, held, old = _seen.pop(k)
                if held:
                    lines.append((old, held))
            have = _seen.get(key)
            if have is not None and now - have[0] < WINDOW:
                have[1] += 1
            elif have is not None or len(_seen) < CAP:
                lines.append((fields, (have[1] if have else 0) + 1))
                _seen[key], first = [now, 0, fields], True
            else:
                if now - _over[0] >= WINDOW:
                    if _over[1]:
                        lines.append(({**fields, "reason": "overflow", "detail": {}}, int(_over[1])))
                    _over[:] = [now, 0]
                _over[1] += 1
        for line, count in lines:
            _write(line, count)
        if first and mode() == "enforce":
            for fn in list(ON_REFUSED):
                fn(sid or shown, holder_name, machine, reason)
    except Exception as e:  # noqa: BLE001  — a line that cannot be written never changes an answer
        log.warning("session claim not logged (%s: %s)", type(e).__name__, e)


def judge_serve(st: dict[str, Any], machine: str, live: dict[str, str], route: str, *, member: bool = False, home: dict[str, str] | None = None) -> None:
    """Of the sessions about to be served to `machine` (uuid -> name), note each whose id or name another machine holds."""
    for uuid, name in live.items():
        if other := holder(st, machine, sid=uuid, member=member, home=home):
            note("held_id", route, machine, other, sid=uuid, name=name)
        elif name and (other := holder(st, machine, name=name, member=member, home=home)):
            note("held_name", route, machine, other, sid=uuid, name=name)
