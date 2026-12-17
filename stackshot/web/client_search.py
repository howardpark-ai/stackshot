"""client_search.py: `GET /client/search?q=<words>[&limit=<n>]`, a script's search of this board's items by words, read only.

`payload(params)` -> (status, body): 200 `{query, total, items: [{shown, state, updated, subject, line}]}`, or 400 and a line of text for a query, a limit or a `locale` that does not fit.

  query     the words searched, lower-cased ("quoted text" is one word); a one-letter ASCII word is left out
  total     how many items hold at least one of the words; `items` holds the best `limit` of them (10 unless asked, at most 100)
  shown     the item's id as a person reads it (`<board name>#N`)
  state     `open` or `closed`
  updated   the item's last write in epoch seconds
  subject   the subject, without its filing prefix
  line      the line of the item's text that holds the most of the words, cut around the match; the subject when only the subject holds one

`locale=ko` gives `subject` and `line` in the Korean the translator stored (service/client_words.py), each in English where none is stored; what matches, how many, and the order are those of the English text (the index holds no Korean). The line is the
Korean of the line that matched: a field whose Korean has not the same lines as the original gives the original line.

Order: the item that holds more of the words; among equals, more of them in the subject; then the one changed last. A word is a plain case-insensitive substring, so a Korean stem finds the word with its particle.

What is searched is each item's own text in the board's search index (web/search.py: subject, goal, description, outcome, next, ask), open and closed, not its History. A test item and a deleted item are not
listed. An item the index has not caught up with is read from its file, so a write is never missed and the search writes no index row. Who may read: the machine token, the gate of `item-record`
(web/routes/client_api.py)."""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from fastmcp.exceptions import ToolError

from stackshot.core import store as _store
from stackshot.github import ghsync as _gh
from stackshot.service import client_words as _words
from stackshot.service.store import _load
from stackshot.web import search as _search

LIMIT = 10
LIMIT_MAX = 100
LINE = 160          # characters of the matching line

_META: dict[str, tuple[tuple[int, int], str, float]] = {}      # item file -> ((mtime_ns, size), status, last write): a file is parsed once per version


def _item_rows() -> list[dict[str, Any]]:
    """The items a search may list: every item file but a test item's and a deleted one's."""
    rows = []
    for gid, path in _store._item_files():
        try:
            st = path.stat()
            sig = (st.st_mtime_ns, st.st_size)
            hit = _META.get(str(path))
            if not hit or hit[0] != sig:
                item = json.loads(path.read_bytes())
                hit = (sig, str(item.get("status") or ""), float(item.get("updated") or st.st_mtime))
                _META[str(path)] = hit
        except (OSError, ValueError, TypeError, AttributeError):
            continue
        if hit[1] != "deleted":
            rows.append({"gid": gid, "_path": str(path), "status": hit[1], "updated": hit[2]})
    return rows


def _best(subject: str, lines: list[str], words: list[str]) -> str:
    """The line (of `lines`) that holds the most of the words, the subject when none does."""
    best, held = subject, 0
    for line in lines:
        low = line.lower()
        n = sum(w in low for w in words)
        if n > held:
            best, held = line, n
    return best


def _line(subject: str, body: str, words: list[str]) -> str:
    return _cut(_best(subject, body.splitlines(), words), words)


def _cut(best: str, words: list[str]) -> str:
    text = " ".join(best.split())
    low = text.lower()
    at = min((low.find(w) for w in words if w in low), default=0)
    start = max(0, min(at - 40, len(text) - LINE))
    return ("…" if start else "") + text[start:start + LINE] + ("…" if start + LINE < len(text) else "")


def _in_korean(gid: str, subject: str, body: str, words: list[str], w: _words.Words) -> tuple[str, str]:
    """(subject, line) of a hit in the Korean stored for the item. The line is the Korean of the line that matched, taken from a field of the index text whose Korean has as many lines as the original; where
    there is none the line stays as it was."""
    try:
        item = _load(gid)
    except (ToolError, ValueError, TypeError):
        return subject, _line(subject, body, words)
    en_line = _best(subject, body.splitlines(), words)
    ko_subject = w.title(gid, item.get("subject")) or subject
    if en_line == subject:
        return ko_subject, _cut(ko_subject, words)
    for field in _search.item_fields(item):
        en = _search._clean(field, _search.CAP["item"]).splitlines()
        ko = _search._clean(w(gid, field), _search.CAP["item"]).splitlines()
        if en_line in en and len(en) == len(ko):
            return ko_subject, _cut(ko[en.index(en_line)], words)
    return ko_subject, _line(subject, body, words)


def payload(params: dict[str, str]) -> tuple[int, dict[str, Any] | str]:
    q = str(params.get("q") or "")
    words = list(dict.fromkeys(w for w in _search.words(q) if len(w) >= _search.MIN_CHARS or not w.isascii()))
    if not words or len(q) > _search.MAX_Q or _search.unit_count(q) > _search.MAX_TERMS:
        return 400, f"q = the words to search for: 1 to {_search.MAX_TERMS} words, at most {_search.MAX_Q} characters, a Latin word at least {_search.MIN_CHARS} letters"
    raw = str(params.get("limit") or LIMIT)
    if not (raw.isascii() and raw.isdigit() and len(raw) <= 3 and 1 <= int(raw) <= LIMIT_MAX):
        return 400, f"limit = a number from 1 to {LIMIT_MAX}"
    locale = _words.asked(params)
    if locale is None:
        return 400, _words.REFUSAL
    rows = _item_rows()
    try:
        texts = _search.item_texts(rows)
    except sqlite3.DatabaseError as e:
        if not _search._corrupt(e):
            raise
        _search.rebuild(f"{e.__class__.__name__}: {e}")
        return 503, "the search index is being rebuilt; ask again"
    hits = []
    for r, (gid, subject, body) in zip(rows, texts):
        s, b = subject.lower(), body.lower()
        in_subject = sum(w in s for w in words)
        held = sum(w in s or w in b for w in words)
        if held:
            hits.append((held, in_subject, r["updated"], gid, subject, body, r["status"]))
    hits.sort(key=lambda h: h[:3], reverse=True)
    w = _words.Words(locale)
    items = []
    for _held, _in, updated, gid, subject, body, status in hits[:int(raw)]:
        shown_subject, line = _in_korean(gid, subject, body, words, w) if w.on else (subject, _line(subject, body, words))
        items.append({"shown": _gh.shown(gid), "state": "closed" if status == "completed" else "open", "updated": updated, "subject": shown_subject, "line": line})
    return 200, {"query": " ".join(words), "total": len(hits), "items": items}
