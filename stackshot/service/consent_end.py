"""consent_end.py: the end of a personal-source consent (model/consent.py): the member stops it, or the shared item closes, and the twin on the personal board goes with it.

Two calls, one on each board:

`POST /client/consent-stop` (on the SHARED board; `client.py post consent-stop`): the member, or a session in their agents on the machine the token stands for, stops a consent that is given (state A or B). The record
goes to state stopped with nothing that may cross, one line says so on the item's timeline, and the item goes on (it is not returned to a colleague). Body, a closed set: item, consent (the item id the record names),
sender. Refused with nothing written: a field outside the three, a consent that is not on that item, one that is not given (none, asked, declined, stopped), a sender who is not the member or one of their
agents, a sender that is no session of the calling machine, and a board whose `[consent] enforce_from` is unset. Once stopped, a verdict is refused and `get consents` no longer lists the row.

`POST /client/consent-twin-end` (on the PERSONAL board; `client.py post consent-twin-end`): the member's personal board drops the twins whose shared item no longer holds a given consent for it. Body: board (the
shared board's name), active (the item ids `get consents` on that shared board lists now, [] for none), sender. A shared item that closed, was stopped, was told its verdict, or whose consent was never A is
absent from that list, so every open twin of that board whose item is absent is ended: the twin is completed (nothing waits on the source any more) and, when the twin itself put the anchor on the project (the
twin's `consent_twin_anchor` mark says "added") and no other open item waits on it, that anchor is taken off again. An anchor the member had before is never touched.

It acts on its own, so it is log-only until `[consent] end_twins_from = "YYYY-MM-DD"` (the board's zone) is reached: before that day, or with the key unset, the call lists what it would end (`would_end`) and writes
one stderr line for each, and changes nothing. Refused with nothing written: a field outside the three, a board that is not personal, `[consent] enforce_from` unset, a sender who is not this board's member or one
of their agents, or no session of the calling machine.

A service module: the anchor removal (the web layer's tool) and the words come in as callables from the route; imports point down only."""
from __future__ import annotations

import copy
import datetime as dt
import sys
import time
from typing import Any, Callable

from fastmcp.exceptions import ToolError

from stackshot.anchors import anchors as _anc
from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.core.store import _item_files
from stackshot.github import ghsync as _gh
from stackshot.model import consent as _consent
from stackshot.model import consent_step as _step
from stackshot.model import steps as _steps
from stackshot.model import timeline as _timeline
from stackshot.model.field_gates import _close_reason_max, _fit
from stackshot.service import consent_ask as _ask
from stackshot.service import consent_cross as _cross
from stackshot.service import consent_twin as _twin
from stackshot.service import recycle as _recycle
from stackshot.service import store as _svcstore
from stackshot.service import terminal_prompt as _terminal
from stackshot.service import update as _update_svc
from stackshot.service import watching as _watching
from stackshot.service import writes as _writes

STOP_FIELDS = ("item", "consent", "sender")
END_FIELDS = ("board", "active", "sender")
ACTIVE_MAX = 500
STOP_SHAPE = "body = {item, consent (the item id the consent names), sender (the member, or a session in the member's agents)}, and no other field"
END_SHAPE = ("body = {board (the shared board's name), active (the item ids `get consents` lists now, [] for none, at most " f"{ACTIVE_MAX}" "), sender (the member, or a session in the member's agents)}, and no other field")

RemoveAnchor = Callable[[str, str, str], Any]      # (project page key, anchor, who) -> the anchors tool's remove; raises ToolError
Words = Callable[..., str]


def end_twins_from(cfg: dict[str, Any] | None = None) -> dt.date | None:
    """The day `[consent] end_twins_from` names, None when it is unset or not YYYY-MM-DD."""
    raw = _cfg.get("consent", "end_twins_from", default=None, cfg=cfg)
    if not isinstance(raw, str) or len(raw.strip()) != 10:
        return None
    try:
        return dt.date.fromisoformat(raw.strip())
    except ValueError:
        return None


def _live() -> bool:
    day = end_twins_from()
    return day is not None and dt.datetime.now(_cfg.tz()).date() >= day


