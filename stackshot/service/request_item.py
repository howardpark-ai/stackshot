"""request_item.py: the item a handoff message files by itself, and the list a client reads of those items.

A listed sender (`[front] request_item_senders`, none by default) hands a request to another agent by message. `for_handoff` files one item for it before the message goes: the title is the first sentence of the message with relay boilerplate and ids left off, the recipient moves it, and its project is the one the board
roster gives the recipient. The item keeps `metadata.request` = {by, asked_at, message, to, hash}. The caller (service/messaging.py) decides that the message is a request (no fyi, question, answer, report or no-action note, and no open item named) and puts the
item's id in the envelope and in the sender's reply. No notice is sent for the new item: the message itself is the one push.

`asked_at` is when the person last typed to the sender (the time of their last prompt, copied from the agents box when it is another machine), else the time of the send.
The same words to the same agent file no second item while the first is open, or for 24 hours after it closes.
A recipient the roster does not list, a front agent, and an agent of another board get no item: each board is its own server, so this one cannot write there.
Nothing here ever stops a message: every failure is a log line, and the message goes as it would have.

`listing(done_hours)` is `GET /client/requests`: every open item filed this way and those closed within `done_hours`, newest request first."""
from __future__ import annotations

import hashlib
import re
import sys
import threading
import time
from typing import Any

from fastmcp.exceptions import ToolError

from stackshot.anchors import anchors as _anc
from stackshot.core import agentbox as _ab
from stackshot.core import board_names as _bn
from stackshot.core import instance as _inst
from stackshot.core import roster as _roster_mod
from stackshot.core.store import _item_files
from stackshot.github import ghsync as _gh
from stackshot.model import field_gates as _fg
from stackshot.model import model as _model
from stackshot.model import title_label as _tl
from stackshot.projects import roster_read as _roster_read
from stackshot.service import client_reads as _cr
from stackshot.service import client_words as _words
from stackshot.service import create as _create_svc
from stackshot.service import front_turn as _front_turn
from stackshot.service import store as _svcstore
from stackshot.service import telling as _telling
from stackshot.service import writes as _writes
from stackshot.waits import stall_alarm as _stall_alarm

KEY = "request"                    # the metadata key of an item filed from a message
REUSE_CLOSED_S = 24 * 3600         # a repeat of a request answers with its item this long after the item closed
DONE_HOURS, DONE_HOURS_MAX = 24, 168
_LOCK = threading.Lock()           # the look for the item and the write that follows are one step
_TITLE_FALLBACK = "A request from {by}"      # no message id or session id ever reaches a line a person reads: the link to the message is metadata.request.message
_REWRITE = "on your first write, rewrite the title and this line in one short sentence"      # the title and the next line are a first guess from the message's opening; update takes a new subject and next


def _log(line: str) -> None:
    print(f"request item: {line}", file=sys.stderr, flush=True)


def listed_as(spellings: list[str]) -> str:
    """The name `[front] request_item_senders` lists the sender under, out of its spellings; "" when it lists none of them."""
    listed = _front_turn.request_item_senders()
    return next((s for s in spellings if s.casefold() in listed), "")


