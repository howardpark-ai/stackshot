"""update_waits.py: the wait helpers an update reads before it runs: whether a date is a bare one, whether the item is parked, the wait as a write would store it, the wait list's plan and note, the notes on a cleared wait, the doing item's wait note, the wait tells, the fix of a loose reason and the frame a wait_basis is judged in.

Every function here reads only its arguments (and the hooks table `update_hooks._hooks()`), never a local of `update_unlocked`; service/update.py imports them back, so `update._wait_is_bare` and the rest keep their names. This module never imports update."""
from __future__ import annotations

import datetime as dt
import re
import sys
from typing import Any

from fastmcp.exceptions import ToolError

from stackshot.anchors import anchors as _anc
from stackshot.core import members as _members
from stackshot.fleet.sessions_registry import _role_name, _session_label
from stackshot.github import ghsync as _gh
from stackshot.model import model as _model
from stackshot.model import model_guards as _mg
from stackshot.model import steps as _steps
from stackshot.model import wait_tells as _wtell
from stackshot.model.bullet_text import _clip_line
from stackshot.model.ids import _norm_id
from stackshot.model.needs import _needs_sessions, _waits_decision
from stackshot.projects import pages as _pages
from stackshot.service import gates as _gates
from stackshot.service import item_read as _item_read
from stackshot.service import wait_gates as _wait_gates
from stackshot.service import wakes as _wakes
from stackshot.service.update_hooks import _hooks
from stackshot.waits import until_write as _uw
from stackshot.waits import wait_list as _wl
from stackshot.waits import wait_list_write as _wlw
from stackshot.waits import waiting as _wt
from stackshot.model.item import is_open, meta_of


_STALE_WAIT_NOTE_MAX = 5


def _wait_is_bare(m: dict[str, Any]) -> bool:
    """A date with nothing else stated beside it: no hold, no kind, no basis, no after link (the date is then a wait on that date alone, outside a hand-off)."""
    return _uw.is_bare(m)


def _parked(meta: dict[str, Any]) -> bool:
    """Does the item hold a wait (a kind, a date or a hold), as the write finds it?"""
    return bool(_model.waits_stored(meta) or meta.get("hold") or meta.get("wait_kind") or _uw.date_of(meta))


def _wait_as_stored(meta: dict[str, Any], model_set: dict[str, Any], model_drop: Any, legacy_goes: bool = False) -> dict[str, Any]:
    """The item's fields as this call would store its wait: the kind the call sets (or drops) over the stored one, the date wherever it stands (the gates run before the write moves it to its slot)."""
    m = dict(meta)
    if "wait_kind" in model_set:
        m["wait_kind"] = model_set["wait_kind"]
    elif "wait_kind" in model_drop:
        for k in _model.WAIT_GROUP:      # a clear of the wait drops the whole group (its date included) when the write stores it
            m.pop(k, None)
        if legacy_goes:
            for k in _uw.LEGACY_FIELDS:      # and the old working fields a stored until stood as, unless the call gives a wake or a hold
                m.pop(k, None)
    return m


def _parked_with_end(meta: dict[str, Any], model_set: dict[str, Any], model_drop: Any, legacy_goes: bool = False) -> bool:
    """Is the item, as this call would store it, parked with a wait that has an end (its date: wake, ask_by or the stored until)? Then the wait's end brings the new mover back, and a hand-off needs no
    date of its own. A bare date is no park (`_wait_is_bare`): it is the hand-off's backstop only when the call gives it."""
    m = _wait_as_stored(meta, model_set, model_drop, legacy_goes)
    return bool((_uw.date_of(m) or _wt.stored_until(m)) and not _wait_is_bare(m))


def _old_holder_goes(meta: dict[str, Any]) -> bool:
    """Is the stored mover the old holder a hand-off by needs replaces: a session that is not among the sessions `needs` names now (and not the owner)? The write drops it then."""
    h = _hooks()
    stored_mv = _model.norm_who(meta.get("mover"))
    named_now = _needs_sessions(meta)
    nm_mv = _anc.names()
    return bool(stored_mv and named_now and not _members.is_member(stored_mv) and not any(x == stored_mv or _anc.canonical(x, nm_mv) == _anc.canonical(stored_mv, nm_mv) or h.render_same_ref(x, stored_mv) for x in named_now))


def _wait_refs(meta: dict[str, Any], names: tuple[str, ...]) -> set[str]:
    """The store ids of the items a wait's free-text fields name as `board#N` (wait_anchor, wait_event)."""
    out: set[str] = set()
    for k in names:
        for r in _mg._BOARD_REF_RX.finditer(str(meta.get(k) or "")):
            try:
                out.add(_norm_id(f"board#{r.group(1)}"))
            except Exception:  # noqa: BLE001
                continue
    return out


