"""brief.py: the `brief` tool: the board at a glance for a session."""
from __future__ import annotations

import json
import re

from stackshot.anchors import anchors as _anc
from stackshot.core import config as _cfg, instance as _inst
from stackshot.core import passmemo as _passmemo
from stackshot.core import members as _members
from stackshot.core.store import _item_files
from stackshot.github import ghsync as _gh
from stackshot.model import item_project as _ip, model as _model
from stackshot.service import item_read as _item_read, telling as _telling
from stackshot.service.store import _legacy_hold, _load
from stackshot.waits import watchers as _watch
from stackshot.web import whatschanged as _wc
from stackshot.web.auth import oauth as _oauth
from stackshot.web.page_debts import _nag
from stackshot.web.tools import get as _get, notes as _notes
from stackshot.web.tools.text import _lead, load_text

_T = load_text("brief", {"BOARD_URL": str(_inst.BOARD_URL)})

_handoff_brief = None      # set by register: the server's own, looked up at each call
_is_parked = None      # set by register: the server's own, looked up at each call


def _world_waits_text() -> str:
    """The brief's "Waiting on the world" (design section 4): the open items whose stored wait is news only the owner relays, one line each (what, ask-by date, chases), the earliest
    ask-by first; then the waits no watcher can end (a stored kind with nothing to watch, and any waiting item nothing wakes: watchers.nothing_wakes). "" when none: a brief never fails over it."""
    rows: list[tuple[str, str]] = []
    stuck: list[str] = []
    unwoken: list[str] = []
    sc = _anc.scope_ctx()
    for gid, _p in _item_files():
        try:
            it = _load(gid)
            m = it.get("metadata") or {}
            if it.get("status") != "open":
                continue
            kind = _watch.stored_kind(m)
            if kind == "relay":
                rows.append((_model.clean(_watch.relay_day(m)) or "9999", _watch.world_line(_gh.shown(gid), _anc.group_title(it, sc), m)))
            if _watch.can_end(m):
                continue
            it["gid"] = gid
            nothing = _item_read._model_of(it).state == _model.WAITING and _watch.nothing_wakes(
                m, bool(_item_read._after_open(m)), lambda: _item_read._scoped_anchors(str(m.get("project") or ""), gid), _item_read._old_wait_off())
            if kind or nothing:
                stuck.append(_gh.shown(gid))
            if nothing:
                unwoken.append(_gh.shown(gid))
        except Exception:  # noqa: BLE001
            continue
    out = []
    if rows:
        out.append(f"Waiting on the world ({len(rows)}; news only {_members.first_name()} relays, each comes to him as a question on its ask-by day):\n" + "\n".join(r for _d, r in sorted(rows)))
    if stuck:
        out.append(f"Waits no watcher can end ({len(stuck)}: {', '.join(stuck)}): the wait has no date or anchor a watcher reads; give it one (until, after or wait_anchor)."
                   + (f" Nothing at all wakes: {', '.join(unwoken)}." if unwoken else "") + (" The others keep today's mechanisms." if len(stuck) > len(unwoken) else ""))
    return "\n\n".join(out)


_BRIEF_DESC = (
    _T.description("brief")
)


def stackshot_brief() -> str:
    with _passmemo.scope():          # the page registry (anchors.scope_ctx/group_title) is worked out once for the whole brief, not once per open item its "mine" loop formats below
        return _stackshot_brief_body()


def _stackshot_brief_body() -> str:
    _oauth._who()
    md = _cfg.path("paths", "markdown")
    head = ""
    if md.exists():
        text = md.read_text(encoding="utf-8")
        j = text.find("\n## Your move")          # the head: counts, Machines, Anchor hub, the Task board index; the items follow in full
        head = text[:j].rstrip() if j > 0 else text[:8000]
        # board.md links an item to its card on the same page ([board#N](#task-g-7)), an anchor that spells the store id and
        # leads nowhere outside the board; the brief a session reads links the item's page instead, as a notice does (notice_link)
        head = re.sub(r"\]\(#task-([a-z])-([1-9]\d*)\)", lambda m_: f"]({_telling.notice_link(m_.group(1) + m_.group(2))})", head)
    changed = "\n".join(_wc.lines())                  # step 4b: what changed in the tools in the last 7 days (whatschanged.py, generated from the tools' text snapshot), at the top
    if changed:
        head = changed + ("\n\n" + head if head else "")
    guards = _notes._model_report_line()                    # what the model's write guards would refuse on the items already there, in one line
    if guards:
        head = (head + "\n\n" if head else "") + guards
    world = _world_waits_text()                      # the relay waits, "waiting on the world"
    if world:
        head = (head + "\n\n" if head else "") + world
    handed = _handoff_brief()                        # step 2: the hand-offs not yet taken
    if handed:
        head = (head + "\n\n" if head else "") + handed
    mine, held = [], []
    for gid, p in _item_files():
        with open(p, encoding="utf-8") as f:
            it = json.load(f)
        _legacy_hold(it); _ip.read_through(it)
        if it.get("status") == "open":
            it["gid"] = gid; (held if _is_parked(it) else mine).append(_get._fmt(it, brief=True))
    hold = ("\n\nParked (" + str(len(held)) + "), on the agent side but out of the queue until they wake or are released:\n\n" + "\n\n".join(held)) if held else ""
    return (head + "\n\n---\n" + "All open items in full (" + str(len(mine)) + " active" + (f", {len(held)} parked below" if held else "") + "):\n\n" + ("\n\n".join(mine) if mine else "(none)") + hold
            + "\n\nFull board: " + _inst.BOARD_URL + " · any item by id: the get tool") + _nag()


def register(mcp, *, handoff_brief, is_parked) -> None:
    """Adds the tool of this module to `mcp`, and takes the server's callables the bodies use."""
    global _handoff_brief, _is_parked
    _handoff_brief = handoff_brief
    _is_parked = is_parked
    mcp.tool(name="brief", description=_lead(_BRIEF_DESC))(stackshot_brief)
