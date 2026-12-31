"""audit_ticks.py: the ten-minute audit ticks and the minute balancer, the server's own half of the audit.

The audit decides in audit/ (the pure halves: audit_checks, audit_run, hourly, busy_tell, hand_idle, front_handon, front_pickup, silence, subagent_tie) and the server writes and sends: this module is the writing half, run by the minute set
(service/runner.py) through its table. The ten-minute filing pass (`_filing_tick`), the dates pass (`_dates_tick`, with the expected-time look `_dates_expected_tick` and the For you list's due-date look it opens),
the minute wait-loop walk (`_loop_tick`), the archive sweep (`_archive_tick`) and the audit tick (`_silence_tick`: the hourly audit line `_hourly_tick`, the idle hand-over `_hand_idle_tick`, the hand-on of an idle front agent's item to a free background agent `_front_handon_tick`, its fallback, the idle front agent's turn `_front_pickup_tick`, the idle mover's tell `_mover_tell_tick`, the long-busy message `_busy_tell_tick`, the anchors' daily pass `_anchor_daily_tick`) are here, and the
balancer (`_balance_tick`, its own minute tick) with the reads it shares: `_silence_env`, the environment every audit pass is built with; `_queue_map`, who is queued behind another item, kept `_QUEUE_TTL` seconds in
`_QUEUE_CACHE`; `_agent_state` and `_mover_subagents`, a mover's busy or idle and its running subagents as the fleet's session manager last pushed them (service/agent_state.py); and `_BALANCE_LOGGED`, the stderr lines the balancer throttles.

A service module: it reads the store and writes an item only through `writes.save`, under the item lock. The debounced publish of the board, the session id of a name, the audit's modules and the open items'
reader of tools/ (audit/ and tools/ sit outside the layers) are the surface's or the audit's, reached through service/save_hooks.py when a pass runs. A suite that replaces one of these sets it on this module
(and `time` here, since this module reads its own; the module state `_QUEUE_CACHE` and `_BALANCE_LOGGED` is reset here too).

Imports point down only: this module imports the domain, core and the services beside it, never web/, audit/ and tools/."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import threading
import time
from typing import Any, Callable, Iterable

from stackshot.anchors import anchors as _anc
from stackshot.anchors import groundskeeper as _gk
from stackshot.core import agentbox as _ab
from stackshot.core import config as _cfg
from stackshot.core import instance as _inst
from stackshot.core import readonly as _ro
from stackshot.core import release_running as _relrun
from stackshot.fleet import liveness as _lv
from stackshot.fleet import sessions_registry as _sr
from stackshot.github import ghsync as _gh
from stackshot.model import queued as _queued
from stackshot.core import members as _members
from stackshot.projects import project_archive as _archive
from stackshot.projects import projects as _prj
from stackshot.projects.project_registry import _registry
from stackshot.router import router as _router
from stackshot.service import admission as _admission
from stackshot.service import agents as _agents
from stackshot.service import audit_notice as _notice
from stackshot.service import fleet_events as _fleetev
from stackshot.service import foryou_events as _fyev
from stackshot.service import front_turn as _front_turn
from stackshot.service import handoff as _handoff
from stackshot.service import item_read as _item_read
from stackshot.service import ladder as _laddersvc
from stackshot.service import messaging as _messaging
from stackshot.service import released_live as _rlive
from stackshot.service import store as _svcstore
from stackshot.service import telling as _telling
from stackshot.service import twin_pass as _twin_pass
from stackshot.service import wait_fixes as _wait_fixes
from stackshot.service import wait_gates as _wait_gates
from stackshot.service import writes as _writes
from stackshot.service.projects import _page_io
from stackshot.service.save_hooks import hooks as _hooks
from stackshot.waits import handoff as _ho
from stackshot.waits import stall as _stall
from stackshot.core import atomic as _atomic
from stackshot.core import statefile as _statefile
from stackshot.model.item import is_open, meta_of


def _filing_tick() -> "dict[str, Any] | None":
    """The ten-minute filing pass (audit_run.filing_pass over audit_checks.filing_findings): is each open item filed in the right state? A finding goes to its mover once, as the daily
    audit sends one. Stands still when the audit is off or runs in agent mode (the rollback), like the daily run. The pass also carries the front-step rule (front_step.py): a stuck-elsewhere step held by a front
    agent moves to the item's mover after `[audit] front_step_move_hours`, through `_front_step_mark` (the clock) and `_front_step_move` (the reword)."""
    if not _cfg.audit_enabled() or _cfg.audit_mode() != "script":
        return None
    _ar = _hooks().audit_mod("audit_run")
    return _ar.filing_pass(env=_ar.Env(deliver=_messaging._filing_deliver, step_mark=_wait_gates._front_step_mark, step_move=_wait_gates._front_step_move, wake_park=_wait_fixes._wake_park, outside_park=_wait_fixes._outside_park, dated_step_park=_wait_fixes._dated_step_park, wait_end=_wait_fixes._wait_end_fix, wait_facts=_wait_fixes._wait_end_facts))


def _loop_tick() -> "dict[str, Any] | None":
    """The minute wait-loop walk (audit/wait_loops.py): every link of every open item is read for a ring of items that wait on each other, and the movers of the items of a ring found are told once (and again only on the audit's
    re-tell cadence). Read only on the board; stands still when the audit is off or runs in agent mode (the rollback), like the filing pass, and while a daily run is in progress."""
    if not _cfg.audit_enabled() or _cfg.audit_mode() != "script":
        return None
    _ar = _hooks().audit_mod("audit_run")
    return _hooks().audit_mod("wait_loops").loop_pass(env=_ar.Env(deliver=_messaging._filing_deliver))


def _dates_expected_tick() -> "dict[str, Any] | None":
    """The wake half of the dates pass (audit_run.dates_pass over audit_checks.dates_findings): an item whose own wake has passed with no write since goes to
    its mover once, as the daily audit sends a stale one. Stands still when the audit is off or runs in agent mode (the rollback), like the filing pass."""
    if not _cfg.audit_enabled() or _cfg.audit_mode() != "script":
        return None
    _ar = _hooks().audit_mod("audit_run")
    return _ar.dates_pass(env=_ar.Env(deliver=_messaging._filing_deliver), entered=_laddersvc.ladder_enter_quiet if _laddersvc.ladder_on() else None, board_checks=True)


def _dates_tick() -> "list[str]":
    """The ten-minute dates pass: the For you list's due-date look (_foryou_tick), whose own gate it opens, since the set's pace is the gate here; then the expected-time look
    (_dates_expected_tick). One that raises never stops the other; the first error is raised after both have run, so the runner records it."""
    made: list[str] = []
    failed: Exception | None = None
    try:
        _fyev._FORYOU_LAST[0] = 0.0
        made = _fyev._foryou_tick()
    except Exception as e:  # noqa: BLE001  — the expected-time look still runs; the runner records this error after it
        failed = e
    try:
        _dates_expected_tick()
    except Exception as e:  # noqa: BLE001
        failed = failed or e
    if failed is not None:
        raise failed
    return made


def _archive_tick() -> "list[tuple[str, str]]":
    """The ten-minute archive sweep (project_archive.sweep): a project whose last agent was retired while it still had open items waits on a list; this archives the
    ones whose items are gone since (completed, or handed to another project). Nothing is read when the list is empty."""
    if not _archive.waiting():
        return []
    today = dt.datetime.now(_cfg.tz()).strftime("%Y-%m-%d")
    return _archive.sweep(_page_io(), today, _prj.with_made(_registry("projects")), _prj._pending_all())


def _silence_env() -> Any:
    """The audit passes' environment, built in one place for the hourly line, the idle hand-over, the balancer and the queue reading: sends through the filing deliver, and `front` is the server's own answer to who is a front agent (`front_keeper` of `stackshot/service/telling.py`), which is stricter than the
    role map (a project's keeper is not front for its own project; a transcript id resolves). Every pass judges a hand-off by the very answer the others do."""
    _ar = _hooks().audit_mod("audit_run")
    return _ar.Env(deliver=_messaging._filing_deliver, front=lambda who, project: _telling.front_keeper(who, project)[0], front_strict=lambda who, project: _telling.front_keeper(who, project, True)[0],
                    front_or_unread=lambda who, project: _telling.front_keeper(who, project, unread_front=True)[0])


_QUEUE_CACHE: "dict[str, Any]" = {"at": 0.0, "map": {}}
_QUEUE_TTL = 30.0