def stop(machine: str, body: dict[str, Any], words: Words) -> tuple[int, dict[str, Any]]:
    """The member stops a given consent on the shared board → (status, {item, state, result}): 200 stopped, 400 a refusal, 404 not an open item."""
    if not isinstance(body, dict):
        return _cross._refused("the body is an object. " + STOP_SHAPE)
    extra = sorted(str(k) for k in body if k not in STOP_FIELDS)
    if extra:
        return _cross._refused(f"{', '.join(extra)} is not a field this call takes. {STOP_SHAPE}")
    gid_raw, why = _cross._text(body.get("item"), "item", 80)
    if why:
        return _cross._refused(why)
    cid, why = _cross._text(body.get("consent"), "consent", _consent.FIELD_MAX)
    if why:
        return _cross._refused(why)
    sender, why = _cross._text(body.get("sender"), "sender", _cross.SENDER_MAX)
    if why:
        return _cross._refused(why)
    if _ask.enforce_from() is None:
        return _cross._refused("[consent] enforce_from is not set on this board, so no consent is asked yet and there is none to stop")
    gid = _cross._id(gid_raw)
    if not gid:
        return _cross._refused(f"{gid_raw} is not an item id", 404)
    with _writes.ITEM_LOCK:
        try:
            it = _cross._load_open(gid)
        except ToolError:
            it = None
        if it is None:
            return _cross._refused(f"{gid_raw} is not an open item", 404)
        meta = it.get("metadata") or {}
        c = _consent.of(meta)
        if c is None or _cross._id(c["item"]) != gid or _cross._id(cid) != gid:
            return _cross._refused("no such consent on this item: the id must be the one the item's own consent record names")
        if c["state"] not in _cross.ACTIVE:
            return _cross._refused(f"the consent is {c['state']}, not given: only a given consent (state A or B) is stopped")
        if not _cross._is_member(sender, c["member"]):
            print(f"consent: {gid}: {sender!r} is not {c['member']} or one of their agents: stop refused", file=sys.stderr, flush=True)
            return _cross._refused(f"only {c['member']} or a session in their agents stops their consent")
        if not _recycle.registered_on(sender, machine):
            print(f"consent: {gid}: {sender!r} is not a session registered on the calling machine: stop refused", file=sys.stderr, flush=True)
            return _cross._refused(words("consent.cross.sender_machine", sender=sender))
        m2 = copy.deepcopy(meta)
        was = _step.close(m2, sender, time.time())
        line = f"{c['member']} stopped the consent for {c['source']}"
        _timeline.add(m2, line if len(line) <= _timeline.MAX else line[:_timeline.MAX - 1].rstrip() + "…", sender, time.time())
        it["metadata"] = m2
        _writes.save(gid, it, note=f"consent: {line}")
        print(f"consent: {gid}: stopped by {c['member']} (it was {was})", file=sys.stderr, flush=True)
    return 200, {"item": _gh.shown(gid), "state": "stopped", "result": f"stopped: {line}"}


def _waits_on(anchor: str, besides: str) -> bool:
    """Does an open item other than `besides` wait on `anchor` (compared by the anchor's key)?"""
    want = _watching.anchor_key(anchor)
    for gid, _p in _item_files():
        if gid == besides:
            continue
        try:
            it = _svcstore._load(gid)
        except ToolError:
            continue
        if it.get("status") != "open":
            continue
        try:
            keys = {_watching.anchor_key(a) for a in _watching.watched_anchors(dict(it, gid=gid))}
        except Exception:  # noqa: BLE001
            keys = set()
        if want in keys:
            return True
    return False


def _end_one(gid: str, meta: dict[str, Any], sender: str, remove_anchor: RemoveAnchor, words: Words, who: str) -> tuple[str, bool]:
    """End one twin: complete it, then take its anchor off when the twin put it there and nothing else waits on it. → (how it ended, whether the anchor was dropped); raises ToolError when the item gates refuse."""
    pointer = str(meta.get(_twin.MARK) or "")
    outcome = _terminal._terminal_bullets(words("consent.twin.end.what", pointer=pointer), words("consent.twin.end.why"))
    reason = _fit(words("consent.twin.end.why"), _close_reason_max())
    steps = _steps.view(_svcstore._load(gid).get("metadata") or {}, keeper=str(meta.get("owner") or ""))
    drop = list(range(1, len(_steps.open_order(steps)) + 1))      # the twin's own open lines (its wait) go with it: nothing of anyone else's is on a twin
    with _writes.close_write():
        _update_svc._update(gid, outcome_text=outcome, status="completed", outcome="done", reason=reason, dropped=drop or None, sender=f"{sender} (a script on a client machine)")
    anchor, project = str(meta.get("wait_anchor") or ""), str(meta.get("project") or "")
    dropped = False
    if anchor and project and meta.get(_twin.ANCHOR_MARK) == "added" and not _waits_on(anchor, gid):
        remove_anchor(project, anchor, who)
        dropped = True
    return "ended", dropped


