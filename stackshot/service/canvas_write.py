"""canvas_write.py: the canvas commands, the writes and reads on top of the store in service/canvas.py (docs/canvas.md): add, update, history, undo and list.

    add(text, ...)        a new canvas under the next number (after the counter and after the highest folder, so a number is never given twice); the page is checked and the canvas's item is the one its link names
    update(n, text, ...)  a revision: the page replaces the current one under the same number, and the page it replaces is kept as a version, its id the time it was replaced
    undo(n, ...)          the newest version is the current page again; the page it replaces is kept as a version, so a second undo goes back
    history(n), listing() the versions of one canvas newest first, and the canvases
    read_page(n, version) the stored page of a canvas, or of one of its versions, as text, cut at READ_CAP bytes with a line that says how much was left out

A page is saved only when it holds, in its first part, a link to an item (`href="<site root>/<board>/items/N"`, or the older `<site root>/?item=<board>/N`; canvas_page.item_link), is text (UTF-8, no NUL byte, not empty, at most MAX_BYTES). A decision page that
is long or opens without a question and a recommendation is saved all the same, with a notice in the answer (canvas_page.notices), as is a page whose marked options differ from the options of an item it links (page_marks_note) and a page whose decision block (service/decision_block.py) does not fit its item. Writes are off until `[canvas] write` is true (they stay off until the
import has moved the pages in, since two stores would give out the same numbers); the reads are never off. Each write is one stretch under the store's lock, the bytes written before the record that names
them, as the import does. The same store, record and files as the import: a canvas written here and one moved in read alike.

A service module: it imports core, the model and canvas.py (the store) and canvas_page.py (the page checks)."""
from __future__ import annotations

import datetime
import hashlib
import json
import re
import time
from typing import Any, Callable

from fastmcp.exceptions import ToolError

from stackshot.core import config as _cfg
from stackshot.core import readonly as _ro
from stackshot.github import ghsync as _gh
from stackshot.model import bare_board_id as _bbi
from stackshot.model.ids import link_gid
from stackshot.service import canvas as _c
from stackshot.service import decision_block as _decision
from stackshot.service import page_marks_note as _options
from stackshot.service import canvas_page as _page
from stackshot.model.item import meta_of

READ_CAP = 200_000       # what one read returns of a page (an MCP result is no place for 5 MiB); the rest is at the page's address
WRITE_OFF = "the canvas writes are off ([canvas] write = false) until the pages are moved in; the reads (history, list, read) work"
_EMPTY = {"schema": _c.SCHEMA, "title": "", "item": None, "current": None, "versions": []}


def write_on() -> bool:
    """[canvas] write (default false): only a true written as TOML's true turns it on."""
    return _cfg.CANVAS_WRITE.value()


def board() -> str:
    return _gh.board_base(str(_cfg.get("instance", "board_url") or ""))


def address(number: int) -> str:
    return f"{board()}{_c.PATH}/{number}"


def _refuse(why: str) -> ToolError:
    return ToolError("Refused: " + why)


def _number(n: Any) -> int:
    try:
        return _c._whole(n, "number")
    except _c._Refused as e:
        raise _refuse(str(e)) from None


def _read(number: int, reading: bool = False) -> dict[str, Any]:
    try:
        rec = _c.read(number)
    except _c.Unreadable as e:
        raise _refuse(str(e) if reading else f"{e}: nothing written over it") from None
    if rec is None:
        raise _refuse(f"no canvas {number}" + ("" if reading else ": a new canvas is add"))
    return rec


