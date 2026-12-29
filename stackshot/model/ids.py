"""ids.py: item ids and the places an id is read from: an id as a session writes it → the store's (`_norm_id`, `_GID`), an item's address on the board (`_ITEM_KEY`, `_ITEM_PATH`, `_item_gid`),
and the ids named in a free text: the matchers that blank what is not plain text before an id is read (`_CODE_FENCE`, `_CODE_SPAN`, `_QUOTED`, the merge queue's group numbers `_MQ_GROUP` with `_without_mq_groups`,
and `_plain_text`), and the matcher of an id written as a plain word (`_ID_FORM`, `_ID_END`, `_ITEM_REF`).

A domain module: it takes text and ids in and gives ids and text out, with no store and no clock (what asks the store whether an item exists stays with the store's readers: `_shown_ids` in service/store.py,
`_item_refs` in service/agent_names.py). `_item_url` reads the board's URL, which core/instance.py holds."""
from __future__ import annotations

import re

from fastmcp.exceptions import ToolError

from stackshot.core import call_log as _calls
from stackshot.core import instance as _inst
from stackshot.github import ghsync as _gh

_GID = re.compile(r"^([a-z])#?(\d+)$")


# Matchers that blank what is not plain text before an id is read: a fenced block, an inline code span, and the merge queue's group numbers.
_CODE_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,}).*?(?:^[ \t]*\1[ \t]*$|\Z)", re.M | re.S)
_CODE_SPAN = re.compile(r"(`+)(?!`)[^\n]*?(?<!`)\1(?!`)")
# The merge queue numbers its groups g1, g2, … and a release log line carries them, in the forms "group g7", "split from g7" and
# "[g7]". g<n> is also the store id of an issue-numbered item (board#N), so a relayed release line would name an unrelated item.
# Those forms alone are blanked from a text before ids are read or shown; a bare g7, a "[g7](link)" and every other form still name.
_MQ_GROUP = re.compile(r"(?i:\b(?:group|split[ \t]+from))[ \t]+(?i:g)\d+(?![\w\-/\\]|\.\w)|\[(?i:g)\d+\](?![(\[])")


def _without_mq_groups(text: str) -> str:
    """`text` with each merge-queue group number ("group g7", "split from g7", "[g7]") blanked out (each character but a newline turned into \\0)."""
    return _MQ_GROUP.sub(lambda m: re.sub(r"[^\n]", "\0", m.group(0)), str(text or ""))


def _read_note(given: str, gid: str) -> None:
    """Note that the id `given` was read as the item `gid` ("read N as board#N"). A call counts a kind of fix once, so a second id read in the same call (an item_id and a superseded_by) joins the one line
    ("read N as board#N and M as board#M"), and the same id read again (the write reads its id at several steps) adds nothing."""
    part = f"{given} as {_gh.shown(gid)}"
    parts = [x for x in _calls.unfix("item-id").removeprefix("read ").split(" and ") if x]
    if part not in parts and not any(p.startswith(part + " (") for p in parts):          # the same id read again adds nothing, named or not
        parts.append(part)
    _calls.fixed("item-id", "read " + " and ".join(parts))


NAME_LEN = 60          # how much of an item's subject the note of a bare id that closes it shows


def name_read(gid: str, item: dict) -> None:
    """A close that read its item's id from a bare number or #N says which item that was: the note becomes "read N as board#N (<group · the first 60 characters of the title, no leading tag>)", so a
    wrong item is seen at once. Nothing changes when the call read no such id for `gid`."""
    from stackshot.anchors import anchors as _anc  # noqa: PLC0415  — ids.py is read early; the import stays local to it
    try:
        title = _anc.group_title(item)
    except Exception:  # noqa: BLE001  — a note only: a registry read that fails still names the item by its bare subject
        from stackshot.model import title_label as _tl  # noqa: PLC0415
        title = _tl.bare(item.get("subject"))
    parts = [x for x in _calls.unfix("item-id").removeprefix("read ").split(" and ") if x]
    shown = _gh.shown(gid)
    tag = " (" + " ".join(title.split())[:NAME_LEN] + ")"
    parts = [p + tag if p.endswith(" as " + shown) else p for p in parts]
    if parts:
        _calls.fixed("item-id", "read " + " and ".join(parts))


