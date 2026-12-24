"""bare_board_id.py: the old single-board id form in a text, and the form that says which board.

An item id says its board: `<board name>#N`. The older form wrote the word "board" where the board's name goes, so a reader of a text (a heading link on a canvas page, a line of next, a close's
summary) could not tell which board it names. A board that has a name no longer writes it, and the write checks (model/field_gates.py `bare_board_id_faults`, service/canvas_write.py) refuse
a session's text that holds one. This module is the shared reading of such a text: where the old form stands (`found`), and the same text with each one written with the board's name (`fix`),
which the one-off sweep (tools/bare_board_id_report.py) uses.

A form inside a code span or a fenced block is literal text and is left alone, as is any word that merely ends in "board" or a board's own name followed by `#`.

A domain module: text in, text out, no store and no config."""
from __future__ import annotations

import re
from urllib.parse import unquote

OLD_WORD = "board"
_HASH = "#"
RX = re.compile(r"(?<![\w\-/])" + OLD_WORD + _HASH + r"([1-9][0-9]*)(?![0-9a-z_])", re.I)      # the old form: no word character, hyphen or slash before it, a number after it, then no ASCII letter or digit (a language may write a particle against it)
_FENCE = re.compile(r"```.*?```|~~~.*?~~~", re.S)
_SPAN = re.compile(r"`[^`\n]*+`")
_MD_AFTER = re.compile(r"\s*\]\(\s*<?([^)\s>]+)")                  # `](url` straight after a link's words
_HTML_BEFORE = re.compile(r"""href\s*=\s*["']([^"']+)["'][^>]*>\s*$""", re.I)       # `href="url">` straight before an anchor's words
_ITEM_URL = re.compile(r"(?:[?&]item=|/(?=[a-z0-9\-]+/items/))([a-z0-9][a-z0-9\-]*)/(?:items/)?([1-9][0-9]*)(?![0-9])", re.I)


def _masked(text: str) -> str:
    """The text with each code span and fenced block blanked to same-length filler, so a match offset reads the same in both."""
    blank = lambda m: re.sub(r"[^\n]", "\0", m.group(0))
    return _SPAN.sub(blank, _FENCE.sub(blank, text))


def found(text: object) -> list[str]:
    """The old-form ids a text writes, each as written, once, in order of first appearance."""
    t = str(text or "")
    if OLD_WORD not in t.lower():
        return []
    return list(dict.fromkeys(m.group(0) for m in RX.finditer(_masked(t))))


def link_board(text: str, m: "re.Match[str]", number: str) -> str:
    """The board a link names when the old-form id `m` is the words of a link whose address is an item address `<board>/items/<number>` (or the older `?item=<board>/<number>`) with the same number: that board's name, else "".
    The words of a Markdown link `[words](url)` and of an anchor `<a href="url">words</a>` are read."""
    url = ""
    after = _MD_AFTER.match(text, m.end())
    if after:
        url = after.group(1)
    else:
        before = _HTML_BEFORE.search(text[max(0, m.start() - 600):m.start()])
        if before and text[m.end():m.end() + 8].lower().startswith("</a"):
            url = before.group(1)
    hit = _ITEM_URL.search(unquote(url)) if url else None
    return hit.group(1).lower() if hit and hit.group(2) == number else ""


def fix(text: object, own: str) -> tuple[str, int, int]:
    """(the text with each old-form id written with a board's name, how many took the board a link's address names, how many took `own`). A board
    with no name of its own (`own` empty or the old word itself) corrects only what a link names. An id that no name is known for stays as written."""
    t = str(text or "")
    masked = _masked(t)
    out, at, via_link, via_own = [], 0, 0, 0
    for m in RX.finditer(masked):
        name = link_board(t, m, m.group(1)) or ""
        if name:
            via_link += 1
        elif own and own.lower() != OLD_WORD:
            name, via_own = own, via_own + 1
        else:
            continue
        out += [t[at:m.start()], f"{name}{_HASH}{m.group(1)}"]
        at = m.end()
    return ("".join(out) + t[at:] if out else t), via_link, via_own


ITEM_TEXTS = ("next", "ask", "goal", "brief", "reason", "wait_event", "wait_basis", "wait_reason")      # the text fields an open item keeps in its metadata


def item_texts(item: dict) -> list[tuple[str, str]]:
    """(field, text) of each text of an item that holds the old form: its subject, description, the metadata texts and the words of each step."""
    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    out = [(k, str(item.get(k) or "")) for k in ("subject", "description")]
    out += [(k, str(meta.get(k) or "")) for k in ITEM_TEXTS]
    out += [(f"steps[{i}]", str(st.get("text") or "")) for i, st in enumerate(meta.get("steps") or []) if isinstance(st, dict)]
    return [(k, t) for k, t in out if found(t)]


def item_fixed(item: dict, own: str) -> tuple[dict, int, int]:
    """(a copy of the item whose texts (`item_texts`) write the old form with a board's name, how many took a link's board, how many took `own`). The item itself is not changed."""
    new = {**item, "metadata": dict(item["metadata"])} if isinstance(item.get("metadata"), dict) else dict(item)
    meta = new.get("metadata") if isinstance(new.get("metadata"), dict) else {}
    a = b = 0
    for k, t in item_texts(item):
        fixed, x, y = fix(t, own)
        a, b = a + x, b + y
        if k.startswith("steps["):
            if meta["steps"] is item["metadata"]["steps"]:
                meta["steps"] = [dict(st) if isinstance(st, dict) else st for st in meta["steps"]]
            meta["steps"][int(k[6:-1])]["text"] = fixed
        elif k in ("subject", "description"):
            new[k] = fixed
        else:
            meta[k] = fixed
    return new, a, b