def end_twins(machine: str, body: dict[str, Any], remove_anchor: RemoveAnchor, words: Words) -> tuple[int, dict[str, Any]]:
    """The twins of a shared board whose consent is no longer given → (status, {live, would_end, ended, anchors_dropped, failed}); log-only (`live` false, nothing changed) before `[consent] end_twins_from`."""
    if not isinstance(body, dict):
        return _cross._refused("the body is an object. " + END_SHAPE)
    extra = sorted(str(k) for k in body if k not in END_FIELDS)
    if extra:
        return _cross._refused(f"{', '.join(extra)} is not a field this call takes. {END_SHAPE}")
    board, why = _cross._text(body.get("board"), "board", 40)
    if why:
        return _cross._refused(why)
    sender, why = _cross._text(body.get("sender"), "sender", _cross.SENDER_MAX)
    if why:
        return _cross._refused(why)
    act = body.get("active")
    if not isinstance(act, list) or len(act) > ACTIVE_MAX or not all(isinstance(x, str) and _twin._ITEM.fullmatch(x.strip()) for x in act):
        return _cross._refused(f"active is a list of item ids as `get consents` showed them. {END_SHAPE}")
    if not _twin._BOARD.fullmatch(board):
        return _cross._refused(f"board is a word. {END_SHAPE}")
    if _ask.enforce_from() is None:
        return _cross._refused("[consent] enforce_from is not set on this board, so no consent is asked yet and there is no twin to end")
    if _cfg.board_kind() != "personal":
        return _cross._refused("this is not a personal board: twins live on the member's own board")
    me = _members.first()
    if not _cross._is_member(sender, me.name):
        return _cross._refused("sender is the member, or a session in the member's agents")
    if not _recycle.registered_on(sender, machine):
        return _cross._refused(words("consent.cross.sender_machine", sender=sender))
    keep = {_cross._id(x) for x in act}
    live = _live()
    cand: list[tuple[str, dict[str, Any]]] = []
    with _twin._LOCK:
        for gid, p in _item_files():
            try:
                text = p.read_text(encoding="utf-8")
                if _twin.MARK not in text:
                    continue
                it = _svcstore._load(gid)
            except Exception:  # noqa: BLE001
                continue
            meta = it.get("metadata") or {}
            pointer = str(meta.get(_twin.MARK) or "")
            head, _, tail = pointer.partition("#")
            if it.get("status") != "open" or head != board or not tail or _cross._id(tail) in keep:
                continue
            cand.append((gid, meta))
        out: dict[str, Any] = {"live": live, "would_end": [_gh.shown(g) for g, _m in cand], "ended": [], "anchors_dropped": 0, "failed": []}
        for gid, meta in cand:
            if not live:
                print(f"consent: twin {gid} ({meta.get(_twin.MARK)}): would end, its shared consent is no longer given (log-only until [consent] end_twins_from)", file=sys.stderr, flush=True)
                continue
            try:
                _how, dropped = _end_one(gid, meta, sender, remove_anchor, words, me.name)
            except ToolError as e:
                out["failed"].append({"twin": _gh.shown(gid), "why": str(e)[:300]})
                print(f"consent: twin {gid}: not ended: {str(e)[:200]}", file=sys.stderr, flush=True)
                continue
            out["ended"].append(_gh.shown(gid)); out["anchors_dropped"] += int(dropped)
            print(f"consent: twin {gid} ({meta.get(_twin.MARK)}): ended" + (", its anchor dropped" if dropped else ""), file=sys.stderr, flush=True)
    return 200, out