def _norm_id(item_id: str | int, bare: bool = False) -> str:
    """An id as a session writes it → the store's: a store id, c1; board#N and #7 → the issue-numbered item (ghsync.norm);
    board-tmp-<machine>#3 and board-tmp-<machine>-3 → l3, the temporary id of an item created while GitHub was down or the hour's writes were spent; a
    migrated or re-keyed item's old id → its id now (the alias map). `bare=True` (the id a tool call is about: get, confirm, complete, an update, an anchor's items, after, superseded_by) also reads a plain number N
    or #N as board#N and notes what it read ("read N as board#N"); the passes that read ids from stored data keep the default, where a bare number is a bad id."""
    s = str(item_id).strip().lower()
    g = _gh.norm(s)
    if not g and bare and re.fullmatch(r"[0-9]+", s):            # a bare number is the issue number of a board item: board#N (ASCII digits only: int() takes them all)
        g = _gh.norm(f"board#{int(s)}")
        if g:
            _read_note(s, g)
    elif g and bare and s.startswith("#"):          # #N is the same item: say what it was read as, as for a plain number
        _read_note(s, g)
    if not g:
        m = _GID.match(s)
        if not m:
            raise ToolError(f"bad item id {item_id!r} — ids read <board name>#<n> (the old single-board id form still reads; a temporary one {_gh.local_prefix()}#<n>), or <letter><n> for an older item")
        g = f"{m.group(1)}{m.group(2)}"
    return _gh.resolve(g)


def link_gid(key: int | str) -> str:
    """The store id an item link or a `data-for` names (canvas_page.key): a number N is board#N, a `<letter><N>` is that store id itself (s48 on a board whose ids carry the letter); a migrated or re-keyed item's old id gives its id now."""
    return _norm_id(f"{_gh.id_prefix()}#{key}") if isinstance(key, int) else _norm_id(key)


_ITEM_KEY = r"([a-z][0-9]+|[1-9][0-9]*|board-tmp-[a-z0-9-]*[a-z0-9]-[1-9][0-9]*)"
_ITEM_PATH = re.compile(r"items/" + _ITEM_KEY + r"(\.html|/)?")   # /items/<gid>: a lowercase letter and digits,
                                                                 # an issue-numbered item's bare number (/items/<n> is board#N), or a
                                                                 # temporary id's board-tmp-<machine>-<n>


def _item_gid(raw: str) -> str:
    """The id part of an /items/<…> address → the store's id now, "" when it names no item form: a temporary id's address →
    l<n> (another machine's prefix is no item), /items/<n> → g<n>, a migrated or re-keyed item's old id → its id now."""
    g = (_gh.norm(raw) if raw.startswith("board-tmp-") else _gh.norm("board#" + raw) if raw.isdigit() else raw)
    return _gh.resolve(g) if g else ""


