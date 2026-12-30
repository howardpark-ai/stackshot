"""brief.py: the `brief` tool: the board at a glance for a session."""
from __future__ import annotations

import datetime as dt
import json
import re
import time
from typing import Annotated

from fastmcp.exceptions import ToolError
from pydantic import Field

from stackshot.anchors import anchors as _anc
from stackshot.core import config as _cfg, instance as _inst
from stackshot.core import passmemo as _passmemo
from stackshot.github import ghsync as _gh
from stackshot.model import item_project as _ip, model as _model, progress as _progress, steps as _steps
from stackshot.service import item_read as _item_read, item_times as _item_times, member_scope as _scope, telling as _telling
from stackshot.service.items import item_rows, open_items
from stackshot.waits import watchers as _watch
from stackshot.web import render as _rmod, whatschanged as _wc
from stackshot.web.auth import admin as _admin, oauth as _oauth
from stackshot.web.page_debts import _nag
from stackshot.web.tools import get as _get, notes as _notes, text as _wttext
from stackshot.web.tools.text import _lead, load_text, _READS
from stackshot.model.item import is_completed, is_open, meta_of

_T = load_text("brief", {"BOARD_URL": str(_inst.BOARD_URL)})

COMPLETED_MAX = 100      # rows of the completed list: one call never overflows a session's context
REPLY_MAX = 700_000      # the most the reply takes, counted as JSON with non-ASCII escaped (the widest an encoding makes it): an MCP proxy refuses a reply event over 1 MiB (1,048,576 bytes)
_CUT = "shortened for size: get shows this item in full"


def _wire(text: str) -> int:
    return len(json.dumps(text))


def _fit(groups: list[list[str]], room: int) -> int:
    """Shortens item texts in place until all of them together take at most `room`: the groups in the order given, the longest item of a group first. A short item keeps its first line (id, state, title)
    and its project, needs, ask and model lines. Returns how many were shortened."""
    size = sum(_wire(t) for g in groups for t in g)
    cut = 0
    for g in groups:
        for i in sorted(range(len(g)), key=lambda i: -_wire(g[i])):
            if size <= room:
                return cut
            first, *rest = g[i].split("\n")
            short = "\n".join([first, *(x for x in rest if x.startswith(("project: ", "needs: ", "ask: ", "model: "))), _CUT])
            saved = _wire(g[i]) - _wire(short)
            if saved > 0:
                g[i], size, cut = short, size - saved, cut + 1
    return cut


def _since(spec: str, now: float) -> float:
    """The start of the window `completed_since` names: `7d` or `36h` back from now, or a day `YYYY-MM-DD` (its start in the board's time zone). Anything else is refused with the forms."""
    s = (spec or "").strip().lower()
    m = re.fullmatch(r"(\d{1,4})([dh])", s)
    if m:
        return now - int(m.group(1)) * (86400 if m.group(2) == "d" else 3600)
    try:
        return dt.datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=_wttext.ZONE).timestamp()
    except ValueError:
        raise ToolError(f"completed_since {spec!r} is not a window: write 7d, 36h or a day such as 2026-11-23 (the items completed since then)") from None


def _completed_text(spec: str) -> str:
    """The items completed since `spec` (see `_since`), newest first, one line each: id, title, outcome, created, completed, the pull requests recorded as merged for it, the count of its next lines and
    its checklist. At most COMPLETED_MAX rows, and the head line says when the list was cut."""
    now = time.time()
    start = _since(spec, now)
    rows: list[tuple[float | None, str]] = []
    for gid, _p, it in item_rows():
        if not is_completed(it):
            continue
        try:
            if float(it.get("updated") or 0) < start - 3600:      # an item's clock is never earlier than its close: skip it early
                continue
        except (TypeError, ValueError):
            pass
        tm = _item_times.kept(gid)
        done = tm.completed
        if done and done < start:
            continue
        m = meta_of(it)
        steps = _steps.view(m, closed=True)
        prs = sorted(x[len(_progress.MERGED):] for x in _progress.merges(it))
        outcome = _rmod.outcome_word(str(m.get("outcome") or "")) or "closed"
        rows.append((done, f"{_gh.shown(gid)} {_anc.notice_title(it)} · {outcome}"
                     + (f" · created {_get._when(tm.created)}" if tm.created else "") + (f" · completed {_get._when(done)}" if done else " · completed: not worked out yet")
                     + (" · PRs " + ", ".join(prs) if prs else "")
                     + f" · {len([x for x in str(m.get('next') or '').splitlines() if x.strip()])} next lines"
                     + f" · checklist {sum(1 for x in steps if x['status'] == _steps.DONE)}/{len(steps)} done"))
    rows.sort(key=lambda r: (r[0] is None, -(r[0] or 0)))      # those with no closing time yet come last, in the store's order
    unknown = sum(1 for r in rows if r[0] is None)
    head = f"Completed since {_get._when(start)}: {len(rows)}" + (f" (the newest {COMPLETED_MAX} shown, the rest cut; narrow completed_since to see them)" if len(rows) > COMPLETED_MAX else "")
    if unknown:
        head += f" ({unknown} of them have no closing time worked out yet and come last: they may have closed before this window; the server fills them in, ask again)"
    return head + ("\n\n" + "\n".join(r[1] for r in rows[:COMPLETED_MAX]) if rows else "")


