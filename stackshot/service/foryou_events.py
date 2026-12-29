"""foryou_events.py: the rows the For you list makes, the part that reads and writes: the row a save makes (`_foryou_on_save`,
`_foryou_make`), the Landed list's record beside it (`_landed_on_save`) and the due-date pass (`_foryou_tick`).

The rules (which events make a row, what the line says, the key of an event, the due-date window) are notify/foryou_rows.py's, on the item as the file held it and as it is now; the list's file is service/foryou.py's,
the Landed list's service/landed.py's and the Slack hook service/foryou_slack.py's. What this module reads is the session's name, the item's page, the open items and the clock, and what it reaches in web/ (the
debounced publish, the page's parser of an ask line and the words for a date) is in service/foryou_hooks.py. `writes.save` calls `_foryou_on_save` and `_landed_on_save` on this module, the close fallback in
service/telling.py reads `_FORYOU_FAILED` and `_foryou_key` here, and the dates pass calls `_foryou_tick`; `_FORYOU_LAST` and `_FORYOU_FAILED` are mutated in place, never rebound. A suite that stubs a name sets it on this module."""
from __future__ import annotations

import sys
import time
from typing import Any

from stackshot.service import owner_ok as _owner_ok
from stackshot.core import members as _members
from stackshot.anchors import anchors as _anc
from stackshot.core import store as _cstore
from stackshot.fleet.sessions_registry import _session_label
from stackshot.github import ghsync as _gh
from stackshot.model import member_gates as _mgates
from stackshot.model import model as _model
from stackshot.model.ids import _item_url
from stackshot.notify import foryou_rows as _rows
from stackshot.service import foryou as _fy
from stackshot.service import foryou_slack as _fyslack
from stackshot.service import item_read as _item_read
from stackshot.service import items as _items
from stackshot.service import landed as _ld
from stackshot.service.foryou_hooks import hooks as _hooks
from stackshot.service.foryou_slack import _foryou_slack
from stackshot.service.store import _load
from stackshot.model.item import meta_of

_FORYOU_LAST = [0.0]


def _foryou_key(gid: str, kind: str, item: dict[str, Any]) -> str:
    """The key of one event on an item: the same event never makes two rows (foryou.add). The state clock tells one close from the next."""
    return _rows.key(gid, kind, item)


_FORYOU_FAILED: set[str] = set()         # keys of closes whose row could not be written (the fallback in tell_close_owner reads it)


def item_member(item: dict[str, Any], kind: str = "") -> _members.Person:
    """The member a notice about an item is for: the member a decision asks (`member_gates.asked_member`, for `kind` "decision"), else the member the item's mover names, else the member a session
    that moves it acts as (`[[members]] agents`), else the item's member (`model.item_person`: a line of next, else the first member). The first member on a board of one."""
    meta = meta_of(item)
    if kind == "decision":
        return _members.person_of(_mgates.asked_member(meta)) or _members.first()
    return _members.person_of(_model.clean(meta.get("mover"))) or _members.agent_member(_model.clean(meta.get("mover"))) or _model.item_person(meta)


def _row_member(item: dict[str, Any], kind: str) -> str:
    """The member a row is for, as the row stores it: `item_member`; "" for the first member, whose rows carry no name (a board of one member writes the rows it always wrote)."""
    name = item_member(item, kind).name
    return "" if name == _members.first().name else name


def _foryou_make(gid: str, item: dict[str, Any], kind: str, what: str, disc: Any, urgent: bool = False) -> dict[str, Any] | None:
    """One row for a watched item's event (None when the item is not watched or the event already has its row). A write that fails is
    raised after a close's key is noted in _FORYOU_FAILED, so the close can still reach someone (tell_close_owner)."""
    watched, _why = _rows.watched(item)
    if not watched:
        return None
    try:
        row = _fy.add(**_rows.row_fields(gid, item, kind, what, disc, _gh.shown(gid), _item_url(gid), urgent, _row_member(item, kind)))
    except Exception:
        if kind == "closed":
            if len(_FORYOU_FAILED) > 500:
                _FORYOU_FAILED.clear()
            _FORYOU_FAILED.add(f"{gid}:{kind}:{disc}")
        raise
    if row and urgent:
        _foryou_slack(row)
    return row


def _owner_moves(gid: str, item: dict[str, Any], unread: bool = False) -> bool:
    """Is the item the owner's move now? The board's own reading: the model's view of the item (the one that sorts it into the Your move list), alive with the owner as the mover. An item that waits (an until, an
    item, an anchor event or the owner's relay, a hold, needs=external) is no one's move yet, even where the owner is named as who picks it up; an item an agent moves is an agent's. A read that fails counts as not his: the row is
    made without the post, and the next pass raises it when the item reads. `unread`: what a failed read answers instead (a caller that must not take an item for free of him when it cannot be read)."""
    try:
        it = dict(item, gid=gid)
        return _model.view(it, _item_read._model_of(it), after_open=lambda i_: _item_read._after_open(meta_of(i_))).owner_moves
    except Exception:  # noqa: BLE001
        return unread


def _foryou_raise(gid: str, item: dict[str, Any], kind: str, disc: Any) -> dict[str, Any] | None:
    """The row of an event that is on the list without the post becomes urgent and is posted, for a watched item (the row `_foryou_make` made, or one that stays on the list for the owner to see). None when
    there is no such row (never made, marked seen: it stays seen) or it is urgent already (posted once or on its retries: never twice)."""
    watched, _why = _rows.watched(item)
    if not watched:
        return None
    row = _fy.raise_urgent(_rows.key_of(gid, kind, disc))
    if row:
        _foryou_slack(row)
    return row