def _checked(text: Any, title: Any, kept: dict[str, Any] | None = None) -> tuple[bytes, str, str | None]:
    """The page's bytes, its title and the id of the item its link names; a refusal for the first thing that does not hold. `kept`: the record the page revises, for a write that does not
    hold the page to the rule for a new one (the old-id sweep, bare_id_write): a page with no item link keeps the item its record has."""
    if not isinstance(text, str) or not text.strip():
        raise _refuse("the page is empty: pass page=<the page's HTML text>")
    if "\0" in text:
        raise _refuse("the page holds a NUL byte")
    try:
        data = text.encode("utf-8")
    except UnicodeEncodeError:
        raise _refuse("the page is not UTF-8 text") from None
    if len(data) > _c.MAX_BYTES:
        raise _refuse(f"the page is {len(data)} bytes, over the {_c.MAX_BYTES}-byte limit")
    try:
        name = _c._text(title, "title", _c.TITLE_MAX)
    except _c._Refused as e:
        raise _refuse(str(e)) from None
    base = board()
    if not base and kept is None:
        raise _refuse("this board has no address ([instance] board_url), so a page has no item link to check")
    found = _page.item_link(text, base) if base else None
    if found is None and kept is not None:
        return data, name, kept.get("item")
    if found is None:
        raise _refuse(f'the page has no item link in its first part: open it with <a href="{_gh.item_link(str(_cfg.get("instance", "board_url") or ""), "N")}"><board name>#N</a>, the link to the item it is for (the text <board name>#N alone is not a link)')
    return data, name, link_gid(found)


def _old_form(text: str, item: str, was: str = "") -> None:
    """Refuse a page that writes an item in the old single-board id form (model/bare_board_id.py), which does not say which board it means. `was`: the page this one replaces: an id it already
    held is no reason to refuse a revision that leaves it, as for an item's fields (field_gates.bare_board_id_faults). A board with no name of its own writes that form, so none is refused."""
    name = _gh.id_prefix()
    if name == _bbi.OLD_WORD:
        return
    held = set(_bbi.found(was))
    bad = [b for b in _bbi.found(text) if b not in held]
    if bad:
        raise _refuse(f"the page writes {', '.join(bad[:3])}, the old single-board id form, which does not say which board it means (a link's words too). Write {name}#{bad[0].partition('#')[2]} for an item of this board"
                      f" (the page is for {_gh.shown(item)}), or the other board's name and number for an item of another board, and save the page again")


def _is_decision(item: str) -> bool:
    """True when the item the page is for is one that needs a decision; an item that cannot be read is no decision."""
    from stackshot.service.store import _load
    try:
        needs = (meta_of(_load(item))).get("needs") or []
    except Exception:      # noqa: BLE001  (a missing or unreadable item: no notice, the page is saved all the same)
        return False
    return "decision" in needs


def _option_labels(item: str) -> list[str]:
    """The labels of the options the item stores, as its answer box draws them; [] for an item with none or one that cannot be read."""
    from stackshot.model import option_labels as _ol
    from stackshot.service.store import _load
    try:
        stored = [str(o.get("label") or "").strip() for o in (meta_of(_load(item))).get("options") or [] if isinstance(o, dict)]
    except Exception:      # noqa: BLE001  (a missing or unreadable item: nothing to compare with)
        return []
    return _ol.strip_letters(stored) if stored else []


def _notices(text: str, item: str, number: int | None = None) -> list[str]:
    out = _page.notices(text, board(), _is_decision(item)) + _page.dark_notices(text) + _options.for_canvas(text, board(), number)
    if _decision.blocks(text):
        out += _decision.notices(text, _gh.href_id(item), _option_labels(item))
    return out


def _now(rec: dict[str, Any]) -> tuple[float, str]:
    """The time of a write and the id of the version it makes: that time, and always newer than any version the record holds."""
    t = time.time()
    stamp = datetime.datetime.fromtimestamp(t, datetime.timezone.utc)
    ids = [v["id"] for v in rec["versions"]]
    top = max(ids, default="")
    vid = stamp.strftime("%Y%m%dT%H%M%S.%fZ")
    while vid <= top:
        stamp += datetime.timedelta(microseconds=1)
        vid = stamp.strftime("%Y%m%dT%H%M%S.%fZ")
    return t, vid


def _item_of(data: bytes, fallback: str | None) -> str | None:
    """The item the page's own link names, `fallback` when it names none (a page moved in, an old version without an item)."""
    found = _page.item_link(data.decode("utf-8", "replace"), board()) if board() else None
    return link_gid(found) if found is not None else fallback