_handoff_brief = None      # set by register: the server's own, looked up at each call
_is_parked = None      # set by register: the server's own, looked up at each call


def _world_waits_text() -> str:
    """The brief's "Waiting on the world" (design section 4): the open items whose stored wait is news only the owner relays, one line each (what, ask-by date, chases), the earliest
    ask-by first; then the waits no watcher can end (a stored kind with nothing to watch, and any waiting item nothing wakes: watchers.nothing_wakes). "" when none: a brief never fails over it."""
    rows: list[tuple[str, str]] = []
    stuck: list[str] = []
    unwoken: list[str] = []
    sc = _anc.scope_ctx()
    for gid, _p, it in open_items():
        try:
            m = meta_of(it)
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
        out.append(f"Waiting on the world ({len(rows)}; news only {_model.member_word()} relays, each comes to him as a question on its ask-by day):\n" + "\n".join(r for _d, r in sorted(rows)))
    if stuck:
        out.append(f"Waits no watcher can end ({len(stuck)}: {', '.join(stuck)}): the wait has no date or anchor a watcher reads; give it one (until, after or wait_anchor)."
                   + (f" Nothing at all wakes: {', '.join(unwoken)}." if unwoken else "") + (" The others keep today's mechanisms." if len(stuck) > len(unwoken) else ""))
    return "\n\n".join(out)


_BRIEF_DESC = (
    _T.description("brief")
)


def stackshot_brief(completed_since: Annotated[str, Field(description=_T.param("completed_since"))] = "") -> str:
    if completed_since.strip():
        _oauth._who()
        return _completed_text(completed_since)
    with _passmemo.scope():          # the page registry (anchors.scope_ctx/group_title) is worked out once for the whole brief, not once per open item its "mine" loop formats below
        return _stackshot_brief_body()


def _stackshot_brief_body() -> str:
    who = _oauth._who()
    md = _cfg.path("paths", "markdown")
    head = ""
    if md.exists():
        machines = _admin.is_machine_admin_caller(who)
        if not machines:
            _admin.log_refusal(who, "brief")
        text = _admin.board_md_for(md.read_text(encoding="utf-8"), _admin.is_admin_caller(who), machines)      # the web's board.md for the same person
        if _scope.held_member(who):
            text = _admin.without_session_links(text)
        j = text.find("\n## Your move")          # the head: counts, Machines, Anchor hub, the Task board index; the items follow in full
        head = text[:j].rstrip() if j > 0 else text[:8000]
        # board.md links an item to its card on the same page ([board#N](#task-g-7)), an anchor that spells the store id and
        # leads nowhere outside the board; the brief a session reads links the item's page instead, as a notice does (notice_link)
        head = re.sub(r"\]\(#task-([a-z])-([1-9]\d*)\)", lambda m_: f"]({_telling.notice_link(m_.group(1) + m_.group(2))})", head)
    head = f"Board kind: {_cfg.board_kind()}" + ("\n\n" + head if head else "")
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
    for gid, _p, it in item_rows(open_only=True):
        _ip.read_through(it)
        if is_open(it):
            it["gid"] = gid; (held if _is_parked(it) else mine).append(_get.fmt_timed(it, brief=True))
    tail = "\n\nFull board: " + _inst.BOARD_URL + " · any item by id: the get tool" + _nag(kept=True)
    cut = _fit([held, mine], REPLY_MAX - _wire(head + tail) - 1000)      # the parked ones are shortened first; 1000 covers the lines between
    if cut:
        head += f"\n\n{cut} items below are shortened to keep this reply under the size one call can carry (parked ones first)."
    hold = ("\n\nParked (" + str(len(held)) + "), on the agent side but out of the queue until they wake or are released:\n\n" + "\n\n".join(held)) if held else ""
    return (head + "\n\n---\n" + "All open items in full (" + str(len(mine)) + " active" + (f", {len(held)} parked below" if held else "") + "):\n\n" + ("\n\n".join(mine) if mine else "(none)") + hold
            + tail)


def register(mcp, *, handoff_brief, is_parked) -> None:
    """Adds the tool of this module to `mcp`, and takes the server's callables the bodies use."""
    global _handoff_brief, _is_parked
    _handoff_brief = handoff_brief
    _is_parked = is_parked
    mcp.tool(name="brief", description=_lead(_BRIEF_DESC), output_schema=None, annotations=_READS)(stackshot_brief)      # no output schema: a str return would go out a second time as structuredContent