# Only an id written as a plain word is read as naming an item (after misfires on items the receiver was not working:
# a test name quoted in a brief, "a close by …", and the token "1 g7@1700000000" in a format example). Not a plain word: an
# id in backticks (inline code or a fenced block), an id inside quotes (" " “ ” ‘ ’, or a '…' pair), an id with something glued
# on (an @, /, _, letter or digit right after it; anything before it but a space or an opening ( [ { < * , ; · — –). Sentence
# punctuation right after it still counts (. , ; : ) ] } ! ? … * · — – and a possessive 's), and so does a markdown link,
# [board#N](…/items/<n>). Reading an id is not handing it over: a message names the receiver in an item's needs only in the hand-over forms of service/agent_names.py
# (_handed_refs); a plain mention elsewhere changes nobody's needs and the reply says so.
_ID_FORM = r"(<B>#[a-z]?\d+|board-tmp-[a-z0-9-]+[#-]\d+|[a-z]\d+)"
_ID_END = r"(?=$|[\s.,;:!?)\]}*…·—–]|['’]s(?!\w))"
_ITEM_REF = _gh.NamedRx(r"(?<![^\s(\[{<*,;·—–])" + _ID_FORM + _ID_END + r"|(?:/items/|[?&]item=(?:[a-z][a-z0-9-]{1,31}/)?)(board-tmp-[a-z0-9-]+-\d+|[a-z]?\d+)" + _ID_END, re.I | re.M, typed=True)      # <B>: board or this board's own name (ghsync.id_word). Read over what a session sends (a message, a pull request's body), not an item's stored text
_QUOTED = re.compile(r"\"[^\"\n]*\"|“[^”\n]*”|‘[^’\n]*’|(?<![\w'’])'(?=\S)(?:[^'\n]|'(?=\w))*?(?<=\S)'(?!\w)")


def _plain_text(text: str) -> str:
    """A message with its code (fenced blocks, inline spans) and quoted spans blanked out (each character but a newline turned
    into \\0, so what stays keeps its place and nothing reads as glued to a space)."""
    blank = lambda m: re.sub(r"[^\n]", "\0", m.group(0))
    return _QUOTED.sub(blank, _CODE_SPAN.sub(blank, _CODE_FENCE.sub(blank, str(text or ""))))


def _link_names(base: str) -> str:
    """The regex for the names a link to this board may carry: its name and its aliases, so a link written before a rename still reads; "" for a board with no name."""
    name = _gh.board_name(base)
    return "(?:" + "|".join(map(re.escape, dict.fromkeys([name, *_gh.id_names()[1:]]))) + ")" if name else ""


def _link_starts(base: str) -> str:
    """The regex for where a link to a board page may start: the board's address `base` ([instance] board_url, the site root, or the old form with the board's name in the path) or, then, the bare origin, with this board's
    name or one of its aliases (a former name) after it when it has one (`https://host`, `https://host/<name>`), which is where the board's links started before and after it had a name (a stored or pasted old-form link still reads). Another board's name
    is not read: its link is not this board's item."""
    origin = re.match(r"[A-Za-z][A-Za-z0-9+.-]*://[^/]+", base)
    names = _link_names(base)
    forms = [re.escape(base)] + ([re.escape(origin.group(0)) + (f"(?:/{names})?" if names else "")] if origin else [])
    return "(?:" + "|".join(forms) + ")"


def item_head(base: str) -> str:
    """The regex for what stands before an item's id in a link to its page, either form: `<base>/items/` (the page, `ghsync.item_link`'s form) or the older `<base>/?item=[<this board's name>/]`."""
    names = _link_names(base)
    return "(?:" + _link_starts(base) + r"(?:/items/|/\?item=" + (f"(?:{names}/)?" if names else "") + "))"


def _item_url(gid: str) -> str:
    """An item's address, the one ghsync.item_link writes: <site root>/<board name>/items/<id>, the id an issue-numbered item's number, a temporary one's board-tmp-<machine>-<n> (ghsync.href_id)."""
    return _gh.item_link(_inst.BOARD_URL, gid)


def notice_link(gid: str) -> str:
    """the link a notice pushed to a session (and its routing-log line) carries to its item: the item's page, as the item
    is shown (board#N → <board_url>/items/<n>, a temporary id → /items/board-tmp-<machine>-<n>, ghsync.href_id through
    _item_url), never the board card's anchor (#task-g-7), which spells the store id. The id the notice names is
    ghsync.shown(gid)."""
    return _item_url(gid) or _gh.item_path(gid)
