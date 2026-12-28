"""update_tell.py: what a saved update tells and whom: the page debt it charges, then the notices to the sessions the write concerns.

Moved out of service/update.py, which calls `charge_page` after the save, publishes, then calls `notify`, so every notice is sent in the order it was. This module imports nothing of update."""
from __future__ import annotations

import sys
from typing import Any

from stackshot.anchors import anchor_sweep as _asweep
from stackshot.fleet.sessions_registry import _session_label
from stackshot.github import ghsync as _gh
from stackshot.model import member_gates as _mgates
from stackshot.model.item import is_completed, is_open
from stackshot.model.needs import _needs_kinds, _needs_sessions
from stackshot.service import item_read as _item_read
from stackshot.service import telling as _telling
from stackshot.service import wakes as _wakes
from stackshot.service import writes as _writes
from stackshot.service.update_hooks import Hooks


def charge_page(h: Hooks, gid: str, item: dict[str, Any], meta: dict[str, Any], debtor: str, *, was: Any, state_change: bool, closing: bool, reopening: bool, status: str, outcome: str, superseded_by: str,
                now_parked: bool, was_parked: bool, description: str, next_touch: Any, needs_set: bool, clear_needs: bool, due: str, clear_due: bool, hold: bool, clear_hold: bool,
                wake: str, clear_wake: bool, after_set: bool, clear_after: bool) -> tuple[str, bool]:
    """Charge the project page's debt for a write that changed the item's state, and tell its keeper where the keeper is owed a notice. Returns the reply's lines and whether the write went to the keeper or router."""
    told = ""
    relayed = False               # this write already went to the project's keeper or router (pilot_relay): one event makes one inbound there
    if state_change and not _writes.terminal_row():     # a terminal-prompt row owes the page nothing: no debt for the script or the keeper, no notice to the router
        stew, role = _telling.pilot_charge(meta.get("project", ""), debtor)
        moved = bool(stew) and role == "name" and h.writer_owes()     # the writer owes it; the keeper only past the grace
        if not moved:
            h.owed_mark(meta.get("project", ""), stew or debtor, gid)
        if stew:
            what = (f"completed ({outcome}{' by ' + _gh.shown(superseded_by) if superseded_by else ''})" if closing else "reopened" if reopening else "completed" if status == "completed" else "parked" if now_parked and not was_parked else "unparked" if clear_hold and was_parked
                    else "changed (" + ", ".join(k for k, v in (("description", description), ("next", next_touch), ("needs", needs_set or clear_needs), ("status", status), ("due", due or clear_due),
                                                                 ("hold", hold or clear_hold), ("wake", wake or clear_wake), ("after", after_set or clear_after)) if v) + ")")
            keeper_moves = h.session_id(_telling.holder(item)) == stew      # the keeper is the item's mover
            text_only = what.startswith("changed (") and not (status or hold or wake or clear_hold or clear_wake)      # not closing, reopening, completed, parked, unparked, nor a status: the page's Current state does not change
            if not moved and keeper_moves and text_only:
                pass          # the debt stays marked (owed_mark above): the audit's page-debt pass and the grace path still catch a stale page
            elif not moved:
                told = _telling.pilot_relay(meta.get("project", ""), gid, item, what, debtor, stew, role)
                relayed = bool(told)
            else:
                loose = not (description or needs_set or clear_needs or status or due or clear_due)   # only next, after, or the hold and its wake
                told = _telling.writer_charge(meta.get("project", ""), gid, debtor, stew, what, loose)
                if is_completed(item) and was != "completed" and _item_read._scoped_anchors(meta.get("project", ""), gid):
                    relayed = bool(_telling.pilot_relay(meta.get("project", ""), gid, item, what, debtor, stew, role,   # the keeper still gets this notice when anchors were scoped to the item; it owes nothing for them: the close's own reply lists the anchors the close ended (anchor_sweep.on_close)
                                                tail=f"no page update is owed by you ({_session_label(debtor)} writes it); this notice is for the anchors scoped to {_gh.shown(gid)}"))
    return told, relayed


