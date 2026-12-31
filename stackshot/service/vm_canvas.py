"""vm_canvas.py: a canvas write by a VM-held key (docs/canvas.md, *A page a VM-held key wrote*; service/vm_held.py `limit` lets `add` and `update` through to here, and nothing else that writes).

What holds, each refusal one access-log line like every other of such a key:
  * who it is comes from the key store (`_identity`: the VM, the board, the agent), never from the call; a key whose record names no VM writes no canvas;
  * `add` keeps that on the canvas (`creator`), and `update` takes only a canvas whose creator is the same;
  * the page runs no script and loads nothing from outside (service/canvas_static.py), which is checked first: that scan reads any page in one pass, and the parsers after it see a page of the strict form;
  * every item the page names (links and marks), and every one the page before it named, is one this agent moves or raised the open question on; and no open item shows the canvas beside a question that is
    not this agent's, wherever in the item the address stands;
  * a write that changes the page or its title marks every open item that shows it (`metadata.canvas_rev`, part of the reference of its question, kept whatever is later written to the ask), so an answer to
    what was shown before is not taken; a question of this agent's own that stands open there is asked again.

All of it under the item lock, so no answer and no change of who moves an item comes between the check and the write. A service module."""
from __future__ import annotations

import hashlib
import time
from typing import Any, Iterator

from fastmcp.exceptions import ToolError

from stackshot.github import ghsync as _gh
from stackshot.model import canvas_field as _cfield
from stackshot.model import timeline as _timeline
from stackshot.model.ids import _norm_id, link_gid
from stackshot.model.item import meta_of
from stackshot.service import agent_keys as _keys
from stackshot.service import canvas as _c
from stackshot.service import canvas_static as _static
from stackshot.service import canvas_write as _w
from stackshot.service import decision_block as _decision
from stackshot.service import item_read as _item_read
from stackshot.service import measure_stamps as _measures
from stackshot.service import store as _store
from stackshot.service import vm_held as _vm
from stackshot.service import writes as _writes
from stackshot.service.save_hooks import hooks as _hooks
from stackshot.waits import stall as _stall

_NO_PICK = "this page runs no script, so its option blocks cannot be picked on it: the item's own answer form takes the pick"
REV = "canvas_rev"      # metadata: the last change such a key made to a page the item shows (model/ask_ref.py hashes it)


def _identity(agent: str) -> "dict[str, str] | None":
    """`vm_held.identity`, or else the VM `agent_keys.py tie` recorded on the agent's working key (`agent_keys.tied_vm`). That record counts for canvas writes alone."""
    if who := _vm.identity(agent):
        return who
    try:
        entry = _keys.live_entry(agent)
    except _keys.StoreError:
        return None
    if not entry or not (vm := _keys.tied_vm(entry)):
        return None
    return {"vm": vm, "board": str(entry["board"]).casefold(), "agent": str(entry["agent"]).casefold()}


def _who() -> "tuple[_vm.Call, dict[str, str]]":
    call = _vm.HELD.get()
    if call is None:      # not a call of such a key: nothing here is its way in
        raise ToolError("Refused: this write is a VM-held key's alone")
    who = _identity(call.agent)
    if who is None:
        _vm.refuse(call, "no-vm", "and its record names no VM, so it writes no canvas (a key issued for a VM does, or one `agent_keys.py tie` recorded one on). Ask a session outside the VM to write the page.")
    return call, who


def _gids(call: "_vm.Call", keys: "list[int | str]") -> set[str]:
    """The store ids of the item keys a page links or marks."""
    out = set()
    for key in keys:
        try:
            out.add(link_gid(key))
        except ToolError:
            _vm.refuse(call, "page-item", "and the page marks something that is no item of this board.")
    return out


def _page_of(call: "_vm.Call", text: Any, title: Any, was: str = "") -> tuple[bytes, str, set[str]]:
    """The page's bytes, its title and every item it names, after the checks every canvas has and the ones of a page that runs nothing."""
    keys: list[int | str] = []
    if isinstance(text, str) and len(text) <= _c.MAX_BYTES:      # anything else `_checked` refuses, unread
        fault, keys = _static.scan(text, _w.board())      # before any other reading of the page: one pass whatever it holds
        if fault:
            _vm.refuse(call, "page", f"and a page it writes runs no script and loads nothing from outside: {fault}. Use <details>/<summary> for a fold-out.")
    data, name, item = _w._checked(text, title)
    _w._old_form(text, item or "", was)
    return data, name, {x for x in (item, *_w._also_of(text, item)) if x} | _gids(call, keys)


def _named_before(call: "_vm.Call", number: int, rec: dict[str, Any]) -> set[str]:
    """Every item the current page of the canvas names, its links and marks and not the record's alone: the write changes what each of them shows. Refused when that cannot be read, as after another writer put
    a page there that such a key could not have written."""
    try:
        data = _c.page(number, rec["current"])
    except (_c.Unreadable, OSError):
        data = None
    fault, keys = ("it cannot be read", []) if data is None else _static.scan(data.decode("utf-8", "replace"), _w.board())
    if fault:
        _vm.refuse(call, "page-item", f"and what the current page of canvas {number} names cannot be checked: {fault}. Add a canvas of your own, or ask a session outside the VM.")
    return _gids(call, keys) | {_norm_id(x) for x in (rec["item"], *(rec.get("also") or [])) if x}


