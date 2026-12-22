"""stall_alarm.py: the stalled top-priority alarm, once a minute (the runner's `stall_alarm_tick`).

An open p1 item an agent moves that has had no real progress for [stall] alarm_minutes (30), or whose newest work line states an `ETA HH:MM` that has passed with no real progress since, raises ONE message to its mover and ONE to the owner's front
agent (the item's contact, `contacts._contact_of`: its stored contact while that is still a front agent, else the project's -main agent; [stall] alarm_contact when neither is there). Each message names the item, the minutes since progress and the
last real progress (what it was and when, in the owner's time zone). The rules (what is in scope, what is progress, the ETA form, the limits) are in waits/stall_alarm.py.

Why the minute runner and not the hourly audit: the audit line is hourly and cannot see a 30-minute stall; the stall pass's runner tick already walks every open item once a minute with the same `not_due` test, the same mover reader and the same
messaging path (`telling.tell_woken` to a session, `telling.tell_own_move` to a front agent), and the ladder's first rung (10 minutes of an idle pane) stays as it is: this is a second, separate read of the same board that moves nothing, only tells.

State: <state>/stall_alarm.json, {item id: {"mover", "since", "at"}}: `since` is when this pass first saw the item in scope for this mover (an item that leaves scope, a park, a wait or an owner's move, loses it and starts over when it comes back;
no clock starts before the pass first saw the item), `at` the last alarm (kept an hour past it even out of scope, so the once-an-hour limit holds). Each board has its own state folder, so each board alarms on its own items and project record.
The History line of an alarm is written onto the item; a write by the alarm is the server's own and is no progress and no activity.

Imports point down only: this module imports the domain, core and the services beside it, never web/ and never audit/."""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import threading
import time
from typing import Any

from stackshot.anchors import anchors as _anc
from stackshot.core import config as _cfg
from stackshot.core import instance as _inst
from stackshot.core import passmemo as _passmemo
from stackshot.core import readonly as _ro
from stackshot.core.store import _item_files
from stackshot.fleet.sessions_registry import _session_label
from stackshot.github import ghsync as _gh
from stackshot.service import contacts as _contacts
from stackshot.service import handoff as _handoff
from stackshot.service import stall as _stallsvc
from stackshot.service import telling as _telling
from stackshot.service import writes as _writes
from stackshot.service.stall_hooks import hooks as _hooks
from stackshot.service.store import _load, _load_open
from stackshot.waits import handoff as _ho
from stackshot.waits import stall as _stall
from stackshot.waits import stall_alarm as _alarm
from stackshot.waits import watchers as _watch

FORM = "ETA HH:MM"
PROGRESS_WORDS = ("Real progress is a step marked done, a pull request opened or merged, a commit on its pull request or a passed verification; "
                  "a confirm, a next or work-line edit, a note or a description edit is not.")


def alarm_path():
    return _cfg.state("stall_alarm.json")


def alarm_load() -> dict[str, dict[str, Any]]:
    try:
        with open(alarm_path(), encoding="utf-8") as f:
            d = json.load(f)
        return {k: v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def alarm_save(d: dict[str, dict[str, Any]]) -> None:
    try:
        p = alarm_path(); p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(d, indent=1) + "\n", encoding="utf-8"); os.replace(tmp, p)
    except Exception as e:  # noqa: BLE001
        print(f"stall alarm: state not saved: {e}", file=sys.stderr, flush=True)


def alarm_on() -> bool:
    """[stall] alarm (default true): false switches the alarm off (it is a plain setting: it only sends two messages)."""
    return _cfg.get("stall", "alarm", default=True) is not False


def owner_waits(meta: dict[str, Any]) -> bool:
    """The item waits on the owner beside what `not_due` reads: an open `ask`, or a need that names him."""
    if str(meta.get("ask") or "").strip():
        return True
    me = _cfg.owner().casefold()
    return bool(me) and any(me in str(n).casefold() for n in (meta.get("needs") if isinstance(meta.get("needs"), list) else [meta.get("needs") or ""]))


def _when(t: float) -> str:
    return _hooks().when_words(dt.datetime.fromtimestamp(t, _hooks().zone()))


def contact_of(meta: dict[str, Any]) -> str:
    """The owner's front agent for the item: its contact, else [stall] alarm_contact."""
    try:
        c = _contacts._contact_of(meta)
    except Exception:  # noqa: BLE001
        c = ""
    return c or str(_cfg.get("stall", "alarm_contact", default="") or "").strip()


def _line(gid: str, item: dict[str, Any], who: str, prog: dict[str, Any] | None, since: float, why: str, eta: float | None, now: float) -> str:
    """One item's words: the item, its mover, the minutes since progress and the last real progress (what and when)."""
    meta = item.get("metadata") or {}
    mins = _alarm.quiet_minutes(prog["at"] if prog else 0.0, since, now)
    last = f"last real progress: {prog['what']} at {_when(prog['at'])}" if prog else f"no real progress recorded since {_when(since)}"
    out = f"{_gh.shown(gid)} \"{_anc.notice_title(item)}\" ({meta.get('project') or 'no project'}), mover {_session_label(who)}: no real progress for {mins} min; {last}"
    if why == "eta" and eta is not None:
        out += f"; its stated ETA {_when(eta)} has passed"
    return out