def _queue_map(now: "float | None" = None, items: "dict[str, dict[str, Any]] | None" = None) -> "dict[str, str]":
    """{item: the item it is queued behind} for a mover busy on another item (silence.queued, model/queued.py), {} while `[model] queued_behind` is off or when the store cannot be read. Without `items` the
    answer is kept for `_QUEUE_TTL` seconds, so a page or a pass that asks about many items reads the store once. Derived, never stored."""
    if not _queued.enabled():
        return {}
    _silence = _hooks().audit_mod("silence")
    now = time.time() if now is None else now
    if items is None and 0 <= now - _QUEUE_CACHE["at"] < _QUEUE_TTL:
        return _QUEUE_CACHE["map"]
    try:
        out = _silence.queued(items if items is not None else _hooks().next_report_all(None), now, _silence_env())
    except Exception as e:  # noqa: BLE001  — an extra reading: a failure leaves every item as it was
        print(f"queued: not read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return {}
    if items is None:
        _QUEUE_CACHE.update(at=now, map=out)
    return out


def _anchor_daily_tell(text: str) -> None:
    """The daily anchor pass's one line to the audit's builder (`[audit] builder`, the session the runner's watchdog tells too), through the inbox flag's sender. Nobody is named here: with no builder set, a stderr line."""
    to = _cfg.audit_builder()
    if not to:
        print("audit: the daily anchor pass removed anchors and no builder is set to be told", file=sys.stderr, flush=True)
        return
    _fleetev.inbox_flag_send(to, text)


def _anchor_daily_tick(now: float | None = None) -> "dict[str, Any] | None":
    """The anchors' daily pass (anchors/groundskeeper.py: the sweep over the whole store with a daily cap, a report of what looks wrong, the files kept within bounds), at most once a calendar day of the instance's timezone; the builder is told only when it removed
    something, and the board is published then. → the pass's result, None when it did nothing."""
    out = _gk.run(now, tell=_anchor_daily_tell)
    if out and out.get("removed"):
        _hooks().publish()
    return out


def _twin_daily_tick(now: float | None = None) -> "dict[str, Any] | None":
    """The daily twin check (service/twin_pass.py): parked items compared by their Goal words with every open item, once a day of the instance's timezone; the pairs not told before go to the board's owner (`[audit] summary_to`)
    as one message that asks nothing, sent the way the audit's summary is. Reads the store and writes nothing on the board. → the pass's result, None when it did nothing."""
    return _twin_pass.run(lambda to, text: _messaging._filing_deliver(to, text, True), now)


def _red_minutes_tick(now: "float | None" = None, items: "dict[str, dict[str, Any]] | None" = None) -> "dict[str, Any] | None":
    """The red-minutes sample (audit/red_minutes.py): the open items that read "idle over 1 h" are counted and their minutes since the last sample added to today's total in `<state>/red-minutes.json`. Reads the store and
    writes only that file: no item is saved, nobody is told. Stands still in a read-only copy and never raises. `now` and `items` are for tests and the tick. -> the new record, None when it did nothing."""
    if _ro.is_read_only():
        return None
    try:
        _rm = _hooks().audit_mod("red_minutes")
        now = time.time() if now is None else now
        items = items if items is not None else _hooks().next_report_all(None)
        return _rm.sample(_cfg.state(_rm.FILE), items, now, _queue_map(now, items))
    except Exception as e:  # noqa: BLE001  — a number kept for watching: never stops the audit tick
        print(f"audit: red minutes not sampled: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return None


def _silence_tick() -> "dict[str, Any] | None":
    """The ten-minute audit tick (the name is the runner's key and stays): the hourly audit line (`_hourly_tick`), then the hand-over of the items it found idle (`_hand_idle_tick`), then the hand-on of an idle front agent's item with an open step of its own to a free background agent (`_front_handon_tick`; `[audit] hand_idle` and it rides `[audit] hourly_line`), then, for the items that went to none, the turn started for the idle front agent (`_front_pickup_tick`, its fallback, which rides `[audit] hourly_line`), then the tell of an idle item's mover (`_mover_tell_tick`, `[audit] mover_tell`, whether or not the hand-over is on; a front agent's item the hand-on acted on or the pick-up told within the hour is left to them), then the stale wake (`_stale_wake_tick`: an item with no visible activity for over an hour wakes its mover once), then the one message about an item whose lines have only said "busy" for hours (`_busy_tell_tick`), then the anchors' daily pass (`_anchor_daily_tick`, once a day), then the daily twin check (`_twin_daily_tick`, once a day). Each is switched by
    its own `[audit]` key and stands still when off (the daily pass has no key of its own: it follows the audit's own switch and mode). Stands still when the audit is off or runs in agent mode. One that raises never stops the other; the first error is printed."""
    _red_minutes_tick()      # first, and whatever the audit's switch says: the number is a count of the board, not an audit finding
    if not _cfg.audit_enabled() or _cfg.audit_mode() != "script":
        return None
    try:
        _stale_feed_tick()
    except Exception as e:  # noqa: BLE001  — the hourly line below still runs
        print(f"audit: the stale-feed notice not run: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    try:
        _hourly_tick()
    except Exception as e:  # noqa: BLE001  — the idle hand-over below still runs
        print(f"audit: hourly line not run: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    try:
        _hand_idle_tick()
    except Exception as e:  # noqa: BLE001  — handing an idle item on is its own pass: the line above has run
        print(f"audit: idle items not handed on: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    acted: set[str] = set()      # the items the front hand-on acted on at this tick (handed on or tried): the pick-up, its fallback, leaves them alone
    try:
        _front_handon_tick(acted=acted)
    except Exception as e:  # noqa: BLE001  — the pick-up below is its own pass
        print(f"audit: idle front agents' items not handed on: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    try:
        _front_pickup_tick(skip=acted)
    except Exception as e:  # noqa: BLE001  — the busy-stretch tell below is its own pass
        print(f"audit: idle front agents not picked up: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    try:
        _mover_tell_tick(skip=acted)      # after the front hand-on and the pick-up: a front agent's item either of them acted on or marked is not told at the same time
    except Exception as e:  # noqa: BLE001  — the passes below are their own
        print(f"audit: idle movers not told: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    try:
        _folded_tell_tick()
    except Exception as e:  # noqa: BLE001  — the passes below are their own
        print(f"audit: folded items not told: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    try:
        _stale_wake_tick()
    except Exception as e:  # noqa: BLE001  — the passes below are their own
        print(f"audit: stale movers not woken: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    try:
        _busy_tell_tick()
    except Exception as e:  # noqa: BLE001  — the lines above have run
        print(f"audit: long busy stretches not told: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    try:
        _anchor_daily_tick()
    except Exception as e:  # noqa: BLE001  — the lines above have run
        print(f"audit: the daily anchor pass not run: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    try:
        _twin_daily_tick()
    except Exception as e:  # noqa: BLE001  — the lines above have run
        print(f"audit: the daily twin check not run: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return None


STALE_FEED = "agent-state-stale.json"      # <state>/agent-state-stale.json: the outage the builder was told of (since, told, why, to); present while the push is quiet, removed when it is back
_NOSNAP: Any = object()


def _stale_marker() -> "dict[str, Any] | None":
    """The marker of the outage told, None when there is none or the file cannot be read (then the next quiet tick tells again, once, and writes the marker whole)."""
    return _statefile.read_object(_cfg.state(STALE_FEED))


def _stale_words(why: str, snap: Any, now: float) -> str:
    """How long the push has been quiet, in plain words: minutes from the snapshot's `written`, or that none was read."""
    written = snap.get("written") if isinstance(snap, dict) else None
    if isinstance(written, (int, float)) and not isinstance(written, bool) and 0 < written <= now:
        return f"The last snapshot the server read was written {int((now - written) // 60)} minutes ago ({why})."
    if isinstance(snap, dict):
        return f"The snapshot the server holds cannot be used ({why})."
    return f"No snapshot could be read by the server ({why})."


def _stale_feed_tick(now: "float | None" = None, snap: Any = _NOSNAP, send: "Callable[[str, str], Any] | None" = None) -> "dict[str, Any] | None":
    """ONE notice when the fleet's agent-state push goes quiet (audit/agent_state.py `feed_why`: no snapshot the server can read, one with no time, one older than 15 minutes or one dated ahead of the clock), to the builder of the project named in `[audit] stale_feed_project`
    (`_agents._builder_for(<that project>)`; unset = nobody is told, a stderr line only), who checks that the push reaches this board (docs/agents-box.md). The text says how long the push has been quiet and that the hourly audit's per-item "could not be read" lines are held back while it lasts
    (`_hourly_tick` counts none of them toward `_unread_alarm` and `_unread_mover_tell`). The outage is kept in `<state>/agent-state-stale.json`, written only AFTER the message was delivered, so a failed delivery is tried again at the next tick and a delivered one
    is never repeated; the file is removed when the snapshot reads and is fresh again, so the next outage tells again. With no builder found the notice is a stderr line and no marker. Stands still in a read-only copy and never raises.
    `now`, `snap` (a snapshot already read; unset reads the file once), `send(to, text)` -> (delivered, the answer) are for tests and the tick. -> {"why", "to", "delivered"} when a notice was tried, None when it did nothing."""
    try:
        if _ro.is_read_only():
            return None
        _as = _hooks().audit_mod("agent_state")
        now = time.time() if now is None else float(now)
        snap = _as.snapshot() if snap is _NOSNAP else snap
        why = _as.feed_why(now, snap)
        path = _cfg.state(STALE_FEED)
        if not why:
            try:
                path.unlink()
            except FileNotFoundError:
                pass
            return None
        if _stale_marker() is not None:
            return None
        project = _cfg.audit_stale_feed_project()
        if not project:
            print(f"audit: the agent-state push is quiet ({why}); [audit] stale_feed_project is not set, so nobody is told", file=sys.stderr, flush=True)
            return None
        to = _agents._builder_for(project)
        if not to:
            print(f"audit: the agent-state push is quiet ({why}) and no builder is found to be told", file=sys.stderr, flush=True)
            return None
        text = ("[stackshot] The fleet's agent-state push has gone quiet. " + _stale_words(why, snap, now)
                + " Until it is back the hourly audit cannot read any mover's state, so its per-item \"could not be read\" lines and alarms are held back and this one notice stands for them. "
                "Please check that the session manager's push reaches this board (docs/agents-box.md, \"The audit's agent state\"). You are told once per outage.")
        deliver = send or (lambda to_, text_: _messaging._filing_deliver(to_, text_, False))
        try:
            got = deliver(to, text)
        except Exception as e:  # noqa: BLE001  — a send that raised is a failed delivery: no marker, the next tick tries again
            got = (False, f"{e.__class__.__name__}: {e}")
        ok = got[0] if isinstance(got, tuple) else bool(got)
        if not ok:
            print(f"audit: the stale-feed notice to {to} was not delivered, the next tick tries again: {str(got[1] if isinstance(got, tuple) and len(got) > 1 else got)[:120]}", file=sys.stderr, flush=True)
            return {"why": why, "to": to, "delivered": False}
        os.makedirs(path.parent, exist_ok=True)
        tmp = path.with_name("." + path.name + ".tmp")
        _atomic.write_text(path, json.dumps({"since": now, "told": now, "why": why, "to": to}), tmp=tmp)
        print(f"audit: the agent-state push is quiet ({why}); {to} told once", file=sys.stderr, flush=True)
        return {"why": why, "to": to, "delivered": True}
    except Exception as e:  # noqa: BLE001  — extra: never raises into the tick
        print(f"audit: the stale-feed notice not run: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return None


def _load_or(items: "dict[str, dict[str, Any]]", gid: str, dry: "list[str] | None") -> "dict[str, Any]":
    """The item a pass is about to write: read again from the store, or in a dry reading (`dry` a list) the caller's own copy. `dry` collects what a pass would do: such a pass writes and sends nothing."""
    return items[gid] if dry is not None else _svcstore._load(gid)


def _save_or(gid: str, item: "dict[str, Any]", note: str, dry: "list[str] | None") -> None:
    if dry is None:
        _writes.save(gid, item, note=note)


def _say_pass(line: str, dry: "list[str] | None") -> None:
    if dry is None:
        print(line, file=sys.stderr, flush=True)
    else:
        dry.append(line)


def _aliases(who: str) -> "tuple[str, ...]":
    try:
        label = _sr._session_label(str(who or ""))
    except Exception:  # noqa: BLE001  — no label is no alias: the name as written is tried alone
        label = ""
    return (label,) if label else ()


def _vm_read(who: str, now: float | None = None, strict: bool = False) -> Any:
    """The reading of `who` from its VM's report (audit/agent_state.py `vm_read`), None for a session on no VM."""
    return _hooks().audit_mod("agent_state").vm_read(who, time.time() if now is None else now, _aliases(who), strict)


def _vm_blind(who: str, now: float) -> bool:
    """Is `who` a VM session whose report does not tell its state and helpers: nothing is moved from or to it, nothing wakes it and no idle claim is written."""
    vm = _vm_read(who, now)
    return vm is not None and vm.blind


def _vm_left(name: str, movers: "Iterable[str]") -> str:
    """The one line a pass says for the VM sessions it left alone, "" for none."""
    names = sorted({str(m) for m in movers})
    return f"{name}: left alone, the VM reports no readable state: {', '.join(names)}" if names else ""


def _agent_state(who: str, now: float | None = None, snap: Any = None) -> Any:
    """The state of the agent `who`: of a VM session, what its VM reports (`_vm_read`, the snapshot is not consulted); of any other, as the fleet's session manager last pushed it (audit/agent_state.py `state_of`: busy, idle or unknown with the reason), the one read of a mover's busy or idle the audit makes. The name is tried
    as written and then as the sessions index labels it (`_sr._session_label`: a session id or an old name; a lookup in the index only). `snap` is a snapshot already read (None reads the file). It reads no pane and no transcript of this box."""
    _as = _hooks().audit_mod("agent_state")
    if (vm := _vm_read(who, now)) is not None:
        return vm.st
    return _as.state_of(who, time.time() if now is None else now, _as.snapshot() if snap is None else snap, _aliases(who))


def _state_word(who: str, now: float, snap: Any = None) -> str:
    """"busy" or "idle" when the agent-state snapshot (fresh, naming the agent, read) says so, "" for everything else (no fresh snapshot, the agent not in it, its state not read or unknown): the word a builder's freedom is judged by
    (audit/hand_idle.py `pick_free`: free only when it says idle; `pick_least`: an idle one wins a tie). It is the snapshot's, never a pane registry's, which this server does not hold for an agent on another box."""
    st = _agent_state(who, now, snap)
    return st.state if st.state in ("busy", "idle") else ""


def _sleep_since(who: str, idx: "dict[str, Any] | None" = None) -> float:
    """The epoch second the session `who` went to sleep (the fleet tool's mark, `liveness.sleeping` on its rows), 0.0 when it is awake: asleep means it has a running row and every running row is a sleeper (as `inbox.asleep` reads it). A sleeper
    reads nothing until it is woken. The mark is read from the fleet's session index; a read that fails is awake (today's behavior) with a one-line note."""
    try:
        w = str(who or "").strip()
        if not w or _members.is_member(w):
            return 0.0
        idx = _sr._sessions_index() if idx is None else idx
        names = {x for x in (w, _sr._session_label(w)) if x}
        rows = [r for r in idx.values() if isinstance(r, dict) and r.get("name") in names]
        sid = _sr.resolve(w)                      # a sleeper renamed while it slept keeps its old name on the row: its permanent id finds the row of its transcript
        byid = idx.get(w) or (idx.get(sid) if sid else None)
        if isinstance(byid, dict) and not any(byid is r for r in rows):
            rows.append(byid)
        run = [r for r in rows if _lv.running(r)]
        if not run or not all(_lv.sleeping(r) for r in run):
            return 0.0
        return max(_lv.ts(_lv.sleeping(r)) for r in run)
    except Exception as e:  # noqa: BLE001  — the sleep mark is an extra reading: unread, the session is taken as awake
        print(f"audit: sleep mark of {who} not read, taken as awake: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return 0.0


def _hi_asleep() -> str:
    return _hooks().audit_mod("hand_idle").ASLEEP


def _builder_dead(who: str, idx: "dict[str, Any] | None" = None) -> str:
    """The `dead` test of the builder picks (`hand_idle.pick_free`, `pick_least`, `pick_free_why`): "" when the name may have a pane and is awake, else why not. A builder that is asleep takes no work until it is woken, so it is no free builder."""
    why = _handoff.handoff_taker_pane(who, idx)
    if why:
        return why
    vm = _vm_read(who)      # a VM session sleeps when its VM's report says so
    return _hi_asleep() if (vm is not None and vm.asleep) or _sleep_since(who, idx) else ""


def _mover_subagents(who: str, now: float | None = None, snap: Any = None) -> "list[dict[str, Any]]":
    """The running subagents of the agent `who`, the ones the hourly audit ties to an item (audit/subagent_tie.py), from the last agent-state snapshot (audit/agent_state.py, `POST /client/agent-state`): [] for an agent
    the snapshot says is idle, the subagents it lists for one it says is busy. An agent that is busy with no pane in a turn and no subagent listed, or whose state the snapshot cannot give (no fresh snapshot, the agent
    missing from it, its state not read or unknown) raises `subagent_tie.Unreadable` with the reason: the audit reads that as unknown, never as idle. `snap` is a snapshot read already (a pass reads the file once)."""
    _tie = _hooks().audit_mod("subagent_tie")
    _as = _hooks().audit_mod("agent_state")
    vm = _vm_read(who, now)
    if vm is not None and not vm.known:
        raise _tie.Unreadable(vm.st.why)
    st = vm.st if vm is not None else _agent_state(who, now, snap)
    if st.state == _as.UNKNOWN:
        raise _tie.Unreadable(st.why)
    subs = _as.subagents_of(st)
    if st.state == _as.BUSY and not subs and st.pane != _as.TURN:
        raise _tie.Unreadable("the agent is busy but no pane in a turn and no subagent says why")
    return subs


def _subagent_on(items: "dict[str, dict[str, Any]]", gid: str, mover: str, now: float) -> bool:
    """Is a running subagent of `mover` tied to the item `gid`: the hourly audit's own reading (`_mover_subagents`) and tie (audit/hourly.py `ties_of`), for the board health check. Raises `subagent_tie.Unreadable` when the mover's subagents cannot be told."""
    subs = _mover_subagents(mover, now)
    if not subs:
        return False
    _hourly = _hooks().audit_mod("hourly")
    try:
        anchored = _rlive.released_anchors()
    except Exception as e:  # noqa: BLE001  — without the anchors a subagent is tied by the item's own id alone
        anchored = {}
        print(f"audit: anchors not read for a subagent's tie: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    mine = [g for g, *_rest in _hourly.mover_others(items, gid, mover, _handoff.ho_same)]
    return any(gid in t for t in _hourly.ties_of(subs, [gid, *mine], anchored))


def _queued_fresh(gt: Any, repo: str, n: int, now: float) -> bool:
    """Is `repo#n` queued by what the server holds, within `green_tick.MARKER_HOURS`: the marker its own queue entry wrote was touched in that time (the file's time is that pull request's own, so a neighbour's
    new entry never keeps it fresh). release.sh's queue file is not read: it lists numbers only, with no time per entry, so its file time moves with every entry of any pull request and could keep a stuck one
    "fresh" for ever. No network: whether the pull request is still open is not asked."""
    try:
        return now - gt.marker_path(repo, n).stat().st_mtime < gt.MARKER_HOURS * 3600.0
    except OSError:
        return False


def _queued_phrase(prs: Any, now: float) -> str:
    """"its pull request owner/repo#n is queued to merge" for the first of `prs` ("owner/repo#n", the pull requests anchored to an item) that the server holds in a merge queue (the marker its queueing
    writes, touched within the marker's hours; release.sh's queue file has no time per entry and is not read; the queue another box's release.sh told within the last minutes is, "… is in the release queue"; and GitHub is not asked, so an auto-merge or merge-queue entry set on GitHub alone is not seen), or
    "… waits for the release feeder to queue it" for one the feeder lists (core/release_running.py `waiting`), "" when neither is."""
    from stackshot.service import green_tick as _gt  # noqa: PLC0415  (a service the runner owns: read here only when an item is idle)
    for key in sorted(str(k) for k in (prs or ())):
        repo, _sep, n = key.rpartition("#")
        try:
            if repo and n.isdigit() and _queued_fresh(_gt, repo, int(n), now):
                return f"its pull request {key} is queued to merge"
            if repo and n.isdigit() and int(n) in _relrun.queue_told() and _cfg.canon_repo(repo) == _gt._own_repo():
                return f"its pull request {key} is in the release queue"
            if repo and n.isdigit() and int(n) in _relrun.waiting(repo, now):
                return f"its pull request {key} waits for the release feeder to queue it"
        except Exception:  # noqa: BLE001  (a queue that cannot be read verifies nothing)
            continue
    return ""


def _hourly_tick(now: float | None = None, items: "dict[str, dict[str, Any]] | None" = None, env: Any = None, pane: "Callable[[str], str] | None" = None,
                 subagents: "Callable[[str], list[dict[str, Any]]] | None" = None, anchored: "dict[str, Any] | None" = None, dry: "list[str] | None" = None) -> list[str]:
    """The hourly audit line (audit/hourly.py, `[audit] hourly_line`, on by default), run from the ten-minute audit tick: an open item on an agent with no activity for 45 minutes (`hourly.EVERY`, so the line lands inside the hour), and no audit line in the last
    45 minutes, gets ONE History line, `Audit hh:mm: verified …` or `Audit hh:mm: idle, nothing verified`, one every 45 minutes (`hourly.FAST_GAP`) for the first 24 hours of silence and then one every 6 hours (an entry of `metadata.hourly_audit.log`, kept apart from the stall ladder's
    `metadata.stall.log`; kind `audit`, `audit_idle` or `audit_unknown`: a line for an item the audit could not tell about, because a running subagent of the mover is tied to no item or the mover's subagents could not be read). The "could not be read" line is the audit's own fault: twice in a row on an item, or on most of one mover's items in a pass, it is told to the project's lead (`_unread_alarm`), once per run, and written into no History; and an item idle over an hour with such a line tells its mover (`_unread_mover_tell`), once per run. This holds for a per-agent cause (the mover is not in a fresh snapshot, or its state was not read); when the whole push is quiet (no snapshot, an old one, one with no time or one dated ahead: `agent_state.feed_fault`) the line is still written, as an unknown one, but it is no `unread` entry and no row for either alarm: `_stale_feed_tick` tells the builder of the project named in `[audit] stale_feed_project` once per outage instead.
    What is verified is recorded data: the mover's pane in a turn and the subagents it has running, as the fleet's session manager last pushed them (audit/agent_state.py, `POST /client/agent-state`; this server reads no pane registry and no transcript of its own: a mover the snapshot cannot give, because it is stale, missing or unread, is unknown), a running subagent of the mover whose description or brief names THIS item or a pull request anchored to it (`_mover_subagents`, audit/subagent_tie.py: a step status in progress is only the mover's claim and is not read), and a tied pull
    request's CI result, review, comment, merge or commit in `metadata.last_activity`; nothing is read from GitHub. A line that rests on live states alone (a busy pane, a subagent) says so. A line that verified something is stamped as the item's last-activity record (kind `audit`, `hourly.stamp_signal`: it is the hourly update, so the On agent row shows it;
    newest wins), one that verified nothing is not, and neither is one that rests on a recorded event alone (the event is in the record already). The save is
    the server's own bookkeeping (no writer): it does not move the activity clock, sends nobody anything and so spares no front agent. Each item is read again under the lock, so two
    passes within 45 minutes write one line. `now`, `items`, `env`, `pane` are for tests and the tick. A VM session that is blind (`_vm_blind`) gets no line that verifies nothing: one journal line per pass names them. `dry` (`_load_or`): the lines are also put on `items`, so the passes after read them. → the ids written."""
    _hourly = _hooks().audit_mod("hourly")
    _hlog = _hooks().audit_mod("hourly_log")
    if dry is None and (not _hourly.enabled() or _ro.is_read_only()):
        return []
    now = time.time() if now is None else now
    items = items if items is not None else _hooks().next_report_all(None)
    env = env if env is not None else _silence_env()
    snap: dict[str, Any] = {}
    if pane is None or subagents is None:
        snap = _hooks().audit_mod("agent_state").snapshot() or {}      # the fleet's last agent-state push, read once for the pass: no snapshot is {}, which reads every agent unknown
    if pane is None:
        _as = _hooks().audit_mod("agent_state")
        pane = lambda who: _as.pane_of(_agent_state(who, now, snap))      # noqa: E731  — an agent the snapshot cannot give shows nothing: unknown, so not verified
    if subagents is None:
        seen: dict[str, Any] = {}      # a mover's subagents are read once a pass, not once an item: a read that failed is kept too (as the exception), so the lookup is not repeated for every item and again under the item lock
        def subagents(who: str) -> "list[dict[str, Any]]":
            if who not in seen:
                try:
                    seen[who] = _mover_subagents(who, now, snap)
                except Exception as e:  # noqa: BLE001
                    seen[who] = e
            if isinstance(seen[who], Exception):
                raise seen[who]
            return seen[who]
    if anchored is None:
        try:
            anchored = _rlive.released_anchors()      # {item id: the pull requests anchored to it}: a subagent whose brief names one of them is tied to the item
        except Exception as e:  # noqa: BLE001  — without the anchors a subagent is tied by the item's own id alone
            anchored = {}
            print(f"audit: anchors not read for the hourly line: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    written: list[str] = []
    rows: list[dict[str, Any]] = []      # what the pass wrote, for the audit-fault alarm (`_unread_alarm`)
    facts_memo: list[Any] = []      # the wait facts, read once for the pass and only if an idle line is written
    hint = lambda g, it, who: _wait_fixes.idle_wait_hint(g, it, who, now, facts_memo)      # noqa: E731  — the update call the item's words about a wait call for, on an idle line
    merging = lambda g, prs: _queued_phrase(prs, now)      # noqa: E731  — a pull request of the item in the merge queue the server holds: the item moves
    left: set[str] = set()      # blind VM movers whose items got no line
    for gid, _line in _hourly.pass_(items, now, env, pane, _handoff.ho_same, subagents, anchored, hint, merging):
        try:
            with _writes.ITEM_LOCK:
                item = _load_or(items, gid, dry)
                line = _hourly.due({**items, gid: item}, gid, now, env, pane, _handoff.ho_same, subagents, anchored, None, hint, merging)      # read again under the lock: the item may have been written, held or closed since
                if line is None:
                    continue
                if line["kind"] != _hourly.KIND_OK and _vm_blind(str(line.get("mover") or ""), now):
                    left.add(str(line["mover"]))
                    continue
                meta = item.setdefault("metadata", {})
                before, told = _hourly.unread_run(meta, now)      # the run of "could not be read" lines this one continues
                _n, mover_told = _hourly.unread_run(meta, now, "mover_told")      # …and whether its mover was told already
                unread = "unread" in line and not _hooks().audit_mod("agent_state").feed_fault(str(line.get("unread") or ""))      # a quiet push as a whole is told once by `_stale_feed_tick`: its lines are no per-item fault, count in no run and reach neither alarm
                _hlog.note(meta, now, line["text"], line["kind"], pane_only=_hourly.pane_only(line), unread=unread)
                rows.append({"gid": gid, "mover": str(line.get("mover") or ""), "project": str(meta.get("project") or ""), "unread": unread, "why": str(line.get("unread") or ""), "run": before + 1 if unread else 0, "told": told, "silent": float(line.get("silent") or 0.0), "mover_told": mover_told})
                _hourly.stamp(item, line, now)      # a line that verified something is the hourly update: it is the item's last activity too, newest wins and never backwards (an idle line stamps nothing)
                _save_or(gid, item, "audit: hourly line", dry)
            written.append(gid)
            if dry is None:
                print(f"audit: {gid} hourly line: {line['text']}", file=sys.stderr, flush=True)
            else:
                dry.append(f"{_gh.shown(gid)} would get the line: {line['text']}")
        except Exception as e:  # noqa: BLE001  — one item never stops the others
            print(f"audit: {gid} hourly line not written: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    if said := _vm_left("audit: hourly line", left):
        _say_pass(said, dry)
    if dry is not None:
        return written
    try:
        _unread_alarm(rows, items, now)
    except Exception as e:  # noqa: BLE001  — the alarm is extra: it never undoes the lines written
        print(f"audit: the unread-state alarm not run: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    try:
        _unread_mover_tell(rows, items, now)
    except Exception as e:  # noqa: BLE001  — the same: extra, never undoes the lines written
        print(f"audit: the unread-state tell to the mover not run: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    if written:
        _hooks().publish()
    return written


PARK_EXIT = "park it with `until` and a `wait_reason` (a date over 7 days out takes `wait_kind=\"time\"` and a `wait_basis` instead) if its open steps only wait for a time or an outside event"      # the tells name the park, in forms the update write takes (tests/until_write_scenario.py, section 7)


def _unread_mover_tell(rows: "list[dict[str, Any]]", items: "dict[str, dict[str, Any]]", now: float) -> "list[str]":
    """An item idle over an hour (`hourly.HOUR`) whose mover's subagents the audit could not read goes to its MOVER: the audit cannot say the item is moving, so the mover is asked to write one line on it (a status
    write is the hourly update) or hand it back. One message per mover, sent as the lead's alarm is (`telling.tell_woken`), and the run of "could not be read" lines is marked `mover_told` (`hourly_log.mark_told`), so a run
    is told once and not at every tick. The lead's alarm (`_unread_alarm`) is separate and unchanged. `rows`: what `_hourly_tick` wrote. A mover this board cannot tell, or a send that raises, is left (the run is marked only after the send returned, so the next pass
    tries again). -> the ids told."""
    _hourly = _hooks().audit_mod("hourly")
    todo: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        if r["unread"] and not r["mover_told"] and r["mover"] and r["silent"] > _hourly.HOUR:
            todo.setdefault(r["mover"], []).append(r)
    out: list[str] = []
    for mover, rs in todo.items():
        to = _hooks().session_id(mover) or mover
        if not to or _members.is_member(to):
            continue
        gids = [r["gid"] for r in rs]
        lines = [f"{_gh.shown(r['gid'])} \"{_anc.notice_title(items.get(r['gid']) or {})}\" ({r['project']}): quiet for {int(r['silent'] // 60)} minutes" for r in rs]
        body = ("These items of yours have been quiet for over an hour, and the hourly audit could not read what your subagents are running, so it cannot tell that they are moving. "
                "Write one line on each (`status`, what is happening now), or hand it back if you are not working on it, or " + PARK_EXIT + ":\n" + "\n".join("- " + x for x in lines))
        try:
            _telling.tell_woken(",".join(gids), to, f"[stackshot] Idle over an hour: {body}\n{_notice.no_reply_owed()} → "
                                + (_telling.notice_link(gids[0]) if len(gids) == 1 else _inst.BOARD_URL), tag="stall")
        except Exception as e:  # noqa: BLE001  — a send that raised marks nothing, so the next pass tells the mover again
            print(f"audit: the mover {mover} was not told of {','.join(gids)}: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
            continue
        told: list[str] = []
        for gid in gids:      # marked only now, after the send returned
            try:
                with _writes.ITEM_LOCK:
                    item = _svcstore._load(gid)
                    _hooks().audit_mod("hourly_log").mark_told(item.setdefault("metadata", {}), "mover_told")
                    _writes.save(gid, item, note="audit: unread state told to the mover")
            except Exception as e:  # noqa: BLE001  — an item not marked is told again next pass
                print(f"audit: {gid} unread state not marked for the mover: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
                continue
            told.append(gid)
        gids = told
        out.extend(gids)
    return out


UNREAD_RUN = 2          # the same "could not be read" line this many times in a row on an item is an audit fault
UNREAD_MOVER_MIN = 3     # …and so is one on more than half (and at least this many) of the items of one mover that were given a line in the same pass


def _unread_alarm(rows: "list[dict[str, Any]]", items: "dict[str, dict[str, Any]]", now: float) -> "list[str]":
    """The audit's own fault goes to the project's lead, not into the item's History (a quiet push as a whole is not one: `_hourly_tick` leaves those lines out of `rows`, and `_stale_feed_tick` tells the builder once): a pass wrote the unknown line "the mover's subagents could not be read" (the agent-state snapshot is missing, old or does not name the mover:
    audit/agent_state.py) for an item whose newest line before it said the same (`UNREAD_RUN` in a row), or for more than half, and at least `UNREAD_MOVER_MIN`, of the items of one mover that were given a line in this pass. One message
    per project's -main agent (`_agents._main_agent`, as the busy-stretch tell), sent as the busy-stretch tell sends (`telling.tell_woken`), and the run of lines is marked told (`hourly_log.mark_told`, a flag on its newest entry), so a run is told once;
    where no -main agent is found the fault is a stderr line and the run is not marked (the next pass tries again). `rows`: what `_hourly_tick` wrote, one per item ({gid, mover, project, unread, why, run, told}). → the ids told."""
    hit: dict[str, str] = {}      # item -> why it is told: "twice" (the same line in a row) or "most" (most of its mover's items)
    for r in rows:
        if r["unread"] and not r["told"] and r["run"] >= UNREAD_RUN:
            hit[r["gid"]] = "twice"
    by_mover: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_mover.setdefault(r["mover"].casefold(), []).append(r)
    for rs in by_mover.values():
        un = [r for r in rs if r["unread"]]
        if len(un) >= UNREAD_MOVER_MIN and 2 * len(un) > len(rs):
            for r in un:
                if not r["told"]:
                    hit.setdefault(r["gid"], "most")
    if not hit:
        return []
    told: dict[str, list[tuple[str, str]]] = {}      # recipient -> (item, line)
    mains: dict[str, str] = {}
    why = {r["gid"]: r for r in rows}
    for gid, kind in hit.items():
        r = why[gid]
        if r["project"] not in mains:
            mains[r["project"]] = _agents._main_agent(r["project"])
        to = mains[r["project"]]
        if not to or _members.is_member(to):
            _balance_log_once(gid, "unread-alarm-no-main", now, f"audit: {gid} the mover's subagents could not be read ({r['why']}), no -main agent to tell")
            continue
        try:
            with _writes.ITEM_LOCK:
                item = _svcstore._load(gid)
                _hooks().audit_mod("hourly_log").mark_told(item.setdefault("metadata", {}))
                _writes.save(gid, item, note="audit: unread state told")
        except Exception as e:  # noqa: BLE001  — an item not marked is told again next pass, not skipped
            print(f"audit: {gid} unread state not marked: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
            continue
        label = _sr._session_label(r["mover"]) or r["mover"]
        what = (f"the same \"could not tell\" twice in a row for {label}'s item" if kind == "twice" else f"\"could not tell\" for most of {label}'s items in one pass")
        told.setdefault(to, []).append((gid, f"{_gh.shown(gid)} \"{_anc.notice_title(items.get(gid) or {})}\" ({r['project']}): {what}; the reader said: {r['why'] or 'no reason given'}"))
    out: list[str] = []
    for to, rows_ in told.items():
        gids, lines = [g for g, _l in rows_], [l for _g, l in rows_]
        body = ("The hourly audit could not read what these items' movers have running, so its lines say nothing about them. This is a fault of the audit's agent-state feed, not of the items: check that the fleet's push reaches this board (docs/agents-box.md).\n"
                + "\n".join("- " + x for x in lines))
        _telling.tell_woken(",".join(gids), _hooks().session_id(to) or to, f"[stackshot] Audit fault: {body}\n{_notice.no_reply_owed()} → "
                            + (_telling.notice_link(gids[0]) if len(gids) == 1 else _inst.BOARD_URL), tag="stall")
        out.extend(gids)
        print(f"audit: {len(gids)} item(s) with an unread agent state told to {to}", file=sys.stderr, flush=True)
    return out


def _busy_tell_tick(now: float | None = None, items: "dict[str, dict[str, Any]] | None" = None, env: Any = None) -> list[str]:
    """A long busy stretch tells the right agent once (audit/busy_tell.py, `[audit] busy_tell`, on by default; `[audit] busy_tell_hours`, 4), run from the ten-minute audit tick after the idle hand-over. An open item on an agent whose hourly audit lines since its last
    real activity have verified only that the mover's pane is in a turn, for that long, gets ONE message to its project's -main agent (the mover has looked busy for about that long with no other sign of progress on the item; please look). An item a FRONT agent
    holds that has had no write but the hourly lines for that long tells that front agent ITSELF, never its -main agent. The message is the same as the idle hand-over's to -main: `[for <owner>]` on its first line (a message to a front agent), through `tell_woken`
    (tag `stall`, the kind that asks the agent to act), one message per agent per pass. The owner is never told, and no step is made for him. `metadata.busy_tell` is written in the save, before anything is sent (at most once: a crash between the save and the send loses
    the message), one History line says who was told; a stretch is told of once, and a new one (real activity, or a line that verified something else) can be told again. A project with no -main agent logs it (once an hour per item) and tells nobody, and is looked at again at the next tick.
    Stands still while the hourly line is off, in a read-only copy and while the board is paused. A blind VM session (`_vm_blind`) is not told of. `now`, `items`, `env` are for tests and the tick. → the ids told."""
    _bt = _hooks().audit_mod("busy_tell")
    _hourly = _hooks().audit_mod("hourly")
    _silence = _hooks().audit_mod("silence")
    if not _bt.enabled() or not _hourly.enabled() or _ro.is_read_only() or _handoff.handoff_paused():
        return []
    now = time.time() if now is None else now
    items = items if items is not None else _hooks().next_report_all(None)
    env = env if env is not None else _silence_env()
    front = getattr(env, "is_front_or_unread", None) or getattr(env, "is_front", None)      # as the hourly line: a registry that cannot be read says front, so the agent holding the item is told, never a guess at its -main agent
    hrs = _bt.hours()
    queue = _silence.queued(items, now, env)
    rows = _bt.due_all(items, now, front, queue, hrs)
    if rows:      # a front agent's item the idle mover's tell speaks for (`hand_idle.tell_covers`) is that tell's: one message an hour to the agent
        _hi, is_front, same, anchored = _hooks().audit_mod("hand_idle"), getattr(env, "is_front", None), _same_session(), _anchored_check()
        rows = [(g, r) for g, r in rows if not (r["kind"] == _bt.KIND_FRONT and _hi.tell_covers(items, g, now, is_front, queue.get(g, ""), same, anchored))]
    left = {r["mover"] for _g, r in rows if _vm_blind(r["mover"], now)}      # a blind VM session is not called busy for hours, and nothing wakes it
    rows = [(g, r) for g, r in rows if r["mover"] not in left]
    if said := _vm_left("audit: busy tell", left):
        print(said, file=sys.stderr, flush=True)
    if not rows:
        return []
    done: list[str] = []
    told: dict[str, list[tuple[str, str, str]]] = {}      # recipient -> (item, kind, line) of its message
    mains: dict[str, str] = {}
    for gid, row in rows:
        try:
            mover, kind = row["mover"], row["kind"]
            if kind == _bt.KIND_FRONT:
                to = mover
            else:
                if row["project"] not in mains:
                    mains[row["project"]] = _agents._main_agent(row["project"])
                to = mains[row["project"]]
                if to and _handoff.ho_same(to, mover):
                    kind = _bt.KIND_FRONT      # the mover is the project's -main agent itself: the front wording, to the same session
            if not to or _members.is_member(to):
                _balance_log_once(gid, "busy-tell-no-main", now, f"audit: {gid} busy stretch not told: no -main agent to tell")
                continue
            with _writes.ITEM_LOCK:
                item = _svcstore._load(gid)
                cur = _bt.due({**items, gid: item}, gid, now, front, None, hrs)      # read again under the lock: the item may have been written, held, closed or told of since
                if cur is None or not _handoff.ho_same(cur["mover"], mover):
                    continue
                meta = item.setdefault("metadata", {})
                span = _bt.span(cur["shown"], now, hrs)      # the real length of the stretch (whole hours, never under the threshold), not the threshold: a front agent's item counts from its last real activity, which can be days back; a background mover's stretch is measured only as far back as its audit lines show (`shown`)
                _bt.mark(meta, now, to, kind, cur["since"])
                _stall.note(meta, now, f"{_sr._session_label(mover)}'s item has had {'no write but the hourly audit lines' if kind == _bt.KIND_FRONT else 'only a busy pane for its hourly audit lines'} for about {span}: {_sr._session_label(to)} was told")
                _writes.save(gid, item, note="audit: busy stretch told")
            lead = f"{_gh.shown(gid)} \"{_anc.notice_title(items[gid])}\" ({row['project']})"
            line = (f"{lead}: no write on it but the hourly audit lines for about {span}. If you are at work on it, write a line on it; if you are not, say what blocks it or hand it on" if kind == _bt.KIND_FRONT else
                    f"{lead}: {_sr._session_label(mover)} has looked busy for about {span} (every audit line since said only that its pane is in a turn) with no step change, pull request event or other sign of progress on this item. Please look at what it is doing")
            told.setdefault(to, []).append((gid, kind, line))
            done.append(gid)
            print(f"audit: {gid} busy stretch told to {to} ({kind})", file=sys.stderr, flush=True)
        except Exception as e:  # noqa: BLE001  — one item never stops the others
            print(f"audit: {gid} busy stretch not told: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    for to, rows_ in told.items():
        try:
            gids, lines = [g for g, _k, _l in rows_], [l for _g, _k, l in rows_]
            body = lines[0] + "." if len(lines) == 1 else f"{len(lines)} items had only the audit's lines for hours:\n" + "\n".join("- " + x for x in lines)
            _telling.tell_woken(",".join(gids), _hooks().session_id(to) or to, f"[stackshot] {body}\n{_notice.no_reply_owed()} → "
                                + (_telling.notice_link(gids[0]) if len(gids) == 1 else _inst.BOARD_URL), tag="stall")
        except Exception as e:  # noqa: BLE001
            print(f"audit: {to} not told of the busy stretches: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return done


def _board_has_front() -> bool:
    """Does the board have a front agent: a session the role map marks front and not retired (the role map `_front_of_project` reads)? Raises when the roles cannot be read: the caller logs that as a failed read."""
    return any(isinstance(r, dict) and r.get("role") == "front" and not r.get("retired") for r in _anc.session_roles().values())


def _front_of_project(who: str, project: str) -> bool:
    """Is `who` a front agent of `project`: a front agent by the server's own answer (`telling.front_keeper`, the one the hourly line, the idle hand-over and the busy-stretch tell use, which is no for the project's own keeper and for a
    role map that cannot be read) and, by the role map, one listed (role front, not retired) on that very project? Raises when the roles cannot be read: the pick-up reads that as no."""
    if not _telling.front_keeper(who, project)[0]:
        return False
    roles = _anc.session_roles()
    row = roles.get(_sr._role_name(roles, who) or "") or {}
    return row.get("role") == "front" and not row.get("retired") and bool(project) and bool(row.get("board_agent") or str(row.get("project") or "").strip("/") == str(project).strip("/"))


class _PresenceUnreadable(Exception):
    """The owner's presence cannot be told (the fleet's index is partial): the pass that asked starts nothing."""


def _owner_present_reader(now: float) -> "Callable[[str], bool]":
    """`present(who)` for the front pick-up and the front hand-on: is the owner in that conversation now? The fleet's index and the stamp folder (the prompt hook's files, or the copy of them from the agents' box) are read once for the pass and
    raise when they cannot be read (a local stamp folder that does not exist is no stamps: nothing has written one; with the agents' box set, a missing copy raises too), and so does an index that is partial (`idx.unreadable`: a machine's sessions.json could not be read, so a pane on it has no row to find its stamp by): the pass then starts nothing, so nothing is started on a guess. The pane's stamp is found by its session id in the fleet's index (a pane on another box than the server's counts), and
    `front_turn.present` (the notices' own test, which needs the pane on this box) is asked too: either one saying present is present. For a session the server places on a VM (`_vm_read`) nothing reports when the owner last typed, so his absence
    is not known: `present` says True whatever stamps there are, and `present.unseen` holds the names it said that of, for the pass's one line (`_vm_unseen`). A placement that cannot be read is present too."""
    idx = _sr._sessions_index()
    if getattr(idx, "unreadable", None):      # a machine's sessions.json could not be read: a pane on it has no row, so "no stamp found" would read as absent while the owner may be typing there
        raise _PresenceUnreadable(f"the fleet's sessions index is partial (machine {', '.join(str(x) for x in idx.unreadable)} not read)")
    try:
        stamps = {f.name for f in _ab.prompts_dir().iterdir() if f.is_file()}
    except FileNotFoundError:
        if _ab.host():      # a copy of the box's folder that is not there is unknown, never "no stamps"
            raise
        stamps = set()      # the prompt hook makes the folder with its first stamp
    limit = _telling.presence_minutes() * 60.0
    unseen: set[str] = set()

    def present(who: str) -> bool:
        try:
            on_vm = _vm_read(who, now, strict=True) is not None
        except Exception:  # noqa: BLE001  — where it runs is not known (`vm_sessions.of` has said why): never "away"
            return True
        if on_vm:      # unknown is never "away"
            unseen.add(who)
            return True
        ids = {str(k) for k, r in idx.items() if isinstance(r, dict) and _anc.same_session(r.get("name"), who)}
        own = _hooks().session_id(who)
        if own:
            ids.add(str(own))
        for sid in sorted(ids & stamps):
            try:
                ts = float((_ab.prompts_dir() / sid).read_text(encoding="utf-8").strip().split()[0])
            except (OSError, ValueError, IndexError):
                continue      # a stamp that cannot be read says nothing here; the notices' own test below still asks
            if now - ts <= limit:      # a stamp dated ahead of the clock (clocks a few seconds apart) is the owner just now: present, never absent
                return True
        return _front_turn.present(who)
    present.__dict__["unseen"] = unseen
    return present


def _vm_unseen(name: str, present: "Callable[[str], bool]") -> str:
    """The one line a front pass says for the VM agents it left alone because the owner's typing there is not known, "" for none."""
    names = sorted(getattr(present, "unseen", ()))
    return f"{name}: left alone, the owner's typing in a VM is not reported: {', '.join(names)}" if names else ""


_PANE_IDLE = "idle"      # the snapshot's pane word of a pane that is not in a turn and takes a message at once; a `shell` pane (turn over, a background task running) has claude alive, and `sleeping` is held; neither is counted as a started turn here, whatever a wake sent to `shell` may do (fleet_events.awake sends it)


def _pane_idle(who: str, now: float, snap: Any) -> bool:
    """Does the last agent-state snapshot say, fresh and read, that the agent `who` is idle AND its pane word is `idle`? Busy, unknown, stale, missing, and a pane that reads `shell` or `sleeping` are all no: a line sent to such a pane is
    queued or held, so it would not be the started turn the passes count it as."""
    _as = _hooks().audit_mod("agent_state")
    st = _agent_state(who, now, snap)
    return st.state == _as.IDLE and st.pane == _PANE_IDLE


def _other_passes_skip(items: "dict[str, dict[str, Any]]", now: float, env: Any, any_state: bool = False) -> "set[str]":
    """The items the idle hand-over and the busy-stretch tell act on at this tick: another pass of the same tick leaves them alone (one action per item per tick). Raises when either cannot be read: the caller then acts on nothing."""
    skip: set[str] = set()
    _hi, _bt, _silence = _hooks().audit_mod("hand_idle"), _hooks().audit_mod("busy_tell"), _hooks().audit_mod("silence")
    if any_state or (_hi.enabled() and not _handoff.handoff_paused()):
        skip |= {g for g, _r in _hi.due_all(items, now, getattr(env, "is_front", None), _same_session(), _anchored_check(), _sleep_since)}
    if any_state or _bt.enabled():
        isf = getattr(env, "is_front_or_unread", None) or getattr(env, "is_front", None)
        queue = _silence.queued(items, now, env)
        is_front, same, anchored = getattr(env, "is_front", None), _same_session(), _anchored_check()
        skip |= {g for g, r in _bt.due_all(items, now, isf, queue, _bt.hours()) if not (r["kind"] == _bt.KIND_FRONT and _hi.tell_covers(items, g, now, is_front, queue.get(g, ""), same, anchored))}      # an item the idle mover's tell speaks for is not the busy tell's: the hand-on and the pick-up may act on it
    return skip


def _front_pickup_tick(now: "float | None" = None, items: "dict[str, dict[str, Any]] | None" = None, env: Any = None, snap: Any = None,
                       front: "Callable[[str, str], bool] | None" = None, present: "Callable[[str], bool] | None" = None, skip: "Iterable[str]" = (), dry: "list[str] | None" = None) -> list[str]:
    """An idle front agent with an open step of its own gets its turn started (audit/front_pickup.py; no key of its own, it rides `[audit] hourly_line`), run from the ten-minute audit tick after the idle hand-over and the front hand-on and before the
    busy-stretch tell. It is the FALLBACK of the hand-on (`_front_handon_tick`): the hand-on gives such an item to a free background agent, and this starts the front agent's own turn for an item that went to none (no background agent free, or
    none in the project); an item the hand-on acted on at this tick is in `skip`. An open item a front agent of its project moves, whose first open step opens with that agent, that the board shows on an agent (no hold, until, open after, anchor wait
    or decision), that has been quiet for 45 minutes (`front_pickup.QUIET`), whose agent the last agent-state snapshot says is idle (fresh, read, state and pane word both `idle`) and whose pane the owner is not in, gets ONE line to that agent naming the item
    and its open steps, through `tell_woken` (tag `stall`, the kind that asks the agent to act and is a turn for a front agent, as the busy-stretch tell sends it): never more than once an hour per item (`<paths.state>/front-pickup.json`, written
    before the line is sent; a delivery that fails turns the mark into a half-hour backoff, so a push that keeps failing is tried every half hour, not every ten minutes), one turn per agent and at most `front_pickup.MAX_TURNS_PER_TICK` turns per
    tick. The idle hand-over and the busy-stretch tell win over it for an item they act on this tick. The item is read again before the send. Any read that fails (the roles, the snapshot, the fleet's index (a partial one included), the stamp
    folder, the record) logs one line and starts nothing; a record that cannot be read for now (an OSError) is left where it is, only one that is no record is set aside. Stands still while the hourly line is off, in a read-only copy and while
    the board is paused. The tick waits for every delivery's outcome before it returns. `now`, `items`, `env`, `snap`, `front`, `present`, `skip` are for tests and the tick. → the ids a turn was started for AND delivered."""
    _fp = _hooks().audit_mod("front_pickup")
    _hourly = _hooks().audit_mod("hourly")
    _as = _hooks().audit_mod("agent_state")
    if dry is None and (not _hourly.enabled() or _ro.is_read_only() or _handoff.handoff_paused()):
        return []
    now = time.time() if now is None else now
    try:
        if front is None and present is None and not _board_has_front():
            return []      # no front agent on this board: nothing to pick up, and no prompts folder to read
        items = items if items is not None else _hooks().next_report_all(None)
        env = env if env is not None else _silence_env()
        snap = snap if snap is not None else (_as.snapshot() or {})
        front = front or _front_of_project
        present = present or _owner_present_reader(now)
        marks = _fp.read_marks()
    except _fp.Unreadable as e:
        if dry is None:
            _fp.set_aside()      # a record that is torn is set aside so the next tick starts a clean one (an item may be started for once more)
        print(f"audit: front pick-up stands still, its record is unreadable ({e}); it was set aside", file=sys.stderr, flush=True)
        return []
    except Exception as e:  # noqa: BLE001  — nothing is read, nothing is started
        print(f"audit: front pick-up stands still, a read failed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return []
    idle = lambda who: _pane_idle(who, now, snap)      # noqa: E731  — busy, unknown, stale, missing and a pane that is no plain idle one are all "not idle"
    try:
        skip = set(skip) | _other_passes_skip(items, now, env, dry is not None)      # the items another pass of this tick acts on: one action per item per tick
    except Exception as e:  # noqa: BLE001  — what the other passes act on is not known: nothing is started
        print(f"audit: front pick-up stands still, the other passes could not be read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return []
    errors: list[str] = []
    rows = _fp.pick(_fp.due_all(items, now, front, idle, present, _handoff.ho_same, marks, skip, errors), _handoff.ho_same)
    if left := _vm_unseen("audit: front pick-up", present):
        print(left, file=sys.stderr, flush=True)
    if errors:      # one line however many items could not be read
        print(f"audit: front pick-up: {errors[0]}" + (f" (and {len(errors) - 1} more)" if len(errors) > 1 else ""), file=sys.stderr, flush=True)
    sent_: list[tuple[str, "threading.Thread | None", "dict[str, Any]", str]] = []      # (item, the sending thread, its result, the agent) of every line that went out
    for gid, row in rows:
        try:
            item = _load_or(items, gid, dry)
            cur = _fp.due({**items, gid: {**item, "gid": gid}}, gid, now, front, idle, present, _handoff.ho_same, marks, skip)      # read again: the item may have been written, held, closed or handed on since
            if cur is None or not _handoff.ho_same(cur["mover"], row["mover"]):
                continue
            if dry is not None:
                dry.append(f"would wake front agent {row['mover']} about {_gh.shown(gid)} (its own open step)")
                continue
            lead = f"{_gh.shown(gid)} \"{_anc.notice_title(items[gid])}\" ({row['project']})"
            text = f"[stackshot] {_fp.words(cur, lead)}.\n{_notice.no_reply_owed()} → {_telling.notice_link(gid)}"
            _fp.mark(gid, now, items)      # before the send, so it is at most once an hour; a delivery that fails turns it into a half-hour backoff below
            res: dict[str, Any] = {}
            try:
                th = _telling.tell_woken(gid, _hooks().session_id(row["mover"]) or row["mover"], text, tag="stall", result=res)
            except Exception:
                _fp.unmark(gid, now)
                raise
            sent_.append((gid, th, res, row["mover"]))
        except Exception as e:  # noqa: BLE001  — one item never stops the others
            print(f"audit: {gid} front pick-up not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    started: list[str] = []
    for gid, th, res, who in sent_:      # the lines went out together; each is counted once its delivery is known
        if th is not None:
            th.join()
        if th is None or not res.get("ok"):
            _fp.unmark(gid, now)      # the mark becomes the half-hour backoff: a push that keeps failing is not tried every ten minutes
            print(f"audit: {gid} front pick-up not delivered to {who}: {res.get('why') or 'no result'}", file=sys.stderr, flush=True)
            continue
        started.append(gid)
        print(f"audit: {gid} idle front agent {who} told of its own step", file=sys.stderr, flush=True)
    return started


def _front_handon_tick(now: "float | None" = None, items: "dict[str, dict[str, Any]] | None" = None, env: Any = None, snap: Any = None,
                       front: "Callable[[str, str], bool] | None" = None, present: "Callable[[str], bool] | None" = None, dead: "Callable[[str], str] | None" = None,
                       acted: "set[str] | None" = None, dry: "list[str] | None" = None) -> list[str]:
    """An idle front agent's item with an open step of its own goes to a free background agent of its project (audit/front_handon.py; `[audit] hand_idle` must be on, and it rides `[audit] hourly_line` like the pick-up), run from the ten-minute
    audit tick right after the idle hand-over and before the pick-up (`_front_pickup_tick`, its fallback). The item must pass the pick-up's own test (`front_pickup.eligible`: the board shows it on an agent, a front agent of its project moves it, its leading
    open step is that agent's own, the snapshot says the agent is idle, nobody is in that conversation, 45 minutes of quiet) and not have been handed on by the idle pass in the last 24 hours (`metadata.hand_idle`, the hand-over's own guard, written
    by this move too). The new mover is the first free background agent of the item's own project (`hand_idle.pick_free` over `_handoff.handoff_background`: the builders in admission order, then the rest): not the mover of any open item on an agent, and the snapshot says it is
    idle (fresh, read, state `idle`, as the idle hand-over reads it; busy, unknown, stale, missing are not free), and its pane may exist (`handoff_pane`). The move is the idle hand-over's own write (`_handoff.handoff_exec` -> `handoff_write_move`, `via` orphan): the background
    agent heads `needs`, the hand-off record is made from the server and it is told by the hand-off notice; the front agent stays named in `needs` (`Step.keep_frm`) and the item's contact is not touched. One History line says why and names the mover it left.
    Nobody else is told, and never the owner. With none free (or no background agent in the project) nothing is written and the pick-up has the item. `acted` (an out-set the tick gives) receives every item this pass looked at as handed on or tried to
    be, so the pick-up leaves it alone in the same tick: never both on one item. At most `hand_idle.MAX_PER_TICK` items per pass; an item over that cap that a free background agent could take is in `acted` too (left for the next tick, not the pick-up's). A read that fails (roles, snapshot, fleet index (a partial one included), stamp folder) logs one line and hands nothing on.
    `now`, `items`, `env`, `snap`, `front`, `present`, `dead` are for tests and the tick. → the ids handed on."""
    _fh = _hooks().audit_mod("front_handon")
    _hi = _hooks().audit_mod("hand_idle")
    _hourly = _hooks().audit_mod("hourly")
    _as = _hooks().audit_mod("agent_state")
    if dry is None and (not (_hourly.enabled() and _hi.enabled()) or _ro.is_read_only() or _handoff.handoff_paused()):
        return []
    now = time.time() if now is None else now
    acted = acted if acted is not None else set()
    try:
        if front is None and present is None and not _board_has_front():
            return []      # no front agent on this board: nothing to hand on, and no prompts folder to read
        items = items if items is not None else _hooks().next_report_all(None)
        env = env if env is not None else _silence_env()
        snap = snap if snap is not None else (_as.snapshot() or {})
        front = front or _front_of_project
        present = present or _owner_present_reader(now)
        skip = _other_passes_skip(items, now, env, dry is not None)
    except Exception as e:  # noqa: BLE001  — nothing is read, nothing is handed on
        print(f"audit: front hand-on stands still, a read failed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return []
    idle = lambda who: _pane_idle(who, now, snap)      # noqa: E731  — busy, unknown, stale, missing and a pane that is no plain idle one are all "not idle"
    errors: list[str] = []
    rows = _fh.due_all(items, now, front, idle, present, _handoff.ho_same, skip, errors)
    if left := _vm_unseen("audit: front hand-on", present):
        print(left, file=sys.stderr, flush=True)
    if errors:      # one line however many items could not be read
        print(f"audit: front hand-on: {errors[0]}" + (f" (and {len(errors) - 1} more)" if len(errors) > 1 else ""), file=sys.stderr, flush=True)
    if not rows:
        return []
    try:
        if dead is None:
            idx = _sr._sessions_index()
            dead = lambda who: _builder_dead(who, idx)      # noqa: E731
    except Exception as e:  # noqa: BLE001  — whether a name may have a pane is not known: nothing is handed on
        print(f"audit: front hand-on stands still, the fleet's index was not read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return []
    status = lambda who: _state_word(who, now, snap)      # noqa: E731  — the idle hand-over's own free test: the snapshot's word, "" for anything it cannot say, which `pick_free` leaves out
    busy = _hi.busy_movers(items, now)
    handed: list[str] = []
    builders: dict[str, list[str]] = {}      # per project, read once a pass
    for gid, row in rows:
        try:
            if row["project"] not in builders:
                builders[row["project"]] = _hand_idle_builders(row["project"])
            to = _hi.pick_free(builders[row["project"]], busy, status, dead, _handoff.ho_same, row["mover"])
            if not to:
                continue      # none free: the item is the pick-up's
            acted.add(gid)      # from here the item is this pass's, whatever happens: the pick-up leaves it alone at this tick
            if len(handed) >= _hi.MAX_PER_TICK:
                busy.append(to)      # over the cap: left for the next tick, which hands it on; the agent it would take is spoken for, so a later item with none left free still falls to the pick-up
                continue

            def still(item: dict[str, Any], st: "_ho.Step") -> bool:      # under the item lock, on the fresh read: still due, and still with the front agent it was found with; the stamp goes on the metadata the move saves
                cur = _fh.due({**items, st.gid: item}, st.gid, now, front, idle, present, _handoff.ho_same, skip)
                if cur is None or not _handoff.ho_same(cur["mover"], st.frm):
                    return False
                _hi.mark_handed(item.setdefault("metadata", {}), now, st.frm, st.to)
                return True
            st = _ho.Step("move", gid, _fh.why(_sr._session_label(row["mover"])), row["mover"], to, via="orphan", keep_frm=True)
            if dry is not None:
                dry.append(f"{_gh.shown(gid)} would move (idle front agent's own step) from {row['mover']} to {to}")
            elif not _handoff.handoff_exec([st], now, verify=False, recheck=still):
                continue
            handed.append(gid)
            busy.append(to)
            if dry is None:
                _admission.stamp(to, now)      # the builder was handed an item now: the tie-break between equal loads (service/admission.py)
            if dry is None:
                print(f"audit: {gid} idle front agent {row['mover']}'s own step, handed to {to}", file=sys.stderr, flush=True)
        except Exception as e:  # noqa: BLE001  — one item never stops the others
            acted.add(gid)
            print(f"audit: {gid} front hand-on not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return handed


def _hand_idle_builders(project: str) -> list[str]:
    """The sessions an idle item of `project` may be handed to, best first: the project's own background agents (`_handoff.handoff_background`) and no other project's. A project's work is built, reviewed and released by its
    own builder, so a builder of an unrelated project is never a candidate, however idle. A project with no free background agent of its own keeps the item, and `_hand_idle_tick` says so to its -main agent.
    The tick narrows this list to the builders for an item whose mover is a builder or a front agent (`_hand_idle_receivers`)."""
    return list(_handoff.handoff_background(project))


def _hand_idle_receivers(project: str) -> list[str]:
    """The project's background agents whose mandate is no builder's (`_handoff.handoff_ranked` class 2: not build, maintain, merge or engineer; a receiver of anchors or deliveries, say). Front agents are in no
    class, so they are never here and never a candidate."""
    return [n for c, _o, n in _handoff.handoff_ranked(project) if c >= 2]


def _hand_idle_build_only(cands: list[str], receivers: list[str]) -> list[str]:
    """`cands` less the receivers: build work (an item whose mover is a builder or a front agent) is handed to a builder alone, and the order is kept."""
    return [c for c in cands if not any(_handoff.ho_same(r, c) for r in receivers)]


def _busy_refs(gid: str, item: dict[str, Any]) -> "tuple[list[str], str]":
    """(the pull requests as `owner/repo#n`, the branch) of an item for the hand-over note of a busy mover's item: the pull requests of the anchors scoped to it, the branch from one of them (`head_ref` or `branch`) or the item's own `branch`, "" when none is recorded. A store that cannot be read gives none."""
    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    prs: list[str] = []
    branch = str(meta.get("branch") or "")
    try:
        for a in _item_read._scoped_anchors(str(meta.get("project") or ""), gid):
            m = re.search(r"github\.com/([^/\s]+/[^/\s]+)/pull/(\d+)", str(a.get("url") or ""))
            if m:
                prs.append(f"{m.group(1)}#{m.group(2)}")
                branch = branch or str(a.get("head_ref") or a.get("branch") or "")
    except Exception:  # noqa: BLE001
        pass
    return prs[:3], branch[:80]


def _hand_idle_tick(now: float | None = None, items: "dict[str, dict[str, Any]] | None" = None, env: Any = None, status: "Callable[[str], str] | None" = None,
                    dead: "Callable[[str], str] | None" = None, dry: "list[str] | None" = None) -> list[str]:
    """Idle items go to a free builder (audit/hand_idle.py, `[audit] hand_idle`, on by default), run from the ten-minute audit tick right after the hourly line: an open item on an agent whose newest audit line is
    `idle, nothing verified` and that nothing has moved since goes to the first free builder (a background agent of its own project, never another project's; one the fleet's last agent-state push says is idle, and
    that moves no open item on an agent: a builder that is busy, missing from the push or not read is not free), by the minute hand-off pass's own write (`_handoff.handoff_exec` → `_handoff.handoff_write_move`, as the audit's orphan hand-over does): the builder heads `needs`, the hand-off record is made
    from the server and the builder is told. One History line says why and names the mover it left. The project's -main agent gets one message that asks nothing. With no builder free nothing moves: a History
    line says so and -main is told once per item per 24 hours. An item its mover STARTED (`hand_idle.started_reason`: a taken hand-off, a step in progress or done, a running subagent, ...) stays with the mover, whom `_mover_tell_tick` tells every hour, and nothing is written for it here, unless the mover is asleep, was told since its sleep began and that tell is at least `hand_idle.SLEEPER_BOUND` (2 hours) old: it is then handed on like any other. A started item that is RED on the board's label (`last_activity.red`) with its mover mid-turn on other work (the agent-state snapshot's busy) and no subagent running on it is handed on too, with a note of why, its last timeline line, the branch and the pull request (`hand_idle.busy_started`, `hand_idle.busy_why`); at most `hand_idle.BUSY_MAX_PER_TICK` such per pass, and with no builder free nothing is written for it. No message goes to the owner and no step is made for him. At most `hand_idle.MAX_PER_TICK` items are handed on per pass and one per item per 24 hours.
    `now`, `items`, `env`, `status`, `dead` are for tests and the tick. → the ids handed on."""
    _hi = _hooks().audit_mod("hand_idle")
    if dry is None and (not _hi.enabled() or _ro.is_read_only() or _handoff.handoff_paused()):
        return []
    now = time.time() if now is None else now
    items = items if items is not None else _hooks().next_report_all(None)
    env = env if env is not None else _silence_env()
    front = env.is_front if hasattr(env, "is_front") else None
    same, anchored = _same_session(), _anchored_check()      # an item its mover STARTED (hand_idle.started_reason, read as the balancer reads it) is due only when the mover sleeps, was told since its sleep began and that tell is at least SLEEPER_BOUND old (`_sleep_since`), or is RED on the label with its mover mid-turn on other work (`hand_idle.busy_started`); otherwise it stays with the mover, whom the mover tell tells
    if status is None or dead is None:
        idx = _sr._sessions_index()
        snap = _hooks().audit_mod("agent_state").snapshot() or {}      # the fleet's last agent-state push, read once for the pass: none is {}, which reads every agent unknown
        status = status or (lambda who: _state_word(who, now, snap))
        dead = dead or (lambda who: _builder_dead(who, idx))
    busy_on = lambda who: status(who) == "busy"      # noqa: E731  — mid-turn by the agent-state snapshot's word; no word is not busy
    rows = _hi.due_all(items, now, front, same, anchored, _sleep_since, busy_on)      # a started item of a mover that sleeps on after its tell (`hand_idle.SLEEPER_BOUND`) is due too
    stays = {gid: (why, f"audit: {_gh.shown(gid)} idle, not handed on: {why}") for gid, why in _hi.held_back(items, now, {g for g, _r in rows}, front, same, anchored)}
    left = {r["mover"] for _g, r in rows if _vm_blind(r["mover"], now)}      # nothing is moved from a blind VM session and nothing wakes it
    rows = [(g, r) for g, r in rows if r["mover"] not in left]
    if said := _vm_left("audit: hand-idle", left):
        _say_pass(said, dry)
    if not rows:
        _handoff.log_skips("audit: hand-idle", stays)
        return []
    busy = _hi.busy_movers(items, now)
    moved_busy = 0      # items taken from a busy mover this pass (`hand_idle.BUSY_MAX_PER_TICK`)
    handed: list[str] = []
    told: dict[str, list[tuple[str, str]]] = {}      # -main agent -> (item, line) of its message
    told_mover: dict[str, list[tuple[str, str]]] = {}      # mover -> (item, line) of its message: an idle item with no builder free tells the session that holds it
    builders: dict[str, list[str]] = {}      # per project, read once a pass (the role map is not read again for every item)
    mains: dict[str, str] = {}
    receivers: dict[str, list[str]] = {}      # per project, read once a pass
    for gid, row in rows:
        if len(handed) >= _hi.MAX_PER_TICK or (row.get("busy") and moved_busy >= _hi.BUSY_MAX_PER_TICK):
            stays[gid] = ("cap", f"audit: {_gh.shown(gid)} idle, not handed on: this pass has moved its limit")
            continue
        try:
            if row["project"] not in builders:
                builders[row["project"]] = _hand_idle_builders(row["project"])
                mains[row["project"]] = _agents._main_agent(row["project"])
            if row["project"] not in receivers:
                receivers[row["project"]] = _hand_idle_receivers(row["project"])
            cands = builders[row["project"]]
            recv = receivers[row["project"]]
            if (any(_handoff.ho_same(c, row["mover"]) for c in cands) and not any(_handoff.ho_same(r, row["mover"]) for r in recv)) or (front is not None and front(row["mover"], row["project"])):      # build work (its mover builds, or is a front agent) goes to a builder alone; any other item keeps the whole list
                cands = _hand_idle_build_only(cands, recv)
            to = _hi.pick_free(cands, busy, status, dead, _handoff.ho_same, row["mover"])
            main = mains[row["project"]]
            if main and _members.is_member(main):
                main = ""      # the owner is told nothing by this pass, whatever the page names as -main
            lead = f"{_gh.shown(gid)} \"{_anc.notice_title(items[gid])}\" ({row['project']})"
            if to:
                def still(item: dict[str, Any], st: "_ho.Step") -> bool:      # under the item lock, on the fresh read: still due, and still with the mover it was found with; the stamp goes on the metadata the move saves
                    cur = _hi.due({**items, st.gid: item}, st.gid, now, front, same, anchored, _sleep_since, busy_on)
                    if cur is None or not _handoff.ho_same(cur["mover"], st.frm):
                        return False
                    _hi.mark_handed(item.setdefault("metadata", {}), now, st.frm, st.to)
                    return True
                was = _sr._session_label(row["mover"])
                why = f"{_hi.WHY}; {was} was asleep and was told, so after {int(_hi.SLEEPER_BOUND // 3600)} hours it went on" if row.get("sleeper") else _hi.WHY      # the History line and the notice say why it left a mover that had started it
                if row.get("busy"):
                    prs, branch = _busy_refs(gid, items[gid])
                    why = _hi.busy_why(items[gid], was, prs, branch)      # the hand-over note: why, the last timeline line, the branch and the pull request (or none)
                st = _ho.Step("move", gid, f"{why} (it was with {was})", row["mover"], to, via="orphan")
                if dry is not None:
                    dry.append(f"{_gh.shown(gid)} would move (idle) from {row['mover']} to {to}")
                elif not _handoff.handoff_exec([st], now, verify=False, recheck=still):
                    continue
                handed.append(gid)
                moved_busy += 1 if row.get("busy") else 0
                busy.append(to)
                if dry is None:
                    _admission.stamp(to, now)
                if main:
                    told.setdefault(main, []).append((gid, f"{lead}: no activity for an hour and nothing the audit could verify, so it went from {_sr._session_label(row['mover'])} to {_sr._session_label(to)}" + (", its mover being asleep after the tell" if row.get("sleeper") else ", its mover being busy on other work" if row.get("busy") else "")))
                if dry is None:
                    print(f"audit: {gid} idle, handed from {row['mover']} to {to}", file=sys.stderr, flush=True)
            elif row.get("busy"):
                stays[gid] = ("busy", f"audit: {_gh.shown(gid)} idle, not handed on: its mover is busy and no builder is free")
                continue      # no free builder for a started item of a busy mover: nothing is written or said here; the mover tell (`_mover_tell_tick`) goes on every hour
            elif not row["told_none"] or row["mover_due"]:
                with _writes.ITEM_LOCK:
                    item = _load_or(items, gid, dry)
                    cur = _hi.due({**items, gid: item}, gid, now, front, same, anchored, _sleep_since)
                    if cur is None or not _handoff.ho_same(cur["mover"], row["mover"]):
                        continue
                    first_none, tell_mover = not cur["told_none"], cur["mover_due"] and not _members.is_member(cur["mover"])      # under the lock, on the fresh read: what is still owed
                    if tell_mover:
                        slept = _sleep_since(cur["mover"])      # a mover asleep is told once per sleep: the tell it already got since it went to sleep is not repeated
                        if slept and _hi.told_since(item.get("metadata"), slept, now):
                            tell_mover = False
                    if not first_none and not tell_mover:
                        continue
                    meta = item.setdefault("metadata", {})
                    tell_main = bool(main) and not _handoff.ho_same(main, row["mover"])      # a -main agent that is the mover itself is told once, as the mover
                    if first_none:
                        _hi.mark_none(meta, now)
                    if tell_mover:
                        _hi.mark_mover_told(meta, now)
                    if first_none or cur["mover_first"]:      # one History line for the first tell of a stretch; the hourly repeats write none
                        parts = ([f"a summary goes to {_sr._session_label(main)}" if tell_main else "the project has no -main agent to tell" if not main else ""] if first_none else [])
                        parts += [f"the audit tells {_sr._session_label(row['mover'])} every hour while it stays idle"] if tell_mover else []
                        if any(parts):
                            _stall.note(meta, now, "no activity for an hour and nothing verified, but no builder was free to take it: " + ", and ".join(x for x in parts if x))
                    _save_or(gid, item, "audit: idle, no builder free", dry)
                if first_none and tell_main:
                    told.setdefault(main, []).append((gid, f"{lead}: no activity for an hour and nothing the audit could verify, and no builder was free to take it, so it stays with {_sr._session_label(row['mover'])}"))
                if tell_mover:
                    hours = _hi.idle_hours(cur["since"], now)
                    told_mover.setdefault(row["mover"], []).append((gid, f"{lead}: no activity on it for about {hours} hour{'s' if hours != 1 else ''} and nothing the audit could verify, and no builder was free to take it. If you are at work on it, write a line on it; if you are not, say what blocks it or hand it on. The audit tells you again every hour while it stays idle"))
                if dry is None:
                    print(f"audit: {gid} idle, no builder free" + (", mover told" if tell_mover else ""), file=sys.stderr, flush=True)
            else:
                stays[gid] = ("no builder", f"audit: {_gh.shown(gid)} idle, not handed on: no builder is free, and that was said already")
        except Exception as e:  # noqa: BLE001  — one item never stops the others
            print(f"audit: {gid} idle item not handed on: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    _handoff.log_skips("audit: hand-idle", stays)
    if dry is not None:
        dry.extend(f"would tell {main} about {', '.join(_gh.shown(g) for g, _l in pairs)}" for main, pairs in told.items())
        dry.extend(f"would wake {mover} (idle, no builder free) about {', '.join(_gh.shown(g) for g, _l in pairs)}" for mover, pairs in told_mover.items())
        return handed
    for main, pairs in told.items():
        try:
            gids, lines = [g for g, _l in pairs], [l for _g, l in pairs]
            body = lines[0] + "." if len(lines) == 1 else f"{len(lines)} items had no activity for an hour and nothing the audit could verify:\n" + "\n".join("- " + x for x in lines)
            _telling.tell_news(dict(pairs), ",".join(gids), _hooks().session_id(main) or main, f"[stackshot] {body}\n{_notice.nothing_asked()} → "
                        + (_telling.notice_link(gids[0]) if len(gids) == 1 else _inst.BOARD_URL), tag="stall_summary")
        except Exception as e:  # noqa: BLE001
            print(f"audit: {main} not told of the idle items: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    for mover, pairs in told_mover.items():
        try:
            gids, lines = [g for g, _l in pairs], [l for _g, l in pairs]
            body = lines[0] + "." if len(lines) == 1 else f"{len(lines)} items of yours have had no activity and no builder was free to take them:\n" + "\n".join("- " + x for x in lines)
            _telling.tell_woken(",".join(gids), _hooks().session_id(mover) or mover, f"[stackshot] {body}\n{_notice.no_reply_owed()} → "
                                + (_telling.notice_link(gids[0]) if len(gids) == 1 else _inst.BOARD_URL), tag="stall")
        except Exception as e:  # noqa: BLE001
            print(f"audit: {mover} not told of its idle items: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return handed


def _mover_tell_tick(now: float | None = None, items: "dict[str, dict[str, Any]] | None" = None, env: Any = None, skip: "Iterable[str]" = (), dry: "list[str] | None" = None) -> list[str]:
    """The idle mover's tell (audit/hand_idle.py `tell_all`, `[audit] mover_tell`, on by default), its own pass of the ten-minute audit tick that runs whether or not `[audit] hand_idle` is on: an open item on an agent that reads neither
    waiting nor queued behind another of its mover's, whose newest audit line says `idle, nothing verified` and that nothing has moved since, tells its mover that it has had no update for over an hour, at most once per `hand_idle.MOVER_EVERY`
    (the clock is `metadata.hand_idle.mover_told_at`, the one the free-builder pass shares, so the two never tell twice), until the mover works on the item or hands it back. The item goes to nobody and no builder is looked for; the owner is
    never told. The record is saved before anything is sent; one History line is written for the first tell of a stretch. Stands still in a read-only copy and while the board is paused. A front agent's item with a step open (told since the hour of silence) is told only when the front hand-on did not act on it at this tick (`skip`) and the pick-up (`front_pickup`) and the busy-stretch tell did not tell it within the hour: one message per item per hour between them. `now`, `items`, `env`, `skip` are for tests and the tick. → the ids told."""
    _hi = _hooks().audit_mod("hand_idle")
    _silence = _hooks().audit_mod("silence")
    if dry is None and (_ro.is_read_only() or _handoff.handoff_paused()):
        return []
    now = time.time() if now is None else now
    items = items if items is not None else _hooks().next_report_all(None)
    env = env if env is not None else _silence_env()
    front = env.is_front if hasattr(env, "is_front") else None
    queue = _silence.queued(items, now, env)      # read once for the pass
    same, anchored = _same_session(), _anchored_check()
    try:      # which gate left an item with an idle line alone: one journal line per item and gate, no message (a front agent's item the tell covers is no skip)
        _handoff.log_skips("audit: idle", {gid: (gate, f"audit: {_gh.shown(gid)} idle line, left alone: {gate}") for gid, gate in _hi.skips(items, now, front, queue, same, _hi.tell_enabled())})
    except Exception as e:  # noqa: BLE001  — the log is no reason to lose the tell
        print(f"audit: skipped idle lines not named: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    if dry is None and not _hi.tell_enabled():
        return []
    rows = _hi.tell_all(items, now, front, queue, same, anchored)
    if any(r["front_open"] for _g, r in rows):
        _fp = _hooks().audit_mod("front_pickup")
        try:
            marks = _fp.read_marks()
        except Exception:  # noqa: BLE001  — a record that cannot be read: no front agent is told this tick
            marks = None
        held = set(skip)
        rows = [(g, r) for g, r in rows if not r["front_open"] or (marks is not None and g not in held and not _fp.marked_recently(marks, g, now) and not _fp.told_lately(meta_of(items[g]), now, False))]
    left = {r["mover"] for _g, r in rows if _vm_blind(r["mover"], now)}
    rows = [(g, r) for g, r in rows if r["mover"] not in left]
    if said := _vm_left("audit: idle mover tell", left):
        _say_pass(said, dry)
    if not rows:
        return []
    done: list[str] = []
    facts_memo: list[Any] = []      # the wait facts, read once for the tick and only if an item is told
    told: dict[str, list[tuple[str, str]]] = {}      # mover -> (item, line) of its message
    for gid, row in rows:
        try:
            mover = row["mover"]
            with _writes.ITEM_LOCK:
                item = _load_or(items, gid, dry)
                cur = _hi.tell_due({**items, gid: item}, gid, now, front, queue.get(gid, ""), same, anchored)      # read again under the lock: the item may have been written, held, handed back or told of since
                if cur is None or not _handoff.ho_same(cur["mover"], mover):
                    continue
                slept = _sleep_since(mover)      # a mover asleep is told once per sleep: the tell it already got since it went to sleep is not repeated
                if slept and _hi.told_since(item.get("metadata"), slept, now):
                    continue
                meta = item.setdefault("metadata", {})
                _hi.mark_mover_told(meta, now)
                if cur["mover_first"]:      # one History line for the first tell of a stretch; the hourly repeats write none
                    who = _sr._session_label(mover)
                    if cur["started"] and slept:      # a started item of a sleeper: the tell is the one it gets, and the item goes on if it still sleeps after the bound
                        _stall.note(meta, now, f"no activity for an hour and nothing verified, but {who} has started it and is asleep: the audit tells {who} once, and the item goes to a free builder if {who} is still asleep {int(_hi.SLEEPER_BOUND // 3600)} hours on")
                    else:
                        _stall.note(meta, now, (f"no activity for an hour and nothing verified, but {who} has started it, so it stays with {who} and goes to no builder while it is awake: " if cur["started"] else "no activity for an hour and nothing verified: ") + f"the audit tells {who} every hour until it works on the item or hands it back")
                _save_or(gid, item, "audit: idle mover told", dry)
                hint = _wait_fixes.idle_wait_hint(gid, item, mover, now, facts_memo)      # what its steps' words wait on, as the update call that sets it (wait_end.idle_hint)
            lead = f"{_gh.shown(gid)} \"{_anc.notice_title(items[gid])}\" ({row['project']})"
            told.setdefault(mover, []).append((gid, (f"{lead}: your item has had no write for over an hour (a step is open on it, and the item is not handed to anyone); write a step done or a work line on it, or hand the step on" if cur["front_open"]
                                                     else f"{lead}: your item has had no update for over an hour; update it or hand it back")
                                               + (f". Its steps wait in words, which the audit does not read as a wait: set it with {hint}" if hint else "")))
            done.append(gid)
            if dry is None:
                print(f"audit: {gid} idle, mover {mover} told", file=sys.stderr, flush=True)
        except Exception as e:  # noqa: BLE001  — one item never stops the others
            print(f"audit: {gid} idle mover not told: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    if dry is not None:
        dry.extend(f"would wake {mover} (no update for an hour) about {', '.join(_gh.shown(g) for g, _l in pairs)}" for mover, pairs in told.items())
        return done
    for mover, pairs in told.items():
        try:
            gids, lines = [g for g, _l in pairs], [l for _g, l in pairs]
            body = lines[0] + f", or {PARK_EXIT}." if len(lines) == 1 else f"{len(lines)} items of yours have had no update for over an hour; update each or hand it back, or {PARK_EXIT}:\n" + "\n".join("- " + x for x in lines)
            _telling.tell_woken(",".join(gids), _hooks().session_id(mover) or mover, f"[stackshot] {body}\n{_notice.no_reply_owed()} → "
                                + (_telling.notice_link(gids[0]) if len(gids) == 1 else _inst.BOARD_URL), tag="stall")
        except Exception as e:  # noqa: BLE001
            print(f"audit: {mover} not told of its idle items: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return done


def _stale_wake_tick(now: float | None = None, items: "dict[str, dict[str, Any]] | None" = None, env: Any = None) -> list[str]:
    """The stale wake (audit/stale_wake.py), its own pass of the ten-minute audit tick, no key of its own: it follows `[audit] enabled` and the script mode through `_silence_tick`, so it runs on every board. An open item on an agent with
    no visible activity for over an hour (`last_activity`, strictly more than 60 minutes) wakes its mover once with a message naming the item and its last line. The record `metadata.stale_wake = {at, for}` is saved before anything is sent,
    and one History line, "woke <mover> at <time>", says so whether or not the mover is online (a message to an offline session waits in its queue). A later write moves the last-activity record on, so a second stale spell wakes again. The
    wake is no activity. Stands still in a read-only copy and while the board is paused. A blind VM session (`_vm_blind`) is not woken and nothing is recorded, so it is woken once it reads again. → the ids woken."""
    _sw = _hooks().audit_mod("stale_wake")
    _silence = _hooks().audit_mod("silence")
    if _ro.is_read_only() or _handoff.handoff_paused():
        return []
    now = time.time() if now is None else now
    items = items if items is not None else _hooks().next_report_all(None)
    env = env if env is not None else _silence_env()
    rows = _sw.stale_wake_rows(items, now, _silence.queued(items, now, env), getattr(env, "is_front", None))
    left = {r["mover"] for _g, r in rows if _vm_blind(r["mover"], now)}
    rows = [(g, r) for g, r in rows if r["mover"] not in left]
    if said := _vm_left("audit: stale wake", left):
        print(said, file=sys.stderr, flush=True)
    done: list[str] = []
    told: dict[str, list[tuple[str, str]]] = {}      # mover -> (item, line) of its message
    for gid, row in rows:
        try:
            with _writes.ITEM_LOCK:
                item = _svcstore._load(gid)
                cur = _sw.stale_wake_rows({**items, gid: item}, now, _silence.queued({**items, gid: item}, now, env), getattr(env, "is_front", None))
                cur_row = next((r for g, r in cur if g == gid), None)
                if cur_row is None or not _handoff.ho_same(cur_row["mover"], row["mover"]):
                    continue      # read again under the lock: the item may have been written, parked, handed on or woken since
                meta = item.setdefault("metadata", {})
                _sw.mark(meta, now, cur_row["last_at"])
                who = _sr._session_label(row["mover"])
                _stall.note(meta, now, _sw.timeline_line(who, dt.datetime.fromtimestamp(now, _cfg.tz()).strftime("%H:%M")))
                _writes.save(gid, item, note="audit: stale mover woken")
            lead = f"{_gh.shown(gid)} \"{_anc.notice_title(items[gid])}\" ({row['project']})"
            told.setdefault(row["mover"], []).append((gid, _sw.message(lead, cur_row["what"])))
            done.append(gid)
            print(f"audit: {gid} stale, mover {row['mover']} woken", file=sys.stderr, flush=True)
        except Exception as e:  # noqa: BLE001  — one item never stops the others
            print(f"audit: {gid} stale mover not woken: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    for mover, pairs in told.items():
        try:
            gids, lines = [g for g, _l in pairs], [l for _g, l in pairs]
            body = lines[0] if len(lines) == 1 else f"{len(lines)} items of yours have had nothing visible for over an hour:\n" + "\n".join("- " + x for x in lines)
            _telling.tell_woken(",".join(gids), _hooks().session_id(mover) or mover, f"[stackshot] {body}\n{_notice.no_reply_owed()} → "
                                + (_telling.notice_link(gids[0]) if len(gids) == 1 else _inst.BOARD_URL), tag="stall")
        except Exception as e:  # noqa: BLE001
            print(f"audit: {mover} not woken for its stale items: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return done


FOLDED_KEEP = 8      # the finding keys one item's record keeps (metadata.folded_tell.keys)


def _folded_tell_tick(now: float | None = None, items: "dict[str, dict[str, Any]] | None" = None, env: Any = None) -> list[str]:
    """The folded-open tell (audit/folded_open.py), its own pass of the ten-minute audit tick, no key of its own: it follows `[audit] enabled` and the script mode through `_silence_tick`. An open item whose own words say it was
    folded into another item that exists, or that has an open step naming an item completed since, tells its mover once per finding (the key is the kind, the named item and the phrase; the record is `metadata.folded_tell.keys`):
    what was read, the other item's state, and the two ways out. One History line goes on the item. It never completes, moves or edits the item beyond that record. A parked item with a folded phrase is told too. Stands still in
    a read-only copy and while the board is paused. A blind VM session (`_vm_blind`) is not told and no key is recorded, so it is told once it reads again. → the items told."""
    _fo = _hooks().audit_mod("folded_open")
    _silence = _hooks().audit_mod("silence")
    if _ro.is_read_only() or _handoff.handoff_paused():
        return []
    now = time.time() if now is None else now
    items = items if items is not None else _hooks().next_report_all(None)
    env = env if env is not None else _silence_env()
    found = _fo.folded_findings(items, now, _silence.queued(items, now, env), getattr(env, "is_front", None))
    left = {f["mover"] for f in found if _vm_blind(f["mover"], now)}
    found = [f for f in found if f["mover"] not in left]
    if said := _vm_left("audit: folded tell", left):
        print(said, file=sys.stderr, flush=True)
    done: list[str] = []
    told: dict[str, list[tuple[str, str]]] = {}      # mover -> (item, line) of its message
    for f in found:
        gid = f["gid"]
        try:
            with _writes.ITEM_LOCK:
                item = _svcstore._load(gid)
                if not is_open(item):
                    continue
                meta = item.setdefault("metadata", {})
                rec = meta.get("folded_tell") if isinstance(meta.get("folded_tell"), dict) else {}
                keys = [str(k) for k in rec.get("keys") or []]
                if f["key"] in keys:
                    continue
                who = _sr._session_label(f["mover"])
                meta["folded_tell"] = {"keys": [*keys, f["key"]][-FOLDED_KEEP:], "at": now}
                _stall.note(meta, now, (f"the audit read {f['where']} naming {f['other_id']} ({f['other_state']}) and told {who}: the step may already be done by it; check it and tick or drop the step" if f["kind"] == _fo.DONE_ELSEWHERE
                                        else f"the audit read {f['where']} as folded into {f['other_id']} ({f['other_state']}) and told {who}: complete this item as superseded by {f['other_id']}, or reword the step"))
                _writes.save(gid, item, note="audit: folded item told")
            lead = f"{_gh.shown(gid)} \"{_anc.notice_title(items[gid])}\" ({f['project']})"
            told.setdefault(f["mover"], []).append((gid, (f"{lead}: {f['detail']}. The step may already be done by that item; check it, then tick or drop the step" if f["kind"] == _fo.DONE_ELSEWHERE
                                                else f"{lead}: {f['detail']}. If it was folded in, complete this item as superseded by {f['other_id']}; if not, reword the step")))
            done.append(gid)
            print(f"audit: {gid} {f['kind']}, mover {f['mover']} told", file=sys.stderr, flush=True)
        except Exception as e:  # noqa: BLE001  — one item never stops the others
            print(f"audit: {gid} folded item not told: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    for mover, pairs in told.items():
        try:
            gids, lines = [g for g, _l in pairs], [l for _g, l in pairs]
            body = lines[0] if len(lines) == 1 else f"{len(lines)} items of yours read as folded into another:\n" + "\n".join("- " + x for x in lines)
            _telling.tell_woken(",".join(gids), _hooks().session_id(mover) or mover, f"[stackshot] {body}\n{_notice.no_reply_owed()} → "
                                + (_telling.notice_link(gids[0]) if len(gids) == 1 else _inst.BOARD_URL), tag="stall")
        except Exception as e:  # noqa: BLE001
            print(f"audit: {mover} not told of its folded items: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return done


_BALANCE_LOGGED: dict[tuple[str, str], float] = {}   # (item, reason) -> when the balancer last logged it: a lasting line of the pass is one stderr line an hour, not one a minute (an item left alone is `_handoff.log_skips`)
BALANCE_LOG_EVERY = 3600.0


def _balance_log_once(gid: str, key: str, now: float, line: str, every: float | None = None, force: bool = False) -> None:
    """One throttled stderr line of an audit pass (the pass line, a notice nobody can be sent), at most once per `BALANCE_LOG_EVERY` (or `every`) per item and reason (the pass looks at the item every minute for as long as it waits); `force` writes the line
    whatever the last one was and starts the interval afresh."""
    every = BALANCE_LOG_EVERY if every is None else every
    last = _BALANCE_LOGGED.get((gid, key))
    if not force and last is not None and 0 <= now - last < every:
        return
    if len(_BALANCE_LOGGED) > 2000:
        _BALANCE_LOGGED.clear()
    _BALANCE_LOGGED[(gid, key)] = now
    print(line, file=sys.stderr, flush=True)


def _anchored_check() -> "Callable[[str, dict[str, Any]], bool]":
    """`anchored(gid, item)` for `hand_idle.started_reason`: an anchor scoped to the item says a build is in flight; an anchor store that cannot be read counts as one. The store is read once, on first use."""
    cells: dict[str, Any] = {}

    def anchors_of(gid: str, item: dict[str, Any]) -> bool:
        try:
            if "anchors" not in cells:
                cells["anchors"] = _anc.load()
            return bool(_item_read._scoped_anchors(str((meta_of(item)).get("project") or ""), gid, cells["anchors"]))
        except Exception:  # noqa: BLE001
            return True
    return anchors_of


def _same_session() -> "Callable[[Any, Any], bool]":
    """One session under its old and its new name (roles.json) is one: what the balancer and the idle pass read `started_reason` with."""
    ren = _balance_renames()
    return lambda a, b: _handoff.ho_same(a, b) or _balance_current(str(a), ren).casefold() == _balance_current(str(b), ren).casefold()


def _balance_renames() -> dict[str, str]:
    """{an old name of a renamed builder, case-folded: the name it has now} from roles.json (`renamed_to`, which the roles build writes from sala's own list of renames); {} when the file has none or cannot be read."""
    return {k.casefold(): v for k, v in _anc.roles_renamed().items()}


def _balance_current(name: str, renames: dict[str, str]) -> str:
    """The name a builder answers to now: `name` followed through `renames` (a rename chain ends at its last name), else `name` as it is."""
    return _anc.renamed_final(name, renames) or name


def _balance_builders(project: str) -> list[str]:
    """The sessions the balancer may move an item of `project` to, best first: the project's own BUILDERS only (the mandate says build, maintain, merge or engineer: `_handoff.handoff_ranked` classes them 0 and 1). Never another
    project's builder: a project's code is built, reviewed and released by its own builder, and a builder of an unrelated project has a different mandate. With no other builder here the item stays where it is. A reviewer or any
    other background agent is no candidate. Own is anchors.own_listed, as admission reads it: a builder only another page of the hub lists is another project's."""
    ren = _balance_renames()
    out: list[str] = []
    for c, _o, n in _handoff.handoff_ranked(project):      # a page may still list the old name of a renamed builder: the hand-off goes to the name its pane answers to now
        cur = _balance_current(n, ren)
        if c < 2 and not any(cur.casefold() == o.casefold() for o in out):
            out.append(cur)
    return _anc.own_listed(project, out)[0]


def _balance_builder_names() -> list[str]:
    """Every background agent, of any project, whose mandate says build, maintain, merge or engineer and that is not retired (raises when the registry cannot be read): who counts as a builder whose item may be balanced.
    Only the item's mover is judged by this; where an item may go is `_balance_builders` (its own project's builders)."""
    reg = _anc.registry()
    names = [n for n, r in _anc.session_roles(reg).items()
             if r.get("role") == "back" and not r.get("retired") and _router._BUILDER.search(str(((reg.get(r.get("project", "")) or {}).get("agents") or {}).get(n) or ""))]
    ren = _balance_renames()
    return list(dict.fromkeys([*names, *(_balance_current(n, ren) for n in names)]))      # a renamed builder is one builder under both names: its items may be stored under either


def _balance_tick(now: float | None = None, items: "dict[str, dict[str, Any]] | None" = None, env: Any = None, status: "Callable[[str], str] | None" = None,
                  dead: "Callable[[str], str] | None" = None, anchored: "Callable[[str, dict[str, Any]], bool] | None" = None, dry: "list[str] | None" = None) -> list[str]:
    """The balancer (audit/hand_idle.py, `[audit] balance`, on by default), its own minute tick ahead of the hand-off tick, so a move at `balance_minutes` (10) comes before that tick's reminder: an item NOT STARTED (an
    untaken hand-off to a builder) or QUEUED BEHIND its mover's other item (the queue rule over the balancer's own window, whatever `[model] queued_behind` says) that has waited that long goes to the builder of its own project with the fewest open
    items, by the same write as the idle hand-over (`_handoff.handoff_exec` → `_handoff.handoff_write_move`): the builder heads `needs`, the hand-off record is made from the server, the builder is told by the hand-off notice, one History line says
    why. The mover it left is told ONCE, by `tell_woken` (not the message tool, which would name it in `needs` again), to disregard the item. An item its mover started (a taken hand-off, a step status in progress or done, a
    subagent, an anchor, a pull request event) is never moved. `metadata.balance` ({at, from, to, count}) keeps the limits and is written in the save of the move, before anything is sent: one move per item per 24 hours, two
    in all (then the existing ladders have it and -main is told once), three per pass. With NO live builder to take it (another builder than its mover is in the role map and none is usable) the item stays, one History line says so and -main is told once per item per 24 hours, and the pass looks again every minute; with no other builder, or a builder that is no improvement, it is a log line only.
    Only an item whose mover is itself a builder is balanced, and only to builders. The notice to the mover it left is at-most-once (a crash between the save and the send loses it) and is not sent to a pane that is gone. An item the idle
    hand-over moved in the last 24 hours is left alone. Stands still while the audit is off (`[audit] enabled`) or runs in agent mode, while the board is paused, with `[model] handoff` off, and in a read-only copy. Nothing is moved from or to a blind VM session (`_vm_blind`). `now`, `items`, `env`, `status`, `dead`, `anchored` are for tests and the tick; `dry` is `_load_or`'s. → the ids moved."""
    _hi = _hooks().audit_mod("hand_idle")
    if dry is None and (not _hi.balance_enabled() or not _cfg.audit_enabled() or _cfg.audit_mode() != "script" or _ro.is_read_only() or _handoff.handoff_paused() or not _handoff.handoff_on()):
        return []
    now = time.time() if now is None else now
    items = items if items is not None else _hooks().next_report_all(None)
    env = env if env is not None else _silence_env()
    front = getattr(env, "is_front_safe", None) or env.is_front      # a front test that cannot answer counts as front: nothing moves on a guess
    minutes = _hi.balance_minutes()
    cells: dict[str, Any] = {}
    anchored = anchored or _anchored_check()
    try:
        names = _balance_builder_names()
    except Exception as e:  # noqa: BLE001  — with no view of who builds, nothing is judged a builder: nothing moves on a guess
        print(f"balance: builders not read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return []
    same = _same_session()
    is_builder = lambda who: any(same(who, n) for n in names)      # noqa: E731
    if len(names) < 2:
        _balance_log_once("", "few", now, f"balance: only {len(names)} builder{'' if len(names) == 1 else 's'} read, so nothing can move")
    behind = _hi.balance_queue(items, now, minutes * 60.0, front)
    def snap_of() -> Any:      # the fleet's last agent-state push (the shared file), read once for the pass and only when a rule needs it: none is {}, which reads every agent unknown; a file that cannot be read raises
        if "snap" not in cells:
            cells["snap"] = _hooks().audit_mod("agent_state").snapshot() or {}
        return cells["snap"]
    state_of = status or (lambda who: _state_word(who, now, snap_of()))      # "busy" / "idle" / "" (unknown, never idle): what the congested rule reads of a mover, and a builder's freedom
    rows = _hi.balance_all(items, now, minutes, front, behind, same, anchored, is_builder, state_of)
    due_ids = {g for g, _r in rows}
    left = {r["mover"] for _g, r in rows if _vm_blind(r["mover"], now)}
    rows = [(g, r) for g, r in rows if r["mover"] not in left]
    stays: dict[str, tuple[str, str]] = {}      # gid -> (reason, line) of a candidate left where it is: logged once until the reason changes
    for gid in sorted(items, key=_hi._ac._num):      # why a candidate that is not due stays
        if gid in due_ids:
            continue
        try:
            row, why = _hi.balance_look(items, gid, now, minutes, front, behind, same, anchored, is_builder, state_of)
            if row is None and why:
                mover = _hi._ac._item_view(items, gid)[3]
                if _vm_blind(mover, now):      # said once, in the pass's line
                    left.add(mover)
                    continue
                stays[gid] = (why, f"balance: {gid} stays with {mover}: {why}")
        except Exception:  # noqa: BLE001  — a line of the journal never stops the pass
            continue
    def pass_line(moved_n: int) -> None:      # one line per pass: at most one per balance_minutes, at once when something moved or the builders read changed
        if dry is not None:
            return
        try:
            scope = [g for g, it in items.items() if is_open(it) and (m := _hi._ac._item_view(items, g)[3]) and is_builder(m)]
            line = f"balance: pass: open {len(scope)}, queued {len([g for g in behind if g in scope])}, due {len(rows)}, moved {moved_n}, builders [{', '.join(names)}]"
            _balance_log_once("", "pass:" + ",".join(names), now, line, every=max(minutes, 0.0) * 60.0, force=moved_n > 0)
        except Exception:  # noqa: BLE001
            pass
    def say_left() -> None:
        if said := _vm_left("balance", left):
            _balance_log_once("", said, now, said) if dry is None else _say_pass(said, dry)
    if not rows:
        say_left()
        _handoff.log_skips("balance", stays)
        pass_line(0)
        return []
    pane_dead = dead      # the former mover's notice is skipped only for a pane that is gone, never for a sleeper (a line to it wakes it)
    if status is None or dead is None:
        idx = _sr._sessions_index()
        status = status or state_of
        pane_dead = dead or (lambda who: _handoff.handoff_pane(who, idx))
        dead = dead or (lambda who: _builder_dead(who, idx))
    usable = dead
    def unless_blind(who: str) -> str:      # a blind VM session takes nothing
        if _vm_blind(who, now):
            left.add(who)
            return _hi.UNREAD
        return usable(who)
    dead = unless_blind
    load = _hi.load_counts(_hi.busy_movers(items, now), same)
    moved: list[str] = []
    gone: list[tuple[str, str, str]] = []      # (the mover it left, the item, who has it now): the former mover's notice
    told: dict[str, list[tuple[str, str]]] = {}      # -main agent -> (item, line) of its message
    builders: dict[str, list[str]] = {}      # per project, read once a pass
    mains: dict[str, str] = {}
    for gid, row in rows:
        if len(moved) >= _hi.BALANCE_MAX_PER_TICK:
            stays[gid] = ("cap", f"balance: {gid} stays with {row['mover']}: this pass has moved its limit")
            continue
        try:
            project = row["project"]
            if project not in builders:
                builders[project] = _balance_builders(project)
                mains[project] = _agents._main_agent(project)
            main = mains[project]
            if main and _members.is_member(main):
                main = ""      # the owner is told nothing by this pass
            lead = f"{_gh.shown(gid)} \"{_anc.notice_title(items[gid])}\" ({project})"
            if row["capped"]:
                with _writes.ITEM_LOCK:
                    item = _load_or(items, gid, dry)
                    cur = _hi.balance_due({**items, gid: {**item, "gid": gid}}, gid, now, minutes, front, behind, same, anchored, is_builder, state_of)
                    if cur is None or not cur["capped"] or not same(cur["mover"], row["mover"]):
                        continue
                    meta = item.setdefault("metadata", {})
                    _hi.mark_balance_capped(meta, now)
                    _stall.note(meta, now, f"already moved {_hi.BALANCE_LIFETIME} times by the balancer, so it stays with {_sr._session_label(row['mover'])} and the ladders have it: " + (f"a summary goes to {_sr._session_label(main)}" if main else "the project has no -main agent to tell"))
                    _save_or(gid, item, "balance: at its lifetime cap", dry)
                if main:
                    told.setdefault(main, []).append((gid, f"{lead}: it was moved {_hi.BALANCE_LIFETIME} times to balance the builders and is still not started, so the balancer leaves it with {_sr._session_label(row['mover'])} to the ladders"))
                if dry is None:
                    print(f"balance: {gid} at its lifetime cap", file=sys.stderr, flush=True)
                continue
            if row["kind"] == "congested":      # a free builder only (no open item, a pane, idle by the snapshot): none free, the item stays and the pass looks again next minute
                to, skipped = _hi.pick_free_why(builders[project], load, status, dead, same, row["mover"], row["tried"], front, project)
                if not to:
                    stays[gid] = ("congested", f"balance: {gid} stays with {row['mover']}: it holds {len(row['held'])} started items, but no builder is free" + (f" ({', '.join(skipped)})" if skipped else ""))
                    continue
            else:
                to = _hi.pick_least(builders[project], load, status, dead, same, row["mover"], row["tried"], front, project)
            if to and row["kind"] != "congested" and not _hi.balance_ok(row["kind"], _hi.load_of(load, to, same), _hi.load_of(load, row["mover"], same)):
                stays[gid] = ("load", f"balance: {gid} stays with {row['mover']}: no builder has few enough open items")      # silent otherwise: a spread that is as good as it can be is no news
            elif to:
                def still(item: dict[str, Any], st: "_ho.Step") -> bool:      # under the item lock, on the fresh read: still due and still with the mover it was found with; the record goes on the metadata the move saves
                    cur = _hi.balance_due({**items, st.gid: item}, st.gid, now, minutes, front, behind, same, anchored, is_builder, state_of)
                    if cur is None or cur["capped"] or not same(cur["mover"], st.frm):
                        return False
                    _hi.mark_balanced(item.setdefault("metadata", {}), now, st.frm, st.to)
                    return True
                why = _hi.congested_why(row["held"], skipped, _gh.shown) if row["kind"] == "congested" else _hi.balance_why(row["kind"], minutes)
                st = _ho.Step("move", gid, why + f" (it was with {_sr._session_label(row['mover'])})", row["mover"], to, via="orphan")
                try:
                    if dry is not None:
                        dry.append(f"{_gh.shown(gid)} would move ({row['kind']}) from {row['mover']} to {to}")
                    ok = dry is not None or bool(_handoff.handoff_exec([st], now, verify=False, recheck=still))
                except Exception as e:  # noqa: BLE001  — a send after the save failed: the move itself was made when the item carries this pass's record
                    print(f"balance: {gid} sending after the move failed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
                    ok = (((meta_of(_svcstore._load(gid))).get(_hi.BALANCE_KEY) or {}).get("at") == now)
                if not ok:
                    continue
                moved.append(gid)
                _hi.shift(load, row["mover"], to, same)
                gone.append((row["mover"], gid, to))
                if dry is None:
                    print(f"balance: {gid} {row['kind']}, moved from {row['mover']} to {to}", file=sys.stderr, flush=True)
            elif not _hi.balance_others(builders[project], row["mover"], row["tried"], same, front, project):
                stays[gid] = ("alone", f"balance: {gid} stays with {row['mover']}: no other builder to move it to")      # a mover that is the only builder has nobody to lose: no note, no message
            elif any(_vm_blind(c, now) for c in _hi.balance_others(builders[project], row["mover"], row["tried"], same, front, project)):
                continue      # a builder may be free and its VM does not say: no note that there is none
            else:
                with _writes.ITEM_LOCK:
                    item = _load_or(items, gid, dry)
                    cur = _hi.balance_due({**items, gid: {**item, "gid": gid}}, gid, now, minutes, front, behind, same, anchored, is_builder, state_of)
                    if cur is None or cur["capped"] or cur["told_none"] or not same(cur["mover"], row["mover"]):
                        continue
                    meta = item.setdefault("metadata", {})
                    _hi.mark_balance_none(meta, now)
                    _stall.note(meta, now, f"not started or queued for {minutes:g} min, but no live builder could take it, so it stays with {_sr._session_label(row['mover'])}: " + (f"a summary goes to {_sr._session_label(main)}" if main else "the project has no -main agent to tell"))
                    _save_or(gid, item, "balance: no live builder", dry)
                if main:
                    told.setdefault(main, []).append((gid, f"{lead}: not started or queued for {minutes:g} min, and no live builder could take it, so it stays with {_sr._session_label(row['mover'])}"))
                if dry is None:
                    print(f"balance: {gid} no live builder", file=sys.stderr, flush=True)
        except Exception as e:  # noqa: BLE001  — one item never stops the others
            print(f"balance: {gid} not balanced: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    say_left()
    if dry is not None:
        dry.extend(f"would tell {main} about {', '.join(_gh.shown(g) for g, _l in pairs)} (staying put)" for main, pairs in told.items())
        return moved
    for frm in dict.fromkeys(f for f, _g, _t in gone):      # the former mover is told once per item it left, in one message however many: only for an item this pass moved
        try:
            if _telling.front_keeper(frm, "")[0] or _members.is_member(frm) or not _ho.is_session_name(frm) or pane_dead(frm):
                continue      # a front agent is never sent it unmarked; a pane that is gone cannot take it (and a failed send would leave an `undelivered` note on the item that just moved)
            mine = [(g, t) for f, g, t in gone if f == frm]
            if len(mine) == 1:
                text = f"Disregard: {_gh.shown(mine[0][0])} is now with {_sr._session_label(mine[0][1])}. Drop it, stop any work or subagent on it, and write nothing to it. No reply is owed."
            else:
                text = (f"Disregard: {len(mine)} items are now with other sessions:\n" + "\n".join(f"- {_gh.shown(g)} is now with {_sr._session_label(t)}" for g, t in mine)
                        + "\nDrop them, stop any work or subagent on them, and write nothing to them. No reply is owed.")
            _telling.tell_woken(",".join(g for g, _t in mine), _hooks().session_id(frm) or frm, text, tag="balance")
        except Exception as e:  # noqa: BLE001
            print(f"balance: {frm} not told to disregard: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    for main, pairs in told.items():
        try:
            gids, lines = [g for g, _l in pairs], [l for _g, l in pairs]
            body = lines[0] + "." if len(lines) == 1 else f"{len(lines)} items stay where they are:\n" + "\n".join("- " + x for x in lines)
            _telling.tell_news(dict(pairs), ",".join(gids), _hooks().session_id(main) or main, f"[stackshot] {body}\n{_notice.nothing_asked()} → "
                        + (_telling.notice_link(gids[0]) if len(gids) == 1 else _inst.BOARD_URL), tag="stall_summary")
        except Exception as e:  # noqa: BLE001
            print(f"balance: {main} not told: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    _handoff.log_skips("balance", stays)
    pass_line(len(moved))
    return moved