def _also_of(data: bytes | str, item: str | None) -> list[str]:
    """The other items the page's opening part links besides `item` (the first link), as ids in the order they stand; empty for a page that links one."""
    text = data if isinstance(data, str) else data.decode("utf-8", "replace")
    if not board():
        return []
    ids = [link_gid(n) for n in _page.item_links(text, board())]
    return [i for i in ids if i != item]


def _highest_folder() -> int:
    return max((int(p.name) for p in _c.root().iterdir() if p.is_dir() and re.fullmatch(_c.NUMBER, p.name)), default=0) if _c.root().is_dir() else 0


def _save(rec: dict[str, Any], data: bytes | None, high: int | None = None) -> None:
    """Write the bytes, the counter (a number is taken before anything can be seen under it) and then the record; the caller holds the lock."""
    number = rec["number"]
    if data is not None:
        blob = _c.root() / str(number) / f"{hashlib.sha256(data).hexdigest()}.html"
        if _c._file(blob, _c.MAX_BYTES) != data:
            _c._write(blob, data)
    if high is not None and high > _c.counter():
        _c._write(_c.root() / "counter", f"{high}\n".encode("ascii"))
    _c._write(_c.root() / str(number) / "canvas.json", (json.dumps(rec, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))


def _entry(data: bytes, when: float, session: str) -> dict[str, Any]:
    return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "modified": when, "session": session}


def _writes(what: str) -> None:
    try:
        _ro.guard(what)
    except _ro.ReadOnlyError as e:
        raise _refuse(str(e)) from None
    if not write_on():
        raise _refuse(WRITE_OFF)


def add(text: str, title: str = "", session: str = "", *, creator: dict[str, str] | None = None, guard: Callable[[int], None] | None = None) -> tuple[int, str, list[str]]:
    """A new canvas: (its number, "added", the notices). `creator` and `guard` are a VM-held key's (service/vm_canvas.py): who made the page, kept on it for good, and a last check of the number it takes, under the lock."""
    _writes("a canvas write")
    data, name, item = _checked(text, title)
    _old_form(text, item)
    who = _c._text(session, "session", _c.SESSION_MAX)
    notices = _notices(text, item)
    try:
        with _c._LOCK:
            number = max(_c.counter(), _highest_folder()) + 1
            if guard is not None:
                guard(number)
            when = time.time()
            rec = {**_EMPTY, "number": number, "title": name, "item": item, "also": _also_of(text, item), "current": _entry(data, when, who), "versions": []}
            if creator is not None:
                rec["creator"] = dict(creator)
            _save(rec, data, high=number)
    except _c.Unreadable as e:
        raise _refuse(f"{e}: nothing written over it") from None
    print(f"canvas {number}: added by {who or 'a session'}", flush=True)
    return number, "added", notices


def update(number: Any, text: str, title: str = "", session: str = "", *, keep_item: bool = False, guard: Callable[[dict[str, Any]], None] | None = None) -> tuple[int, str, list[str]]:
    """A revision of canvas `number`: (its number, "replaced" or "unchanged", the notices). `keep_item`: only the old-id sweep passes it; a page with no item link in its first part is then
    saved for the item its record has, every other check holds. `guard`: a VM-held key's last check of the record, under the lock."""
    _writes("a canvas write")
    number = _number(number)
    data, name, item = _checked(text, title, _read(number) if keep_item else None)
    try:
        was = read_page(number)
    except ToolError:
        was = ""      # no readable current page: the revision is refused below, in its own words
    _old_form(text, item or "", was)
    who = _c._text(session, "session", _c.SESSION_MAX)
    notices = _notices(text, item or "", number)
    with _c._LOCK:
        rec = _read(number)
        if guard is not None:
            guard(rec)
        old = rec["current"]
        if old is None:
            raise _refuse(f"canvas {number} has no current page yet: nothing to revise")
        when, vid = _now(rec)
        entry = _entry(data, when, who)
        if entry["sha256"] == old["sha256"]:
            result = "unchanged"
            also = _also_of(text, item)
            changed = (name and name != rec["title"]) or item != rec["item"] or also != rec.get("also", [])
            rec.update({"title": name or rec["title"], "item": item, "also": also})
            if changed:
                _save(rec, None)
        else:
            result = "replaced"
            rec["versions"] = [*rec["versions"], {"id": vid, **old, "title": rec["title"], "item": rec["item"]}]
            rec.update({"title": name or rec["title"], "item": item, "also": _also_of(text, item), "current": entry})
            _save(rec, data)
    print(f"canvas {number}: {result} by {who or 'a session'}", flush=True)
    return number, result, notices


