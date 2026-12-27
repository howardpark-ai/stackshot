"""parked.py: the board health check's third look, at a parked item with nothing behind its park. Pure: no clock, no file, no server import beyond the board's own readers.

  flagged(items, now, front, skip_test)   [(gid, why)]: a parked or waiting item that still has an open step of a session and whose wait has no basis left

The case. A session parks its own item until a day (a hand-off, a "check back Monday") with nothing behind it: no reason stored, no item it waits after, no anchor, no event. Its open step is
then ready work that sits until the day, and nobody is told. The check lists such an item with the reason in everyday words. It sends nothing and writes nothing to the item.

The wait is read as the item model reads it (`model.derive`: the kind and what it names) and as the server's watchers read an end (`watchers.due`), never a second time:

  time    a park on a date: its basis is the stored `wait_basis` of that date, the `wait_reason` its bare until was accepted with, or the owner's recorded words. None of the two: empty; an item its basis or `after` names answered or closed since the park began: met
  item    waits after other items: it names none: empty; every one of them has closed: met
  anchor  waits on an anchor event: it names no anchor: empty; a tied pull request merged since the park began: listed with that merge and a request to check, never as met (what the wait expects is free text)
  event   waits on a fleet event: it names none: empty; a `pr_merged` wait whose own pull request merged since the park began: met (an event nothing stores the arrival of is read as still ahead)
  relay   waits on news only the owner relays: it names no event or party: empty; an item its words name (an id such as g12 or <board>#12) answered or closed since the park began: met
  list    waits on a list: met when every line has arrived
  the day it comes back anyway (`watchers.due`: a backstop, a list's day) having passed is met, for every kind but time and relay (their own day is the scheduler's own turn, not a flag)

An item on the owner's move (a decision), a test item, a closed item and one whose open steps are all the owner's or a front agent's are left out."""
from __future__ import annotations

import re
from typing import Any, Callable

from stackshot.audit import audit_checks as _ac
from stackshot.core import config as _cfg
from stackshot.core import store as _store
from stackshot.github import ghsync as _gh
from stackshot.model import last_activity as _la
from stackshot.model import model as _model
from stackshot.model import steps as _steps
from stackshot.waits import event_waits as _ew
from stackshot.waits import handoff as _ho
from stackshot.waits import wait_end as _wend
from stackshot.waits import wait_list as _wl
from stackshot.waits import waiting as _wt
from stackshot.waits import watchers as _watch
from stackshot.core.nums import number_or_zero as _la_float
from stackshot.model.item import is_open, meta_of

_DATE_WORDS = {"backstop": "the day it was to come back anyway has passed", "item": "every item it waited for has closed", "time": "its day has come", "relay": "its day has come"}


def _since(item: dict[str, Any]) -> float:
    """When the park began: the time its hold or basis was recorded, else the item's last state change (the stale-waits check's reading, audit/stale_waits.py `wait_since`)."""
    from stackshot.audit import stale_waits as _sw  # noqa: PLC0415
    return _sw.wait_since(item)


_TOKEN = _gh.NamedRx(r"(?:<B>|board-tmp-[a-z0-9-]+)#\d+|\b[a-z]\d+\b", re.I)    # an id as shown (this board's words, a temporary item) or the bare letter form


def _names(items: dict[str, dict[str, Any]]) -> dict[str, str]:
    """Every way an item id is written (the id, the board's shown form), lower case, to the id. The board's name is read once here: reading it per id reads the front door's config per id."""
    prefix = _gh.id_prefix()
    return {k.lower(): g for g in items for k in (g, _gh.shown(g, prefix))}


def _answered_at(it: dict[str, Any]) -> float:
    """When the item was last answered (the newest decision record of `metadata.answers`), 0 for never."""
    rows = meta_of(it).get("answers")
    return max([float(r["ts"]) for r in rows if isinstance(r, dict) and isinstance(r.get("ts"), (int, float)) and not isinstance(r.get("ts"), bool)] + [0.0]) if isinstance(rows, list) else 0.0


def met_item(item: dict[str, Any], gid: str, text: str, items: dict[str, dict[str, Any]], names: dict[str, str], since: float) -> str:
    """"" or why an item the wait names (an id in `text`, or an item it waits after) has been answered, or has closed, since the park began (`since`)."""
    named = [g for g in _wt.after_of(meta_of(item))] + [names[t.lower()] for t in _TOKEN.findall(text) if t.lower() in names]
    for g in dict.fromkeys(named):
        other = items.get(g)
        if g == gid or not isinstance(other, dict):
            continue
        if not is_open(other):
            if _la_float(other.get("state_updated") or other.get("updated")) > since:
                return f"it is parked, but {_gh.shown(g)}, which it waits for, has closed since"
        elif _answered_at(other) > since:
            return f"it is parked, but {_gh.shown(g)}, which it waits for, has been answered since"
    return ""