def _list_end_words(waits: Any, wake: str, clear_wake: bool, meta: dict[str, Any]) -> str:
    """The words of the clock-renewal refusal for `waits=[]` beside a later `until` on a stored list ("" when the write is no such one). It only names the case and judges nothing: whether the write moves
    the day out and carries progress is gates.gate_clock_renewal's own test, which takes these words as its refusal in place of its general ones (a write with progress goes through, as it does on a list-free item)."""
    if not (_wlw.clearing(waits) and wake.strip() and not clear_wake and _wl.valid(meta)):
        return ""
    old_, new_ = _uw.date_of(meta), str(_wakes.parse_wake(wake))
    if not old_:
        return ""
    return (f"Refused: waits=[] ends the list, and until={new_} beside it would be a later day than the list's backstop day {old_}: moving a date out is not progress. Send waits=[] alone to end the wait "
            f"(or until={old_} or earlier to wait on that date alone)")


def _list_plan(waits: Any, wait_mode: str, *, gid: str, meta: dict[str, Any], proj_for: str, wake: str, clear_wake: bool, status: str, others: dict[str, Any]) -> "_gates.WaitsPlan | None":
    """The `waits` and `wait_mode` of an update (gates.gate_waits, with the gates of the single waits as its callbacks), judged on the item's metadata as the write works on it (the stored `until` stands as the wake). The backstop
    day is the one this call gives (`wake`, which `until` came in as), else the one the item holds. None when the call passes neither."""
    leaves_list = status != "completed" and not any(others.get(k) for k in ("wait_kind", "wait_anchor", "wait_event", "after", "clear_wait"))      # a write that keeps the stored list (a single wait, a clear or a close replaces it)
    if leaves_list and not _wlw.passed(waits) and wake.strip() and not clear_wake and _wl.valid(meta):      # a new backstop day alone (until=…) on a stored list: a time line later than it could never arrive, as when the list is sent again with it
        gate_dates = [(i, ln["until"]) for i, ln in enumerate(_wl.lines(meta), 1) if ln["kind"] == "time" and not _wl.arrived(ln)]
        _gates.gate_time_lines(gate_dates, str(_wakes.parse_wake(wake)))
    if waits is None and not str(wait_mode or "").strip():
        return None
    if _wlw.passed(waits) and not _wlw.clearing(waits):
        if status == "completed":
            raise ToolError("Refused: a completed item waits on nothing; waits goes with an open item")
        if clear_wake:
            raise ToolError("Refused: a list needs its backstop day, so until cannot be none beside waits: pass until=<date>, or clear_wait=true to end the wait")
    backstop = (str(_wakes.parse_wake(wake)) if wake.strip() else "") or _uw.date_of(meta)
    return _gates.gate_waits(waits, wait_mode, gid=gid, project=proj_for, creating=False, stored=meta, backstop=backstop, others=others,
                             anchor_gate=lambda tmp: _wait_gates._anchor_wait_gate({}, tmp, gid), event_gate=lambda tmp: _wait_gates._evwait_gate({}, tmp, creating=True, gid=gid))


def _list_note(plan: "_gates.WaitsPlan", meta: dict[str, Any], open_: bool) -> str:
    """The reply's line for a write of a list: what the item waits on now."""
    if not open_:
        return ""
    if plan.kind == "list":
        return "\n(wait list: " + _wl.summary({**meta, "until": _uw.date_of(meta)}, _gh.shown) + ")"
    if plan.kind == "one":
        return f"\n(the list is down to one wait, so it is stored as the single wait it is: {_wl.line_text(plan.lines[0], _gh.shown)})"
    day = _uw.date_of(meta)      # a clear beside a later `until` leaves the item waiting on that date, as a wait on a time
    return f"\n(the wait on a list is cleared: the item waits on the date {day} now)" if day else "\n(the wait on a list is cleared: the item waits on nothing now)"