def undo(number: Any, session: str = "") -> tuple[int, str, list[str]]:
    """The newest version of canvas `number` is its page again: (its number, "restored <id>", [])."""
    _writes("a canvas write")
    number = _number(number)
    who = _c._text(session, "session", _c.SESSION_MAX)
    with _c._LOCK:
        rec = _read(number)
        if not rec["versions"]:
            raise _refuse(f"canvas {number} has no earlier version to restore")
        back = max(rec["versions"], key=lambda v: v["id"])
        try:
            data = _c.page(number, back)
        except _c.Unreadable as e:
            raise _refuse(f"{e}: nothing written over it") from None
        if data is None:
            raise _refuse(f"the bytes of version {back['id']} of canvas {number} are not on disk: nothing changed")
        when, vid = _now(rec)
        old = rec["current"]
        rec["versions"] = [v for v in rec["versions"] if v["id"] != back["id"]]
        if old is not None:
            rec["versions"].append({"id": vid, **old, "title": rec["title"], "item": rec["item"]})
        # the record's title and item go back with the page: the ones saved with the version, else the item the page's own link names
        rec["title"] = back["title"] if isinstance(back.get("title"), str) else rec["title"]
        rec["item"] = back["item"] if "item" in back and (back["item"] is None or isinstance(back["item"], str)) else _item_of(data, rec["item"])
        rec["also"] = _also_of(data, rec["item"])
        rec["current"] = _entry(data, when, who or str(back.get("session") or ""))
        _save(rec, data)
    print(f"canvas {number}: restored {back['id']} by {who or 'a session'}", flush=True)
    return number, f"restored {back['id']}", []


def history(number: Any) -> list[dict[str, Any]]:
    """The versions of canvas `number`, newest first."""
    rec = _read(_number(number))
    return sorted(rec["versions"], key=lambda v: v["id"], reverse=True)


def listing() -> list[dict[str, Any]]:
    """Every canvas with a current page, in number order, as {number, title, bytes, modified}; a record that cannot be read is left out."""
    out = []
    for n in sorted(int(p.name) for p in (_c.root().iterdir() if _c.root().is_dir() else []) if p.is_dir() and re.fullmatch(_c.NUMBER, p.name)):
        try:
            rec = _c.read(n)
        except _c.Unreadable:
            continue
        if rec and rec["current"]:
            out.append({"number": n, "title": rec["title"], "bytes": rec["current"].get("bytes", 0), "modified": rec["current"]["modified"]})
    return out


def read_page(number: Any, version: Any = "") -> str:
    """The stored page of canvas `number`, or of its version `version` (an id from history), as text. A page over READ_CAP bytes is cut there (never inside a character) and a last line says how many bytes
    were left out and where the whole page is. Writes nothing."""
    if not number:
        raise _refuse("read takes number=<the canvas's number>")
    number = _number(number)
    rec = _read(number, reading=True)
    vid = str(version or "").strip()
    if vid:
        entry = next((v for v in rec["versions"] if v["id"] == vid), None)
        if entry is None:
            raise _refuse(f"no version {vid} of canvas {number}: history lists them")
    else:
        entry = rec["current"]
        if entry is None:
            raise _refuse(f"canvas {number} has no current page yet")
    try:
        data = _c.page(number, entry)
    except _c.Unreadable as e:
        raise _refuse(str(e)) from None
    if data is None:
        raise _refuse(f"the bytes of {'version ' + vid + ' of ' if vid else ''}canvas {number} are not on disk")
    if len(data) <= READ_CAP:
        return data.decode("utf-8", "replace")
    head = data[:READ_CAP].decode("utf-8", "ignore")
    kept = len(head.encode("utf-8"))
    return f"{head}\n[{len(data) - kept} bytes left out after the first {kept}: the full page is at {address(number)}{'/versions/' + vid if vid else ''}]"