def _send(name: str, project: str, gids: str, text: str, result: dict[str, Any] | None = None) -> "threading.Thread | None":
    """One message to `name`: a notice (tell_woken) to a session, a progress notice (tell_own_move) to a front agent, which it rides on its next turn. `result` and the returned thread are tell_woken's."""
    sid = _hooks().session_id(name) or name
    kw = {} if result is None else {"result": result}
    if _telling.front_keeper(name, project)[0]:
        return _telling.tell_own_move(gids, sid, text, tag="stall", **kw)
    return _telling.tell_woken(gids, sid, text, tag="stall", **kw)


def alarm_tick(now: float | None = None) -> list[str]:
    """The alarm pass (the runner calls it every 60 s): the items it raised, by gid. Roles and session rows are worked out once per pass."""
    with _passmemo.scope():
        return _alarm_pass(time.time() if now is None else now)


def _alarm_pass(now: float) -> list[str]:
    if _watch.holding() or _ro.is_read_only() or not alarm_on() or not _stallsvc.stall_on(now):
        return []
    mins = _alarm.minutes(_cfg.get("stall", "alarm_minutes", default=_alarm.MINUTES))
    old = alarm_load()
    keep: dict[str, dict[str, Any]] = {g: {"at": r["at"]} for g, r in old.items() if now - float(r.get("at") or 0) < _alarm.GAP}      # the limit outlives the scope, an hour
    hot: list[tuple[str, dict[str, Any], str, dict[str, Any] | None, float, str, float | None]] = []
    for gid, _p in _item_files():
        try:
            it = _load_open(gid)
            if it is None:
                continue
            meta = it.get("metadata") or {}
            if str(meta.get("priority") or "").strip().lower() != _alarm.PRIORITY:
                continue
            if _stall.not_due(it, now, lambda i_: _hooks().after_open(i_.get("metadata") or {})) or owner_waits(meta):
                continue
            who = _stallsvc.stall_mover(gid, it)
            if not who or not _ho.is_session_name(who):
                continue
            rec = old.get(gid) or {}
            since = float(rec.get("since") or 0) if rec.get("since") and _handoff.ho_same(rec.get("mover"), who) else now
            keep[gid] = {**keep.get(gid, {}), "mover": who, "since": since}
            prog = _alarm.last_progress(it, now)
            eta = _alarm.eta_of(meta, _hooks().zone())
            why = _alarm.reason(prog["at"] if prog else 0.0, since, eta, now, mins)
            if why and _alarm.allowed(rec, now):
                hot.append((gid, it, who, prog, since, why, eta))
        except Exception as e:  # noqa: BLE001  — one item's failure never stops the rest
            print(f"stall alarm: {gid} not looked at: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    for gid, *_rest in hot:
        keep[gid]["at"] = now      # marked before the send: a send that fails is not repeated every minute
    alarm_save(keep)
    if not hot:
        return []
    group = _alarm.grouped(len(hot))
    batches: dict[tuple[str, str], list[tuple[str, str, str, str]]] = {}      # (session id, role) -> [(name, project, gid, line)]: the mover's items and the front agent's, each recipient once per role
    told: dict[str, list[str]] = {}
    for gid, it, who, prog, since, why, eta in hot:
        meta = it.get("metadata") or {}
        line = _line(gid, it, who, prog, since, why, eta, now)
        front = contact_of(meta)
        names = [(who, "mover")]
        if front and (_hooks().session_id(front) or front) != (_hooks().session_id(who) or who):
            names.append((front, "front"))
        for n, role in names:
            batches.setdefault((_hooks().session_id(n) or n, role), []).append((n, str(meta.get("project") or ""), gid, line))
            told.setdefault(gid, []).append(_session_label(n))
    out: list[str] = []
    for (sid, role), entries in batches.items():
        for chunk in ([entries] if group else [[e] for e in entries]):
            gids = [e[2] for e in chunk]
            lines = [e[3] for e in chunk]
            link = _telling.notice_link(gids[0]) if len(gids) == 1 else _inst.BOARD_URL
            if role == "mover":
                text = _ho.message(lines, "[stackshot] a p1 item you move has stalled:", "[stackshot] {n} p1 items you move have stalled:",
                                   f"\n{PROGRESS_WORDS} Do that, or write why it waits (park it or set its wait). If you work to a time, say it as `{FORM}` on your work line. → {link}")
            else:
                text = _ho.message(lines, "[stackshot] a p1 item has stalled:", "[stackshot] {n} p1 items have stalled:",
                                   f"\nAsk its mover what blocks it, or hand the item on (update mover=<session>). → {link}")
            try:
                _send(chunk[0][0], chunk[0][1], ",".join(gids), text)
            except Exception as e:  # noqa: BLE001  — the mark is written; the next alarm is an hour on
                print(f"stall alarm: the message to {chunk[0][0]} about {','.join(gids)} failed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    for gid, it, who, prog, since, why, eta in hot:
        try:
            with _writes.ITEM_LOCK:
                cur = _load(gid)
                if cur.get("status") != "open":
                    continue
                mins_n = _alarm.quiet_minutes(prog["at"] if prog else 0.0, since, now)
                _stall.note(cur.setdefault("metadata", {}), now, f"p1 alarm: no real progress for {mins_n} min" + (" (its stated ETA has passed)" if why == "eta" else "") + f"; told {', '.join(told.get(gid, []))}")
                _writes.save(gid, cur, note="stall alarm: a p1 item without real progress")
            out.append(gid)
        except Exception as e:  # noqa: BLE001
            print(f"stall alarm: {gid} History line not written: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    if out:
        _hooks().publish()
    return out