def _stale_wait_notes(item_was: dict[str, Any], item: dict[str, Any], keeper: str = "") -> str:
    """The reply lines of a write that cleared a wait while the item's open next lines still defer on what it cleared: the items the wait named before (the after list, and the
    board#N its wait_anchor or wait_event named) and no longer names, then every open next line that defers on one of them in words (model_guards.deferral_refs, the matcher of the
    next_defers guard) → one `(note: next line N still waits on board#X, …)` line each, at most five and then a count; N is the line's position in the checklist (the one done= and reword= take).
    No refusal: the write has gone through, and the writer fixes the lines in the same turn. "" when nothing was cleared or no line is stale."""
    if not is_open(item):
        return ""
    old, new = meta_of(item_was), meta_of(item)
    ids = lambda m_: {str(x) for x in (m_.get("after") or []) if str(x).strip()}
    refs = lambda m_: _wait_refs(m_, ("wait_anchor", "wait_event"))
    gone = (ids(old) | refs(old)) - (ids(new) | refs(new))      # an item that moves from one store of the wait to the other is still waited on
    if not gone:
        return ""
    lines: list[str] = []
    cl = _steps.view(new, keeper=keeper)
    for i in _steps.open_order(cl):
        st = cl[i]
        hit: list[str] = []
        for _ln, refs in _mg.deferral_refs(st["text"]):
            for r in refs:
                try:
                    g = _norm_id(r)
                except Exception:  # noqa: BLE001
                    continue
                if g in gone and r not in hit:
                    hit.append(r)
        if hit:
            lines.append(f"(note: next line {i + 1} still waits on {', '.join(hit)}, whose wait was just cleared: reword it)")
    if len(lines) > _STALE_WAIT_NOTE_MAX:
        lines = lines[:_STALE_WAIT_NOTE_MAX] + [f"(note: {len(lines) - _STALE_WAIT_NOTE_MAX} more next lines still wait on an item whose wait was just cleared)"]
    return "".join("\n" + ln for ln in lines)


def _doing_wait_note(meta: dict[str, Any], next_: str = "", busy: str | None = None) -> str:
    """A valid reason to wait on an item does not warrant marking it as on agent and letting it sit there for hours: it should be marked waiting.
    A note on the reply (never a refusal) when the item ends the write in the stored state doing, not on hold, and a line of next this write set reads as a wait on a time or an event
    rather than work in hand (model_guards.reads_as_wait). Not when `busy` (the words for what of the holder's own runs on the item, asked by the update tool before the lock: gates.busy_note_answer, audit/busy_hold.py)
    is not empty: a running subagent of the holder, or a running release of a pull request tied to the item, is on the item, so the wait wording is about that run, which is work in hand, and the note's advice to park would be the hold the update refuses. None or
    "" (nothing running, or nothing could be told) leaves the note as it is."""
    if meta.get("state") != "doing" or meta.get("hold"):
        return ""
    found = _mg.reads_as_wait(next_) if next_ else ""
    if not found or busy:
        return ""
    return (f"\n(note: this item is doing, but its next reads as a wait ({found}), not work in hand; a doing item that waits shows as on an agent while nobody works it. "
            "Park it this turn with update(until=\"<the time it waits for>\", wait_kind=\"time\", wait_basis=\"<what it waits on, with its date YYYY-MM-DD>\"); a park of the wait cap's days or less needs his recorded words, so for a date within them set a bare until with wait_reason)")