def _foryou_on_save(gid: str, before: dict[str, Any] | None, item: dict[str, Any], writer: str = "", own: bool = False) -> None:
    """Called by writes.save with the item as the file held it (`before`, None for a create) and as it is now: the rows for what changed.
    `own` = his own answer from the board, which makes no row (he did it) but still takes a decision row off the list."""
    if _cstore.is_test(item):
        return      # a test item makes no row (`_rows.watched` also refuses it, for the passes that make a row by another way)
    if _rows.decision_left(before, item):
        try:
            _fy.resolve(gid, "decision")
        except Exception as e:  # noqa: BLE001  — the close below must still be tried
            print(f"for-you: {gid} decision row not taken off: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    if own or _owner_ok.record(item) is not None:      # a change that waits for the owner's OK is a card in Your move and nothing more: no row, no post
        return
    who = (_session_label(writer) if writer else "") or "the server"
    sc: list[Any] = []                      # scope_ctx() built at most once, and only if rows.changes finds a change that actually makes a row
    def _sc() -> Any:
        if not sc:
            sc.append(_anc.scope_ctx())
        return sc[0]
    grp = lambda it_: _anc.group_title(it_, _sc())
    grp_prefix = lambda it_: (lambda g: f"{g} · " if g else "")(_anc.item_group(it_, _sc()))
    for kind, what, disc in _rows.changes(before, item, who, _gh.shown, _hooks().parse_ask, grp=grp, grp_prefix=grp_prefix):
        _foryou_make(gid, item, kind, what, disc)


def _landed_on_save(gid: str, before: dict[str, Any] | None, item: dict[str, Any], writer: str = "", own: bool = False) -> None:
    """The Landed list (every close is a count to a page), called by writes.save beside _foryou_on_save. A close of an open item to outcome done
    or dropped that the owner did not make is a record, unseen: whoever the writer is (a session, or no one for the server's own done check). The owner's own close is
    `own` (his answer on the board, e.g. "drop it" on a watcher's ask) or a write whose sender is he (the tools refuse that sender, _sender_not_owner, but a server path may
    write as him); it lands nothing and takes any record of the item off. A reopen takes the record off too: the item has not landed any more, and its next close is a new record."""
    if _cstore.is_test(item):
        return      # a proof's or a live check's item lands nothing, and has no record to take off
    what = _rows.landing(before, item)
    if what == "close":
        if own or (writer and (_members.is_member(writer) or _members.is_member(_session_label(writer)))):
            _ld.forget(gid)
        else:
            ts, outcome, project = _rows.close_record(item, time.time())
            _ld.record(gid, ts, outcome, by=writer, project=project)
    elif what == "reopen":
        _ld.forget(gid)


def _foryou_tick(now: float | None = None) -> list[str]:
    """The due-date look (every ten minutes, the dates pass opening the gate): an open watched item whose due date ends
    within 24 h, or ended less than 24 h ago, gets one due row per due date. The row is URGENT, and posted to Slack once, only while the
    item is the owner's move (`_owner_moves`, the board's Your move list: a decision or a step of his); any other item (an agent moves it, or it waits on a date, another
    item, an outside party or a hold) has its row on the list without the post. The cases:
      the owner's move at the first pass          → an urgent row, one post;
      an agent's move or a wait at the first pass → a row, no post; the key (one per item and due date) is made, so the row is not made twice;
      the item turns to the owner's move later    → the next pass raises that row to urgent and posts it, once (`_foryou_raise`): the row of a due date that is
                                                    urgent already is never raised or posted again, whoever moves the item after, and a row he marked seen stays seen;
      the item leaves his move after the post     → the row stays as it is, urgent and posted.
    A due date longer past is not looked at: the first pass after a deploy must not raise every old overdue item. The same pass hands an urgent row whose Slack post
    failed (or never went, a command named later) to the worker again: under 24 h old, at most SLACK_TRIES tries in all. The board is
    republished (debounced) when a row was made or raised. → the gids that got a row."""
    now = time.time() if now is None else now
    if now - _FORYOU_LAST[0] < _rows.EVERY:
        return []
    _FORYOU_LAST[0] = now
    made: list[str] = []
    sc = _anc.scope_ctx()
    for gid, _p, kept in _items.open_items():
        try:
            if _rows.due_state(kept, now) is None:
                continue
            it = _load(gid)                     # a row and a post follow: from the file as it is now, not from the kept copy
            due = _rows.due_state(it, now)
            if due is None or _owner_ok.record(it) is not None:
                continue
            when, stored = due
            his = _owner_moves(gid, it)
            if _foryou_make(gid, it, "due", _rows.due_what(when, _hooks().when_words(_rows.due_day(stored)), _anc.group_title(it, sc)), stored, urgent=his) \
                    or (his and _foryou_raise(gid, it, "due", stored)):
                made.append(gid)
        except Exception as e:  # noqa: BLE001  — one item never stops the pass
            print(f"for-you: {gid} due-date look failed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    try:
        if _fyslack._for_you_slack_on():
            for r in _fy.slack_pending(now):
                _foryou_slack(r)
    except Exception as e:  # noqa: BLE001
        print(f"for-you: Slack retry pass failed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    if made:
        _hooks().publish()
    return made