_LEAD_ID = re.compile(r"^(?:\[[^\]\n]*(?:#\d+|\b[sgl]\d+)\]\([^)\n]*\)|[(\[]*(?:(?i:" + _bn.NAME + r")#\d+|\b[sgl]\d+)(?![\w#])[)\]]*)[\s:：,;.\-–—]*")      # an item id the line opens with (as a link, bracketed or bare), and the separator after it
_SEPS = " .…,;:：-–—("
_INTERNAL_ID = re.compile(r"\bm-[0-9a-f]{8}\b|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.IGNORECASE)      # a message id, a session id
_BOILER = (      # what a relayed message opens with that is no part of the request: a quoted `Name 14:39 KST original:`, `Add to item N.`, a relay tag such as [answer] or [for Name]
    re.compile(r"^[\"'\u201c\u2018>\s]*[^\s:]+ +\d{1,2}:\d{2}(?::\d{2})? *[A-Za-z]{0,4} +(?i:original|said|wrote)\b *:?\s*"),
    re.compile(r"^(?i:add to (?:item )?)\S+?(?:[.:]\s+|[.:]?$)\s*"),
    re.compile(r"^\[[^\]\n]{1,40}\](?!\()[\s:：,;.\-–—]*"),
)
_SENTENCE_END = re.compile(r"(?<=[.!?\u3002])\s+(?=[^a-z\s])")      # a full stop, then a capital, digit or other non-lowercase: not `e.g. x`


def _line_title(raw: str, lim: int) -> str:
    """One line as a title: markdown marks, a leading item id (and its separator), relay boilerplate and any message or session id off, the first sentence, cut at a word to `lim`, no dangling separator or ellipsis. "" when nothing but an id or marks was there."""
    line = raw.strip().lstrip("#>*-• ").strip().strip("*_ ").strip()
    line = " ".join(line.split())
    line = _LEAD_ID.sub("", _tl.bare(_LEAD_ID.sub("", line, count=1), or_blank=True).strip(), count=1).strip()      # an id before a tag, or behind it
    for _ in range(4):      # boilerplate in any order, each at most once or twice
        was = line
        for rx in _BOILER:
            line = rx.sub("", line, count=1).strip()
        line = _LEAD_ID.sub("", " ".join(_INTERNAL_ID.sub("", line).split())).strip().lstrip(_SEPS[:-1] + " ").strip()
        if line == was:
            break
    line = _SENTENCE_END.split(line, 1)[0]      # the first sentence
    if lim and len(line) > lim:
        cut = line[:lim + 1].rsplit(" ", 1)[0] if " " in line[:lim + 1] else line[:lim]
        line = cut[:lim]
    return line.rstrip(_SEPS)


def _title(text: str) -> str:
    """The title of the request: its first line that says something besides an item id, without markdown marks or a leading id, cut at a word to the subject limit. No ellipsis: the subject check refuses one.
    The ids are written as they are shown first, so the length counted is the length stored."""
    lim = _fg._subject_max()
    shown = _svcstore._shown_ids(text)
    return next((t for t in (_line_title(x, lim) for x in shown.splitlines()) if t), "")


def _asked_at(sender: str, idx: dict[str, dict[str, Any]], now: float) -> int:
    """When the person last typed to `sender`: the newest prompt time under any session id of that name, else `now`."""
    ids = {k for k, r in idx.items() if isinstance(r, dict) and _anc.same_session(r.get("name"), sender)}
    ids.add(_telling._hooks().session_id(sender))
    seen = []
    try:
        folder = _ab.prompts_dir()
        for sid in ids:
            if not sid or "/" in sid:
                continue
            try:
                at = float((folder / sid).read_text(encoding="utf-8").split()[0])
            except (OSError, ValueError, IndexError):
                continue
            if 0 < at <= now + 60:
                seen.append(at)
    except Exception as e:  # noqa: BLE001
        _log(f"prompt time of {sender} not read, the send time is kept: {e.__class__.__name__}: {e}")
    return int(max(seen, default=now))


def _project_of(name: str) -> tuple[str, str]:
    """(the project key of `name` on this board, "") by the board roster, or ("", why there is none)."""
    ros = _roster_read.load_roster()
    entry = ros.entries.get(name) or next((e for e in ros.entries.values() if name in e.aliases), None)
    if entry is None:
        return "", "the board roster does not list it"
    if entry.front:
        return "", "it is a front agent"
    if entry.board != ros.board:
        return "", f"it is an agent of the {entry.board} board and this server writes the {ros.board} board"
    mine = sorted((m for m in entry.projects if not m.front), key=lambda m: (_roster_mod.BUILDER not in m.roles, _roster_mod.LEAD not in m.roles, m.project))
    if not mine:
        return "", "the board roster gives it no project"
    return mine[0].project, ""


def _digest(to: str, text: str) -> str:
    return hashlib.sha256(f"{to.casefold()}\n{' '.join(text.split()).casefold()}".encode("utf-8")).hexdigest()[:20]


def _filed() -> list[tuple[str, dict[str, Any]]]:
    """Every item that was filed from a message, as (gid, item). Test items are left out."""
    out = []
    for gid, p in _item_files():
        try:
            if f'"{KEY}"' not in p.read_text(encoding="utf-8"):
                continue
            item = _svcstore._load(gid)
        except Exception:  # noqa: BLE001  — one unreadable file hides no other
            continue
        if isinstance((item.get("metadata") or {}).get(KEY), dict):
            out.append((gid, item))
    return out


def _closed_at(item: dict[str, Any]) -> float:
    try:
        return float(item.get("state_updated") or item.get("updated") or 0)
    except (TypeError, ValueError):
        return 0.0


def _reusable(digest: str, now: float) -> str:
    for gid, item in _filed():
        if item["metadata"][KEY].get("hash") != digest:
            continue
        if item.get("status") == "open" or now - _closed_at(item) <= REUSE_CLOSED_S:
            return gid
    return ""


def _next_line(mover: str, said: str) -> str:
    """The one next line: what was asked in a short sentence, then the rewrite request. No message id."""
    return f"{mover}: {said}; {_REWRITE}"


def _create(subject: str, by: str, mover: str, project: str, said: str, record: dict[str, Any]) -> str:
    desc = "\n".join((f"- {by} handed this to {mover} by message",
                      "- The request is in the message; the title is the first sentence of it",
                      "- Finished when what was asked is done and the close says what came of it"))
    had = _writes.terminal_row()
    _writes.TERMINAL_ROW.on = True      # filed by the server: it owes no page, and nobody is charged for it
    try:
        gid, _reply = _create_svc.create_item(subject=subject, description=desc, project=project, owner=by, next=_next_line(mover, said),
                                              mover=mover, by=f"{by} (by message)", extra={KEY: record}, told_by_caller=True)
    finally:
        _writes.TERMINAL_ROW.on = had
    return gid


def for_handoff(to: str, text: str, by: str, message_id: str, idx: dict[str, dict[str, Any]]) -> tuple[str, bool]:
    """The item for the request `text` that the listed sender `by` hands to `to` -> (its id, was it there already); ("", False) when none is filed. Never raises."""
    try:
        name = str((idx.get(to) or {}).get("name") or to)
        if _anc.same_session(name, by):
            return "", False
        title = _title(text)
        project, why = _project_of(name)
        if not project:
            _log(f"none for message {message_id} from {by} to {name}: {why}")
            return "", False
        now = time.time()
        digest = _digest(name, text)
        record = {"by": by, "asked_at": _asked_at(by, idx, now), "message": message_id, "to": name, "hash": digest}
        with _LOCK:
            if gid := _reusable(digest, now):
                _log(f"message {message_id} from {by} to {name} repeats {_gh.shown(gid)}: none filed")
                return gid, True
            try:
                gid = _create(title or _TITLE_FALLBACK.format(by=by), by, name, project, title or f"do what {by} asked", record)
            except ToolError as e:      # a first line the item gates refuse as a title: filed under a plain one
                _log(f"message {message_id}: the first line was refused as a title ({e.__class__.__name__}: {str(e)[:200]}); filing under a plain one")
                gid = _create(_TITLE_FALLBACK.format(by=by), by, name, project, f"do what {by} asked", record)
        _log(f"{_gh.shown(gid)} filed from message {message_id}: {by} to {name} ({project})")
        return gid, False
    except Exception as e:  # noqa: BLE001  — the message goes either way
        _log(f"FAILED for message {message_id} from {by} to {to}, the message is sent without one: {e.__class__.__name__}: {str(e)[:400]}")
        return "", False


def envelope_line(gid: str, repeat: bool) -> str:
    """The line the recipient's envelope carries under the sender's words."""
    return (f"[request item {_gh.shown(gid)}] " + ("This request is already recorded there." if repeat else "This request is recorded there with you as its mover.")
            + " Keep its step status current and close it with what came of it.")


def reply_line(gid: str, repeat: bool, to: str) -> str:
    """What the sender's reply says of the item."""
    return f"\nrequest item {_gh.shown(gid)} " + ("already records this request" if repeat else f"filed for this request, moved by {to}")


def _row(gid: str, item: dict[str, Any], names: dict[str, str], words: _words.Words) -> dict[str, Any]:
    meta = item.get("metadata") or {}
    rec = meta[KEY]
    done = item.get("status") == "completed"
    work = None if done else _stall_alarm.work_line(meta)
    full = dict(item, gid=gid)
    return {
        "board": _gh.board_name(_inst.BOARD_URL) or _gh.id_prefix(),
        "number": int(gid[1:]),
        "shown": _gh.shown(gid),
        "url": _gh.item_link(_inst.BOARD_URL, gid),
        "title": words.title(gid, item.get("subject")),
        "requested_by": str(rec.get("by") or ""),
        "asked_at": int(rec.get("asked_at") or 0),
        "mover": (not done and _cr._item_mover_label(full, names)) or str(rec.get("to") or ""),
        "state": "done" if done else "open",
        "done_at": int(_closed_at(item)) if done else None,
        "outcome": words(gid, str(meta.get("outcome_text") or meta.get("reason") or meta.get("outcome") or "")) if done else "",
        "progress": words(gid, work[0]) if work else "",
        "progress_at": int(work[1]) if work else None,
        "message_id": str(rec.get("message") or ""),
        "from_request": True,
    }


def listing(done_hours: int = DONE_HOURS, words: _words.Words | None = None) -> dict[str, Any]:
    """{"items": [...]}: the open items filed from a message and those closed within `done_hours` (at most DONE_HOURS_MAX), newest request first. An item moved to another board is that board's to list. `words` puts the title, outcome and progress in the asked language (Korean where stored, else English; none is English)."""
    now = time.time()
    since = now - min(max(done_hours, 0), DONE_HOURS_MAX) * 3600
    names = _anc.names()
    words = words or _words.Words()
    rows = []
    for gid, item in _filed():
        if item.get("status") != "open" and (_model.is_moved_stub(item) or _closed_at(item) < since):
            continue
        rows.append(_row(gid, item, names, words))
    return {"items": sorted(rows, key=lambda r: (r["asked_at"], r["number"]), reverse=True)}