def _wait_tells(sender: str, reasons: "list[str]", nexts: "list[str]", sets_wait: bool) -> str:
    """Two notes on the reply (never a refusal) of a write that sets a wait, both only for a back (background) or builder session: it waits on stackshot's own count, dry run or watch, which the writer can read or stage now
    (_wtell.own_read, read from the reason this write gives, its wait_basis, wait_event and wait reason, never its next or status line, and silent when the reason names an outside party or another blocker); or it waits on a front
    agent's answer, whose call is the writer's to decide or to put to the user (_wtell.front_named, read from the reason and the next: the front agent is the one waited on or asked, not one told something). Not judged: a write
    that sets no wait (a hand-off's backstop date is none), a front agent's own write, a writer no project page lists as back, an `after` on an item a front agent holds (a dependency on its work is a wait), and a wait on a front
    agent that nothing names (a `needs` naming one). The roles are read only when a text could be told at all. A failure of the check is a stderr line, never a failed write: the own-read note, which needs the roles only to
    leave out a writer that is no back session, then stands."""
    if not sets_wait or not sender.strip():
        return ""
    own = bool(_wtell.own_read(*reasons))
    front = _wtell.could_name_front([*reasons, *nexts])
    if not own and not front:
        return ""
    out = _wtell.OWN_READ_NOTE if own else ""
    try:
        roles = _anc.session_roles()
        me = roles.get(_role_name(roles, sender)) or {}
        if me.get("role") != "back":
            return ""
        fronts = [n for n, r in roles.items() if r.get("role") == "front" and not r.get("retired")]
        who = _wtell.front_named([*reasons, *nexts], fronts) if front else ""
        if who:
            out += _wtell.FRONT_ANSWER_NOTE.format(who=_session_label(who), him=_model.member_word())
    except Exception as e:  # noqa: BLE001  — the tell is an extra: a failure leaves the write as it was
        print(f"update: wait tells not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return out


def _fix_loose_reason(item: dict[str, Any], meta: dict[str, Any], next_after: Any, description: str, wake_in: str) -> "tuple[str, tuple[str, str, str]]":
    """The write's own fix of a hold that has a wake and no reason (server_fixes.WAIT_REASON): the item's own next, as this write leaves it, or its description says the work waits for the wake's own
    day ("collect the logs until 2099-03-02, then review"), so that line is the wait_basis (the reply and History say so) in place of the refusal the model guard would give for a time wait with no
    reason. Nothing for an item that waits on the owner or that he moves (the hold is refused as before), an item that already carries a basis for this wake, a wake the reader cannot parse, or a line the basis gate
    would not pass. → (the wait_basis, (the reply note, the wake, the History line)), ("", ("", "", "")) when there is none."""
    none = ("", ("", "", ""))
    try:
        if _waits_decision(meta) or _wt.basis_of(meta) or str(_wt.words_of(meta).get("quote") or "").strip() or not (wake_in or _wt.wake_value(meta)):
            return none
        mod = _item_read._model_of(item)
        if mod.state != _model.ALIVE or not mod.mover or _members.is_member(mod.mover):      # an item the owner moves (or in any owner state) is his: the hold stays refused as before
            return none
        wk = _wakes.parse_wake(wake_in) if wake_in else str(_wt.wake_value(meta) or "")
        where, line = "", ""
        for where_, text in (("next", next_after), ("description", description)):
            line = _mg.window_line(text, wk)
            if line:
                where = where_
                break
        if not line:
            return none
        day = _wakes.wake_at(wk).date().isoformat()
        words = " ".join(_steps.strip_opener(line).split())
        basis = f"{words[:240]} (wake {day})" if day not in words else words[:260]
        _gates.gate_wait_basis({**item, "metadata": {**meta, "wake": wk}}, basis, wk, held=True)
        note = (f"\n(fixed: this park had a wake and no wait reason, and your {where} says what it waits for (\"{_clip_line(words, 90)}\"), so that line is the wait_basis. "
                "Send wait_basis=\"<what it waits on, with its date YYYY-MM-DD>\" to use other words: the server then leaves the field alone)")
        return basis, (note, wk, f"wait reason: the park had a wake and no reason; the {where} line \"{_clip_line(words, 80)}\" is its wait_basis. A wait_basis sent in a later write replaces it")
    except Exception as e:  # noqa: BLE001  — the fix is an extra: a failure leaves the write as it was, with the refusal
        if not isinstance(e, ToolError):
            print(f"loose wait reason: not judged: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return none


def _reads_time_wait(item: dict[str, Any]) -> bool:
    """The model reads the open item as a wait on a time with no hold flag (the gate's `reads_time_wait`: one reading for the tool and the self-wait check)."""
    return _gates.reads_time_wait(item)


def _basis_frame(item: dict[str, Any], meta: dict[str, Any], status: str, wake: str, ask_by: str, wait_kind: str, hold: bool, state_st: str) -> tuple[dict[str, Any], str, bool]:
    """What a wait_basis is judged against, for the write that sends it → (the item with the status the write gives it, the wake it stands for, whether the item is a time wait held: a hold, a held or verifying
    item). Raises ToolError for a wake in no valid form. A relay or event wait keeps its end day, not a wake: its basis stands for that day."""
    basis_day = ""
    if not wake and not meta.get("wake") and (wait_kind.strip().lower() or _uw.kind_of(meta)) in ("relay", "event"):
        basis_day = _uw._dated(ask_by) or _uw._dated(meta.get("ask_by"))
    held = _gates.basis_held(item, hold=hold, verifying=state_st == "verifying")
    return {**item, "status": status or item.get("status")}, (_wakes.parse_wake(wake) if wake else str(meta.get("wake") or "") or basis_day), held


def _basis_end_day(text: str) -> str:
    """The day a park sent with a wait_basis and no date ends on: the first real date in the basis after today (the real-world date it names), "" when it names none (the basis
    gate refuses such a basis whatever the date, so no day is chosen for it and the call is judged as before). The basis is then judged against that day as against a date the call gave."""
    today = _pages.zone_now().date()
    for s in re.findall(r"(?<![\d-])\d{4}-\d{2}-\d{2}(?![\d-])", text):
        try:
            d = dt.date.fromisoformat(s)
        except ValueError:
            continue
        if d > today:
            return d.isoformat()
    return ""