def notify(h: Hooks, gid: str, item: dict[str, Any], item_was: dict[str, Any], meta: dict[str, Any], debtor: str, *, told: str, relayed: bool, named: str, before: dict[str, Any], closing: bool, reopening: bool,
           outcome: str, superseded_by: str, reason: str, next: str, was_needs: list[str], needs_replaced: list[str]) -> tuple[str, str]:
    """Tell the mover, the observers, the sessions the item waited on and those it newly names. `told` and `named` are the reply's lines so far; returns both, with the quiet lines a later notice made untrue taken out."""
    heard: list[str] = []         # the mover, when a notice below reached it as mover: its "now needs you" line would double it
    owner_told = _telling.owner_reached(named, relayed)   # tell_owner (the server's naming of the writer above, or a notice below) already told the mover this write: tell_owner_change then adds nothing
    _telling.CLOSE_WAS.item = item_was if closing else None      # a close is told to the mover, which the close dropped from the item
    if closing:                   # the item's mover hears what another session did that it must know
        what_ = f"was completed ({outcome}{' by ' + _gh.shown(superseded_by) if superseded_by else ''}{': ' + reason if reason else ''})"
        t_ = _telling.tell_owner(gid, item, what_, debtor, close=True); told += t_; owner_told = owner_told or _telling.owner_reached(t_, relayed)
        told += _telling.tell_observers(gid, item, what_, debtor)                      # observers hear a close
        rel = _wakes.release_after(gid, outcome, superseded_by, debtor, reason)      # the items that waited on this one: and the movers of the items that name it
        if rel:
            told += f"\n({', '.join(rel)} waited on {gid} and {'is' if len(rel) == 1 else 'are'} released: the sessions in {'its' if len(rel) == 1 else 'their'} needs, else the page keeper, have been told)"
        told += _telling.mentions_reply(gid)
        told += _asweep.on_close(gid, h.publish)      # the anchors scoped to this item that this close left with no open item in their scope end here (rule 1 of anchor_sweep.py), each logged with the call that puts it back
    elif reopening:
        what_ = "was reopened (next: " + (next.strip().splitlines() or [""])[0][:160] + ")"
        t_ = _telling.tell_owner(gid, item, what_, debtor, heard=heard); told += t_; owner_told = owner_told or _telling.owner_reached(t_, relayed)
        told += _telling.tell_observers(gid, item, what_, debtor)                      # observers hear a reopen
        told += _asweep.reopen_note(gid, str(meta.get("project") or ""))      # the anchors its close ended do not come back: the reply names the restore call on the routing log lines (anchor_sweep.reopen_note)
    elif "decision" in _needs_kinds(meta) and "decision" not in was_needs and is_open(item):
        t_ = _telling.tell_owner(gid, item, f"now needs {_mgates.asked_member(meta)}'s call" + (f" (ask: {meta['ask']})" if meta.get("ask") else "")
                         + "".join(f"; {ln}" for ln in h.render_option_lines(item)) + ", set", debtor, decision=True, heard=heard)
        told += t_; owner_told = owner_told or bool(t_)    # a move to decision is never pushed to a front agent mover (the board shows it), so its quiet line counts
    if is_open(item):   # a session newly named in needs gets one notice
        if not (closing or reopening):
            try:
                told += _telling.tell_handback(gid, item, was_needs, debtor, heard)   # a front agent mover hears an item handed back to it alone; nothing else wakes it
            except Exception as e:  # noqa: BLE001  — the write is saved and published; a notice that fails is a stderr line, never a failed write
                print(f"owner: {gid} hand-back not told: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        new_s = [s for s in _needs_sessions(meta) if h.session_id(s) not in {h.session_id(x) for x in [*was_needs, *needs_replaced]}]
        told += _telling.tell_needed(gid, item, new_s, debtor, heard)
        if "decision" in [str(x).lower() for x in was_needs] and "decision" not in _needs_kinds(meta):   # he has decided; the sessions still named move now
            told += _telling.tell_decided(gid, item, [s for s in _needs_sessions(meta) if s not in new_s], debtor, heard)
    try:
        step = _telling.tell_owner_close(gid, item, debtor, closing, heard)   # the front agent mover hears a close by another session at once; a builder's step is never pushed to it
    except Exception as e:  # noqa: BLE001  — the write is saved and published; a notice that fails is a stderr line, never a failed write
        print(f"owner: {gid} step not told: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        step = ""
    if step:
        owner_told = True
        told, named = told.replace(_telling.quiet_line(item), ""), named.replace(_telling.quiet_line(item), "")   # the mover was told after all
        told += step
    if h.session_id(_telling.holder(item)) in heard:
        owner_told = True
    try:
        chg = _telling.tell_owner_change(gid, item, before, debtor, closing, owner_told, relayed, reopening)   # the defect fix: another session's next, needs, check or after change, or its close or reopen
    except Exception as e:  # noqa: BLE001  — the write is saved and published; a notice that fails is a stderr line, never a failed write
        print(f"owner: {gid} change not told: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        chg = ""
    quiet_ = _telling.quiet_line(item)
    if "the notice went to" in chg:       # a front agent mover's "not told" line above was true of the mover, not of the write: the notice went to the page
        told, named = told.replace(quiet_, ""), named.replace(quiet_, "")
    elif chg == quiet_ and quiet_ in told + named:
        chg = ""                          # the reply already says it once
    told += chg
    told += _telling.handoff_notify(gid, item)     # step 2: the new mover of a hand-off this write recorded is told, unless a notice above did
    return told, named
