"""start.py: the `start` tool: what a member's own chat app reads first in a chat: its role, how to use the board, the member's own rules and what waits on that member.

The answer is one JSON object, so board text and the member's rules arrive as named values beside the sentences the server writes. The member is the signed-in one and no
argument can name another. What waits on them is their Your move list as the home page draws it for them (ui/render_home.py home_pairs), less an item that asks another
member and holds no open step of theirs, so this reads nothing a member could not already read. Their rules are one file, `member-rules/<member name>.md` in the data repo ([paths] repo), written by hand; the board's rulebook ([paths] rules)
is not part of the answer."""
from __future__ import annotations

import json
import logging

from fastmcp.exceptions import ToolError

from stackshot.core import config as _cfg, instance as _inst
from stackshot.core import members as _members
from stackshot.core import store as _store
from stackshot.github import ghsync as _gh
from stackshot.model import consent_step as _consent_step, member_gates as _mgates, steps as _steps, title_label as _tl
from stackshot.service import member_scope as _scope
from stackshot.web import home as _home
from stackshot.web.auth import oauth as _oauth
from stackshot.web.tools.text import load_text, _READS
from stackshot.web.ui.render import Board
from stackshot.web.ui.render_state import due_of, open_ask
from stackshot.core.text import one_line
from stackshot.model.item import meta_of

log = logging.getLogger("stackshot.start")
_T = load_text("start")

ITEMS_MAX = 15          # the waiting items handed over; `total` says how many there are
STEPS_MAX = 3           # the member's open steps of one item
LINE_MAX = 200          # a title, an ask or a step
RULES_MAX = 8000        # the member's rules file
RULES_DIR = "member-rules"
# The sentences of the answer, asked for at load; `{you}` in them is filled per call.
_ROLE, _RULES_NOTE, _NO_RULES, _UNREAD_RULES, _DATA_NOTE, _AGENT_REFUSED, _NO_MEMBER = (
    _T.piece(n) for n in ("ROLE", "RULES_NOTE", "NO_RULES", "UNREAD_RULES", "DATA_NOTE", "AGENT_REFUSED", "NO_MEMBER"))
_HOW = tuple(_T.piece(n) for n in ("SENDER", "ASK_FIRST", "NO_DELETE", "DECISION", "LOOK_FIRST", "VENDOR", "BOARD_RULES"))
_FILE_PAGES = _T.piece("FILE_PAGES")      # said on a board with no agents only
if _cfg.get("board", "agents") is False:
    _HOW += (_FILE_PAGES,)


def _clip(text: object) -> str:
    line = one_line(text)
    return line if len(line) <= LINE_MAX else line[:LINE_MAX - 1] + "…"


def _caller() -> _members.Person:
    """The one member this call is for. Refused: an agent signed in by its key, and any identity that names no declared member (with sign-in off, a board of one is its member's)."""
    who = _oauth._who()
    if who.startswith(_oauth.AGENT_LABEL):
        raise ToolError(_AGENT_REFUSED)
    everyone = _members.members()
    person = _scope.person(who) if who else (everyone[0] if len(everyone) == 1 else None)
    if person is None or not person.declared:
        raise ToolError(_NO_MEMBER)
    return person


def _own_rules(name: str) -> str | None:
    """The text of `member-rules/<name>.md`, cut at RULES_MAX; "" when the member has no file; None, with the reason logged, when something is there and cannot be taken: unreadable,
    not UTF-8, not a file, or resolving outside the folder. A name that is no plain file name has no file."""
    if name.startswith(".") or any(c in name for c in "/\\\0"):
        return ""
    try:
        folder = _cfg.path("paths", "repo") / RULES_DIR
    except KeyError:
        return ""
    path = folder / f"{name}.md"
    try:
        try:
            path.lstat()
        except (FileNotFoundError, NotADirectoryError):
            return ""
        real = path.resolve(strict=True)
        if real.parent != folder.resolve() or not real.is_file():
            raise OSError("it is not a file inside the rules folder")
        with open(real, encoding="utf-8") as f:
            text = f.read(RULES_MAX + 1)
    except (OSError, UnicodeDecodeError, RuntimeError) as e:      # RuntimeError: a link loop
        log.warning("member rules %s could not be read: %s", path, e)
        return None
    return text.strip() if len(text) <= RULES_MAX else text[:RULES_MAX] + f"\n[cut at {RULES_MAX} characters]"


def _item(r: dict, name: str) -> dict:
    """One waiting item as named values. The question is left out when it is another member's pick; the steps are the open ones of this member."""
    m = meta_of(r)
    rows, _at, whose = _steps.member_rows(m)
    mine = [_clip(rows[i]["text"]) for i in _steps.open_order(rows) if whose[i] == name]
    due = due_of(r)
    out = {"id": _gh.shown(r["gid"]), "title": _clip(_tl.bare(r.get("subject"))),
           "ask": _clip(open_ask(r, name)) if _mgates.pick_of(m) in ("", name) else "",
           "your_steps": mine[:STEPS_MAX], "due": due.isoformat() if due else "",
           "url": _gh.item_link(_inst.BOARD_URL.rstrip("/"), r["gid"])}
    return {k: v for k, v in out.items() if v}


def _asks(r: dict, name: str) -> bool:
    """Does the item ask something of this member: what it asks is theirs to answer (the rule the item page draws the answer form by), or the checklist holds an open step of theirs.
    The home list alone is wider: a question with no stored mover is listed under the first member's Your move whoever it names."""
    m = meta_of(r)
    return _mgates.may_answer(m, name) or name in _steps.open_members(m) or _consent_step.asks(m, name)


def _waiting(name: str) -> dict:
    """What waits on the member: how many, and the first ITEMS_MAX as the home page orders them."""
    board = Board(str(_store.STORE), viewer=name, open_only=True)
    # A board of several members draws one member's list only for the viewer it knows; without it the list is every member's, which is nobody's to hand over.
    if len(_members.members()) > 1 and board.viewer != name:
        return {"total": 0, "items": []}
    rows = [r for r, _m in board.home_pairs()[_home.YOUR_MOVE] if _asks(r, name)]
    return {"total": len(rows), "items": [_item(r, name) for r in rows[:ITEMS_MAX]]}


def stackshot_start() -> str:
    me = _caller()
    you = me.name
    rules = _own_rules(you)

    def say(text: str) -> str:
        return text.replace("{you}", you)

    return json.dumps({
        "you": you,
        "board": _gh.board_name(_inst.BOARD_URL),
        "role": say(_ROLE),
        "how_to_use": [say(t) for t in _HOW],
        "your_rules_note": say(_UNREAD_RULES if rules is None else _RULES_NOTE if rules else _NO_RULES),
        "your_rules": rules or None,
        "data_note": say(_DATA_NOTE),
        "waiting_on_you": _waiting(you),
    }, ensure_ascii=False)


def register(mcp) -> None:
    """Adds the tool of this module to `mcp`. Its description takes no LEAD: that one says to call the rules tool first, and this is the call that comes first."""
    mcp.tool(name="start", description=_T.description("start"), output_schema=None, annotations=_READS)(stackshot_start)