def session_steps(item: dict[str, Any], meta: dict[str, Any], project: str = "", front: Callable[[str, str], bool] | None = None) -> list[str]:
    """The open steps of the item that a session is to do (the name before the colon is a session, not the owner and not a front agent), as their first lines."""
    out: list[str] = []
    for s in _steps.open_in_line_order(_steps.view(meta)):
        name = _steps.opener(s.get("text"))
        if not name or _steps.is_his(s.get("text")) or not _ho.is_session_name(name) or name.lower() in _steps.KINDS:
            continue
        if front is not None and front(name, project):
            continue
        out.append(_steps.first_line(s.get("text")))
    return out


def merge_says(item: dict[str, Any], kind: str, event: str, since: float, now: float) -> str:
    """"" or what a merge since the park began says of an anchor or event wait. The wait is called met only when `wait_end.merge_awaited` names that very pull request; a wait that cannot be told apart is listed
    with the newest merge as a fact to check. An event wait for anything but a merge says exactly what it waits for, and no merge is that."""
    from stackshot.service import released_live as _rlive  # noqa: PLC0415
    at: dict[str, float] = {}
    for k, v in (meta_of(item).get("merged_at") or {}).items():
        repo, _, n = str(k).rpartition("#")
        at[f"{_cfg.canon_repo(repo)}#{n}"] = _la_float(v)      # a merge kept under a repository's old name is the same merge
    awaited = _wend.merge_awaited(meta_of(item), _rlive.own_repo())
    if awaited and at:
        return "it is parked on an event that has already happened" if at.get(awaited, 0.0) > since else ""
    if kind == "event" and not event.lower().startswith(_ew.PR_MERGED):
        return ""
    last = max(at, key=lambda k: at[k], default="")
    if last and at[last] > since:
        merged = f"{_rlive.pr_shown(last)} merged"
    else:
        rec = _la.pr_event(item, now)      # a merge from before `merged_at` was kept
        merged = rec["what"] if rec and rec["kind"] == _la.PR_MERGED and rec["at"] > since else ""
    return f"it is parked, and {merged} since (check whether that ends its wait)" if merged else ""


def basis_problem(item: dict[str, Any], after_open: Callable[[dict[str, Any]], Any], now: float, items: dict[str, dict[str, Any]] | None = None, gid: str = "",
                  names: dict[str, str] | None = None) -> str:
    """"" when the item's wait has a live basis (or the item waits on nothing this reads), else why it has none, in everyday words. `items` (with the item's own `gid`) lets a time or relay wait be read against the items it names; `names` is `_names(items)` already built, for a caller that reads many items."""
    meta = meta_of(item)
    mod = _model.derive(item, now, after_open)
    w = mod.wait
    if mod.state != _model.WAITING or w is None:
        return ""
    day = f" until {w.until}" if w.until else ""
    nothing = f"it is parked{day} and nothing on it says what it waits for"
    met = ""
    if items is not None and w.kind in ("time", "relay"):
        met = met_item(item, gid, f"{w.event} {w.basis}", items, _names(items) if names is None else names, _since(item))
    if w.kind == "time":
        return met or ("" if (w.basis or w.reason or w.owner_words) else nothing)
    if w.kind == "item":
        if not w.after:
            return "it is parked behind other items but names none"
        return "it is parked behind other items, and every one of them has closed" if not after_open(item) else ""
    if w.kind == "anchor":
        if not w.anchor:
            return "it is parked on an event but names no anchor"
    elif w.kind == "event":
        if not w.event:
            return "it is parked on an event but names none"
    elif w.kind == "relay":
        return met or ("" if (w.event or w.until) else "it is parked on news only the owner relays but names none")
    elif w.kind == _wl.LIST:
        return "it is parked on a list and everything on it has arrived" if _wl.done(meta) else ""
    cause = _watch.due(item, now, list(after_open(item) or []))
    return f"it is parked, but {_DATE_WORDS.get(cause, 'its wait is over')}" if cause else merge_says(item, w.kind, w.event, _since(item), now)


def flagged(items: dict[str, dict[str, Any]], now: float, front: Callable[[str, str], bool] | None = None, skip_test: bool = True) -> list[tuple[str, str]]:
    """[(gid, why)] in id order of the open parked or waiting items with an open step of a session whose wait has no basis left (see the module text)."""
    out: list[tuple[str, str]] = []
    try:
        order = sorted(items, key=_ac._num)
    except Exception:  # noqa: BLE001  — an id that has no number never stops the check
        order = sorted(items)
    names = _names(items)
    for gid in order:
        try:
            if not is_open(items[gid]):
                continue
            it, meta, after_open, _mover = _ac._item_view(items, gid)
            if skip_test and _store.is_test(it):
                continue
            if any(x.lower() == "decision" for x in _wt.needs_of(meta)):
                continue
            if not (_wt.is_parked(it) or _model.derive(it, now, after_open).state == _model.WAITING):
                continue
            steps = session_steps(it, meta, str(meta.get("project") or ""), front)
            if not steps:
                continue
            why = basis_problem(it, after_open, now, items, gid, names)
            if why:
                out.append((gid, f"{why}, and its step is still open: {steps[0][:100]}"))
        except Exception:  # noqa: BLE001  — one item that cannot be read never stops the others
            continue
    return out