def _may_name(call: "_vm.Call", gid: str) -> None:
    try:
        item = _store._load(gid)
        why = _vm.naming_fault(call.agent, item, _item_read._model_of({**item, "gid": gid}))
    except (ToolError, OSError, ValueError):
        why = "cannot be read"
    if why:
        _vm.refuse(call, "page-item", f"and its page may name only items this agent moves or raised the open question on: {_gh.shown(gid)} {why}.")


def _strings(value: Any) -> "Iterator[str]":
    """Every string an item holds, wherever it is kept: an address of a page can stand in any of them."""
    stack = [value]
    while stack:
        x = stack.pop()
        if isinstance(x, str):
            yield x
        elif isinstance(x, dict):
            stack.extend(x.values())
        elif isinstance(x, list):
            stack.extend(x)


def _beside(call: "_vm.Call", number: int, named: set[str]) -> list[str]:
    """The open items that show canvas `number` (they are named by it, or their canvas field or any text of theirs links it). Refused when one of them asks a question that is not this agent's."""
    out = []
    for gid, _path, item in _store._open_files():
        meta = meta_of(item)
        if not (gid in named or _cfield.of(meta) == number or number in _c.asked_numbers("\n".join(_strings(item)))):
            continue
        if _vm.asking(meta) and not _vm.raised(call.agent, item):
            _vm.refuse(call, "shown-beside", f"and canvas {number} is shown on {_gh.shown(gid)} beside a question this agent did not raise and hold.")
        out.append(gid)
    return out


def _mark_shown(call: "_vm.Call", gids: list[str], number: int) -> None:
    """Mark each item that shows the page as changed (`REV`): the reference of its question changes (model/ask_ref.py), now and for every later writing of the ask, so an answer to what was shown before is not
    taken. A question standing open there, this agent's own, is put to the member again, as a rewording does, with a line in the timeline and in History."""
    asked = False
    for gid in gids:
        item = _store._load(gid)
        meta = item["metadata"] = meta_of(item)
        meta[REV] = f"{number}:{time.time_ns()}"
        if _vm.asking(meta):
            asked, now = True, time.time()
            _timeline.add(meta, "Changed: canvas page.", call.agent, now)
            _stall.note(meta, now, f"asked again: {call.agent} changed canvas {number}, shown beside the question")
            meta[_measures.ASKED] = [*(meta.get(_measures.ASKED) or []), now]
            item["updated"] = item["state_updated"] = item["confirmed"] = now
        _writes.save(gid, item, note="canvas page changed beside the item")
    if asked:
        _hooks().publish()


def add(text: str, title: str, session: str) -> tuple[int, str, list[str]]:
    """canvas_write.add for a VM-held key."""
    call, who = _who()
    _w._writes("a canvas write")
    _data, _name, named = _page_of(call, text, title)
    beside: list[str] = []
    with _writes.ITEM_LOCK:
        for gid in sorted(named):
            _may_name(call, gid)
        number, result, notices = _w.add(text, title, session, creator=who, guard=lambda n: beside.extend(_beside(call, n, named)))
        _mark_shown(call, beside, number)      # a new page beside a question is drawn open there, as a change to the old one would be
    return number, result, notices + ([_NO_PICK] if _decision.blocks(text) else [])


def update(number: Any, text: str, title: str, session: str) -> tuple[int, str, list[str]]:
    """canvas_write.update for a VM-held key."""
    call, who = _who()
    _w._writes("a canvas write")
    number = _w._number(number)

    def own(rec: dict[str, Any]) -> None:
        if rec.get("creator") != who:
            _vm.refuse(call, "not-creator", f"and canvas {number} was not made by this agent from this VM, so it cannot revise it. Add a canvas of your own, or ask a session outside the VM.")

    with _writes.ITEM_LOCK:
        rec = _w._read(number)
        own(rec)
        if rec["current"] is None:
            raise ToolError(f"Refused: canvas {number} has no current page yet: nothing to revise")
        try:
            was = _w.read_page(number)
        except ToolError:
            was = ""
        data, name, named = _page_of(call, text, title, was)
        named |= _named_before(call, number, rec)      # what the page before this one named is changed by this write too
        for gid in sorted(named):
            _may_name(call, gid)
        beside = _beside(call, number, named)
        if hashlib.sha256(data).hexdigest() != rec["current"]["sha256"] or (name and name != rec["title"]):      # the title is read beside the question too
            _mark_shown(call, beside, number)      # before the page: a save that then fails has asked once too often, never once too few
        number, result, notices = _w.update(number, text, title, session, guard=own)
    return number, result, notices + ([_NO_PICK] if _decision.blocks(text) else [])
