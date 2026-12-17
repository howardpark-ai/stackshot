"""hand_idle.py: an item on an agent that has sat an hour with nothing the audit could verify goes to a free builder, and the project's -main agent is told; the owner never is.

Part of the rule that no item an agent moves goes more than an hour without an update (audit/hourly.py is the line side). The hourly audit marks an item `idle, nothing verified` (kind `audit_idle`);
this module reads that mark and decides which items are handed on. It decides and the server writes (`audit_ticks._hand_idle_tick`): the move is the minute pass's own write
(service/handoff.py `handoff_exec` → `handoff_write_move`, the path of the audit's orphan hand-over), so the new mover is told by the hand-off notice and the hand-off audit then clocks it like any other. On by default
(`[audit] hand_idle`).

  enabled()                                     `[audit] hand_idle`, on unless a TOML false
  due(items, gid, now, front, same, anchored, slept)   {"mover", "project", "line_at", "told_none", "started"} (and "sleeper" for a started item of a sleeping mover) when the item is to be handed on now, else None
  due_all(items, now, front, same, anchored, slept)                    [(gid, row)] of every such item, in id order; reads only
  busy_movers(items, now)                       the movers of the open items that are on an agent (a builder among them is not free)
  pick_free(candidates, busy, status, dead, same, frm)   the first candidate that is free, "" when none is
  mark_handed / mark_none                       the record `metadata.hand_idle` ({"handed_at", "from", "to", "none_at", "mover_told_at"}) that keeps the limits
  handed_recently / none_told_recently          the 24-hour limits
  mover_due / mover_first / mark_mover_told / idle_hours   the hourly tell of the mover of an item no builder was free to take (`MOVER_EVERY`), and which of its tells is the first of a stretch (`MOVER_STRETCH`)
  skips(items, now, front, queue, same)         [(gid, gate)] of the items with an idle line that the hand-over leaves alone and the `GATE_*` text of the gate that did it (the mover tell tick logs each once an hour)
  tell_enabled / tell_due / tell_all             the idle mover's tell (`[audit] mover_tell`, on by default), its own tick that runs whether or not `hand_idle` is on: the same clock, no builder asked for, no item moved (`audit_ticks._mover_tell_tick`)

An item is handed on when all of these hold:

  - the newest audit line on it is `idle, nothing verified` (`hourly.idle_marked`: kind `audit_idle` alone; a line that could not tell, kind `audit_unknown`, because a running subagent of the mover is tied to no item or the subagents could not be read, is no idle mark and the item stays), and not older than `FRESH` (the pass writes one at least every 6 hours while the item is on an agent and silent; an older
    line means the hourly pass is off or the item was off the agent since), and nothing has moved the item since that line (`silence.clock` is not later than it: a step done, a state change, the
    mover's own write, an event on an anchor, the owner's answer all count), and it has had no activity for a full hour (`hourly.HOUR`): the first audit line is owed after 45 minutes (`hourly.EVERY`), so an idle line can be younger than an hour of silence, and the item waits for the hour before it is handed on;
  - it is open and on an agent as the board shows it, not held, and its hand-off, if it has one, was taken (an untaken hand-off is the hand-off audit's);
  - if its mover is a front agent, no step of the owner's or of that agent's own is open on it (`_front_step_open`): such an item is left where it is by THIS pass: an open step of the owner's is his work and stays, and an open step of the agent's own is the front hand-on's (audit/front_handon.py: a free background agent takes it, or the pick-up, audit/front_pickup.py, starts the agent's turn). An item a front agent moves with no open step of either (the owner has answered and nothing is left to do) is idle like any other and goes to the project's builder;
  - its mover has NOT STARTED it (`started_reason`, the balancer's own reading: a taken hand-off, a step of the mover with status in progress or done, a step marked done, a running subagent, an anchor, a pull request event). A mover that carries many items and works
    one at a time looks idle on the ones it began, and a builder that knows nothing of them would only hand them back: a started item stays with its mover and gets the hourly mover tell below (the tell's one History line says the mover has started it). One bounded exception: a mover that is ASLEEP (`slept`, the audit's sleep mark) was told once since its sleep began (`told_since`) and that tell is `SLEEPER_BOUND` (2 hours) old, so the tell did not wake it: the item is then handed on like an unstarted one (`sleeper_told_long`; the History line says the mover was asleep and told and the item went on after the bound). An awake mover's started item is handed on only by the busy rule below;
  - THE BUSY RULE (`busy_started`): a started item whose mover is awake stays unless it is RED on the board's label (`last_activity.red`: the same record and the same band as the red pill, strictly over an hour) and the mover is mid-turn on other work (`busy_on`: the agent-state snapshot says busy) with no step status in progress that is fresh (`silence.subagent_running`: a subagent is running on it), and it is no front agent's. It then goes to a free builder like any other (`pick_free`; with none free nothing is written, the mover tell goes on), and its note is `busy_why` (why, the last timeline line, the branch, the pull request or none). At most `BUSY_MAX_PER_TICK` (2) of these per pass, inside `MAX_PER_TICK`. The line the rule reads is the hourly audit's, which now leaves an untied running subagent out of the rule only for `hourly.UNTIED_S` (2 hours) of the item's quiet time.
  - it was not handed on by this pass in the last 24 hours (`DAY`). An item handed on once and idle again after that may be handed again.

A builder is free when it is not the mover of any open item that is on an agent (an item it is to take counts: an untaken hand-off names it as mover) and the fleet's last agent-state push says
it is idle (`status(who) == "idle"`: audit/agent_state.py, fresh, naming the builder, its state read; a builder that is busy, missing from the push, not read, or whose push is stale or absent is UNKNOWN or busy, and is not free: the server cannot see a pane
on another box, so no word is not "idle"). A name that is known to have no pane (`dead`) or whose status cannot be read is not free. The candidates are the item's project's
background agents, best first, and no other project's (a project's work is built, reviewed and released by its own builder, so a builder of an unrelated project is never a candidate, however idle). With none free, a project with no background agent of its own included, nothing is handed on and -main is told that none was, once per
item per 24 hours, and the item's MOVER is told as well (the owner's pick): the item stays on agent and the mover gets one message that it holds an item with no activity, again every hour (`MOVER_EVERY`) for as long as the item stays idle, so it
ends when the mover works on the item (its clock moves) or hands it back; the owner is never told. That tell does not depend on this pass: `[audit] mover_tell` runs it as its own tick (`tell_all`), so a project that
turned `hand_idle` off (one lead per project) still tells an idle mover every hour, and never hands the item to anyone; an item that reads waiting or is queued behind another of its mover's is not told of. At most `MAX_PER_TICK` items are handed on in one pass.

THE BALANCER (`[audit] balance`, on by default; `audit_ticks._balance_tick`, its own minute tick ahead of the hand-off tick). The same module decides, the server writes. An item that is NOT STARTED (an untaken hand-off to a
builder) or QUEUED BEHIND its mover's other item and has waited `[audit] balance_minutes` (default 10) goes to the builder of its OWN PROJECT with the FEWEST open items; the former mover is told to disregard it.

  balance_enabled() / balance_minutes()         `[audit] balance` (on unless a TOML false) and `[audit] balance_minutes` (default 10, floor 1), both read at use
  balance_queue(items, now, window, front)      the queue rule (model/queued.py) read over the balancer's own window, whatever `[model] queued_behind` says: {queued item: the item it waits behind}
  balance_due(items, gid, now, minutes, front, behind, same, anchored, builder)    the row of an item to move now, else None
  balance_all(...)                              [(gid, row)] in id order; reads only
  load_counts / load_of / shift                 open items per builder (`busy_movers`, names merged with `same`), updated as the pass moves items
  pick_least(...) / balance_ok(kind, to, frm)   the least-loaded builder, and whether moving to it is an improvement
  mark_balanced / mark_balance_none / mark_balance_capped    the record `metadata.balance` ({"at", "from", "to", "count"} and `none_at` / `capped_at`), apart from `metadata.hand_idle`

An item is moved when all of these hold:

  - it is open, on an agent as the board shows it (`silence.reading`), not held, and its mover is a BUILDER (`builder(name)`: a background agent whose mandate says build, maintain, merge or engineer; a reviewer's or any other
    session's item is never balanced) and no front agent;
  - it waited the whole time: its hand-off (when its latest one names the mover) was delivered, else made, at least `balance_minutes` ago, and `silence.clock` is that old too;
  - it is NOT STARTED (an untaken hand-off to a session, `handoff.awaiting_session`) or QUEUED (`balance_queue`: the mover has another item in hand with activity inside the window and this one has none);
  - CONGESTED (a third kind, `balance_look`): the mover holds `CONGESTED_HELD` (2) or more STARTED items (`held_started`) and this one is untouched, not started and with no activity for `CONGESTED_MIN` (15) minutes; it goes to a
    FREE builder (`pick_free_why`: no open item, a pane, agent state idle), oldest first, and only when the mover's agent state is readable (busy or idle; an unreadable state is unknown, never idle). The History line names the
    started items held and why and the builders skipped and why (`congested_why`);
  - the mover has NOT STARTED it: no `taken_at` (in the latest hand-off to it, nor in `handoff_history`), no step status in progress or done and no step marked done on a step that opens with the mover's name, no subagent running (`silence.subagent_running`), no anchor scoped to it, and
    no pull request event (a CI result, review, comment, merge or commit) as its last activity;
  - it was not moved by the idle hand-over (`metadata.hand_idle`) nor by the balancer in the last 24 hours and has been moved fewer than `BALANCE_LIFETIME` (2) times; one at the lifetime cap is left to the ladders, and -main is told once (`capped_at`).

Which builder: the candidates are the builders only (`audit_ticks._balance_builders`: the item's own project's background agents whose mandate says build, maintain, merge or engineer, and no other project's) less any whose pane
is known dead, the item's own mover, every name in the hand-off record's `tried` and any front agent; the pick is the one with the fewest open items (a busy pane only breaks a tie: an idle one first; then the candidates' order).
The move must improve the spread, the mover's count including the item: an untaken hand-off moves when `to == 0 or to + 1 < from` (a lone item goes to an empty builder; a swap does not happen), a queued item only when
`to + 1 < from`. At most `BALANCE_MAX_PER_TICK` (3) items are moved in a pass. With NO eligible candidate (no live builder) the item stays, one History line says so and -main is told once per item per 24 hours (`none_at`; the pass looks again every minute, so a builder that comes back is used at once and its move ends the note) and ONLY when the role map holds another builder than the mover, which is dead or gone (`balance_others`): with no
other builder, or a pick that is no improvement, it is silent (a log line only). A project whose only builder is the mover therefore keeps its item, however idle another project's builders are.

Pure: no server import, no file, no clock read. Stdlib plus the repo's modules."""
from __future__ import annotations

from typing import Any, Callable, Iterable

from stackshot.audit import audit_checks as _ac
from stackshot.audit import hourly as _hourly
from stackshot.audit import silence as _silence
from stackshot.core import config as _cfg
from stackshot.model import last_activity as _la
from stackshot.model import queued as _queued
from stackshot.model import steps as _steps
from stackshot.model import timeline as _timeline
from stackshot.model import work as _work
from stackshot.core import members as _members
from stackshot.waits import handoff as _ho
from stackshot.waits import waiting as _wt

KEY = "hand_idle"
DAY = 24 * 3600.0                 # an item is handed on by this pass once in this long; -main is told that no builder was free once in this long
MAX_PER_TICK = 3                  # items handed on in one pass of the ten-minute tick
BUSY_MAX_PER_TICK = 2             # …of which at most this many are started items taken from a busy mover (`busy_started`)
FRESH = _hourly.SLOW_EVERY + 900.0      # an idle line older than this is no news (see the module doc)
BALANCE_KEY = "balance"
BALANCE_MAX_PER_TICK = 3          # items the balancer moves in one pass
BALANCE_LIFETIME = 2              # moves of one item by the balancer, ever: after that the existing ladders have it
CONGESTED_HELD = 2                # a mover with this many STARTED items hands its untouched one on (the congested rule of the balancer)
CONGESTED_MIN = 15.0              # minutes without activity that make an item of such a mover untouched
PR_KINDS = _la.PR_VERIFIED      # the kinds of `last_activity` that are an event on a tied pull request: a build is in flight (a FAIL verdict is none)
MOVER_EVERY = _hourly.HOUR - 300.0      # an idle item that no builder was free to take tells its mover again after this long (an hour less the ten-minute tick's slack, so the tell lands once an hour, not every second hour)
SLEEPER_BOUND = 2 * _hourly.HOUR      # a started item whose mover sleeps and was told since it fell asleep goes on to a free builder once that tell is this old
MOVER_STRETCH = 2 * _hourly.HOUR       # a gap of more than this between two tells of the mover is a new idle stretch: its first tell gets a History line, the repeats none
WHY = "no activity for an hour, nothing verified"      # the reason the History line and the new mover's notice carry


def enabled() -> bool:
    """`[audit] hand_idle` (default true): a TOML false (or any value that is not a TOML true) switches the pass off. Read at use, so a reload turns it on or off."""
    return _cfg.audit_hand_idle()


def _record(meta: dict[str, Any] | None) -> dict[str, Any]:
    r = (meta or {}).get(KEY)
    return r if isinstance(r, dict) else {}


def _within(stamp: Any, now: float) -> bool:
    """Is `stamp` a time in the past that is less than `DAY` ago? A torn value (not a number, a bool, one dated ahead of now) is no stamp, so it blocks nothing."""
    return isinstance(stamp, (int, float)) and not isinstance(stamp, bool) and 0 <= now - stamp < DAY


def handed_recently(meta: dict[str, Any] | None, now: float) -> bool:
    return _within(_record(meta).get("handed_at"), now)


def none_told_recently(meta: dict[str, Any] | None, now: float) -> bool:
    return _within(_record(meta).get("none_at"), now)


def mark_handed(meta: dict[str, Any], now: float, frm: str, to: str) -> None:
    """The item was handed on now (`from` is who had it). The day's note that no builder was free is over."""
    meta[KEY] = {"handed_at": now, "from": str(frm or "")[:80], "to": str(to or "")[:80]}


def mark_none(meta: dict[str, Any], now: float) -> None:
    """No builder was free for the item now and -main was told; the last hand-over and the last tell of the mover are kept."""
    meta[KEY] = {**{k: v for k, v in _record(meta).items() if k in ("handed_at", "from", "to", "mover_told_at")}, "none_at": now}


def mover_due(meta: dict[str, Any] | None, now: float) -> bool:
    """Is the mover of an idle item with no builder free to be told now? Yes when it was never told, or `MOVER_EVERY` ago or longer. A torn stamp (not a number, a bool, one dated ahead of now) counts as never."""
    at = _record(meta).get("mover_told_at")
    return not (isinstance(at, (int, float)) and not isinstance(at, bool) and 0 <= now - at < MOVER_EVERY)


ASLEEP = "asleep"      # what the audit's `dead` test says of a builder whose session is asleep


def told_since(meta: dict[str, Any] | None, since: float, now: float) -> bool:
    """Was the mover last told at or after `since` (the time its present sleep began)? A sleeper reads nothing until it is woken, so one tell per sleep is all it gets; a torn stamp (not a number, a bool, one dated ahead of now) counts as never."""
    at = _record(meta).get("mover_told_at")
    return isinstance(at, (int, float)) and not isinstance(at, bool) and since <= at <= now


def mover_first(meta: dict[str, Any] | None, now: float) -> bool:
    """Is the tell due now the first of an idle stretch (no tell yet, or the last one more than `MOVER_STRETCH` ago)? Only that one gets a History line."""
    at = _record(meta).get("mover_told_at")
    return not (isinstance(at, (int, float)) and not isinstance(at, bool) and 0 <= now - at <= MOVER_STRETCH)


def idle_hours(since: float, now: float) -> int:
    """Whole hours an item has been without activity, never under 1: what the mover's message says (it never says more than there was)."""
    return max(1, int((now - since) // _hourly.HOUR))


def mark_mover_told(meta: dict[str, Any], now: float) -> None:
    """The mover was told now that it holds an idle item no builder was free to take; the rest of the record is kept."""
    meta[KEY] = {**_record(meta), "mover_told_at": now}


def _front_step_open(meta: dict[str, Any], mover: str, same: Callable[[Any, Any], bool] | None = None) -> bool:
    """Is a step of the owner's (one that names nobody counts) or of `mover` itself open on the item? A step of a third session is not."""
    try:
        return any(s["status"] == _steps.OPEN and (_steps.is_his(s["text"]) or (same or _same_name)(_steps.opener(s["text"]), mover)) for s in _steps.view(meta))
    except Exception:  # noqa: BLE001
        return True      # a record that cannot be read leaves the item where it is


def _same_name(a: Any, b: Any) -> bool:
    return str(a).casefold() == str(b).casefold()


GATE_AGENT = "not on an agent as the board shows it (held, waiting, queued behind another item or on someone else's move)"
GATE_PARKED = "parked"
GATE_UNTAKEN = "its hand-off was not taken yet (the hand-off audit's)"
GATE_FRONT = "front agent with its own step open"      # also an open step of the owner's
GATE_STALE = "the idle line is old, or something moved the item after it"
GATE_HOUR = "under a full hour without activity"


def _idle_look(items: dict[str, dict[str, Any]], gid: str, now: float, front: Callable[[Any, str], bool] | None, behind: str = "",
               same: Callable[[Any, Any], bool] = _same_name, anchored: Callable[[str, dict[str, Any]], bool] | None = None,
               front_tell: bool = False) -> tuple[dict[str, Any] | None, str]:
    """(the row, "") of the open item `gid` when it is on an agent and idle past the hour (every condition of `due` but the 24-hour limit on handing it on); else (None, the gate that left it alone: a `GATE_*` text, "" when its newest audit line is no idle line, which is no skip to name). `behind` is the item this one is queued behind, if any.
    The row's `started` is why the mover is taken to have STARTED the item (`started_reason`, as the balancer reads it: `same` merges names, `anchored(gid, item)` says whether an anchor is scoped to it), "" when it has not. With `front_tell` (the mover's tell, not the hand-over) a front agent's item with a step of the owner's or of its own open passes this gate and the row says `front_open` True: it is never handed on, only its mover is told."""
    item = items.get(gid) or {}
    if item.get("status") != "open":
        return None, ""
    it, meta, after_open, mover = _ac._item_view(items, gid)
    if not _hourly.idle_marked(meta, now):
        return None, ""
    if _silence.reading(it, mover, after_open, now, behind) != "agent":
        return None, GATE_AGENT      # not on an agent as the board shows it (a hold, a stored wait, a queue behind another item, the owner's or an outsider's move), or a record the board cannot read
    if _wt.is_parked(it):
        return None, GATE_PARKED
    if _ho.awaiting_session(it):
        return None, GATE_UNTAKEN      # an untaken hand-off is the hand-off audit's, front agent or not
    project = str(meta.get("project") or "")
    front_open = False
    if front is not None and front(mover, project) and _front_step_open(meta, mover, same):
        if not front_tell:
            return None, GATE_FRONT      # a front agent's item is left where it is while a step of the owner's or of that agent's own is open; one with no such step (an answered item, say) is idle like any other
        front_open = True
    line = _hourly.last_line(meta, now)
    if line is None or now - line["at"] > FRESH or _silence.clock(it, mover) > line["at"]:
        return None, GATE_STALE      # an old line, or something moved the item after the line was written
    if now - _silence.clock(it, mover) < _hourly.HOUR:
        return None, GATE_HOUR      # the first audit line is owed after 45 minutes, inside the hour: an item is acted on only after a full hour without activity, as it was when the first line itself waited for the hour
    return {"mover": mover, "project": project, "line_at": line["at"], "told_none": none_told_recently(meta, now), "since": _silence.clock(it, mover),
            "started": started_reason(it, mover, now, same, (lambda x: anchored(gid, x)) if anchored is not None else None),
            "mover_due": mover_due(meta, now), "mover_first": mover_first(meta, now), "front_open": front_open}, ""


def _idle_row(items: dict[str, dict[str, Any]], gid: str, now: float, front: Callable[[Any, str], bool] | None, behind: str = "",
              same: Callable[[Any, Any], bool] = _same_name, anchored: Callable[[str, dict[str, Any]], bool] | None = None) -> dict[str, Any] | None:
    """The row of `_idle_look` alone: the open item `gid` when it is on an agent and idle past the hour, else None."""
    return _idle_look(items, gid, now, front, behind, same, anchored)[0]


def skips(items: dict[str, dict[str, Any]], now: float, front: Callable[[Any, str], bool] | None = None, queue: dict[str, str] | None = None,
          same: Callable[[Any, Any], bool] = _same_name, front_tell: bool = False) -> list[tuple[str, str]]:
    """[(gid, gate)] of every open item whose newest audit line is `idle, nothing verified` and that the hand-over leaves alone, with the `GATE_*` text of the gate that did it, in id order; reads only. An item that cannot be read is left out."""
    out: list[tuple[str, str]] = []
    for gid in sorted(items, key=_ac._num):
        if items[gid].get("status") != "open":
            continue
        try:
            row, gate = _idle_look(items, gid, now, front, (queue or {}).get(gid, ""), same, front_tell=front_tell)
        except Exception:  # noqa: BLE001
            continue
        if row is None and gate:
            out.append((gid, gate))
    return out


def _running_on(item: dict[str, Any], now: float) -> bool:
    """Is a build subagent running on this item by its own step statuses (`silence.subagent_running`)? Such an item is never taken from its mover."""
    return _silence.subagent_running(item, now)


def busy_started(item: dict[str, Any], mover: str, now: float, front: Callable[[Any, str], bool] | None, project: str, busy_on: Callable[[str], bool] | None) -> bool:
    """Is a STARTED item to be taken from a mover that is mid-turn on other work? The item is RED on the board's label (`last_activity.red`, the very reading that paints it), no subagent is running on it (`_running_on`), its mover is no front
    agent and `busy_on(mover)` says it is mid-turn. The rest of `due` (the idle line, the full hour, the 24-hour marker) has held already. A `busy_on` that raises, or none, is no."""
    if busy_on is None or not _la.red(item, now) or _running_on(item, now):
        return False
    try:
        if front is not None and front(mover, project):
            return False
        return bool(busy_on(mover))
    except Exception:  # noqa: BLE001
        return False


def busy_why(item: dict[str, Any], was: str, prs: list[str], branch: str) -> str:
    """The hand-over note of an item taken from a busy mover (the History line, the hand-off record and the new mover's notice): why, the last line of the item's timeline, the branch ("not recorded" when the item and its anchors name none) and the pull request ("none")."""
    tl = _timeline.entries((item or {}).get("metadata"))
    last = tl[-1]["text"] if tl else "none"
    last = last if len(last) <= 100 else last[:99] + "…"
    return f'no activity for over an hour while {was} is mid-turn on other work (last line: "{last}"; branch: {branch or "not recorded"}; PR: {", ".join(prs) or "none"})'


def sleeper_told_long(meta: dict[str, Any] | None, since: float, now: float) -> bool:
    """Was the mover of a started item told since its present sleep began (`since`, 0.0 when it is awake) and `SLEEPER_BOUND` ago or longer? Then the tell did not wake it and the item is handed on. A torn stamp counts as never."""
    if not since or not told_since(meta, since, now):
        return False
    return now - _record(meta)["mover_told_at"] >= SLEEPER_BOUND


def due(items: dict[str, dict[str, Any]], gid: str, now: float, front: Callable[[Any, str], bool] | None = None,
        same: Callable[[Any, Any], bool] = _same_name, anchored: Callable[[str, dict[str, Any]], bool] | None = None,
        slept: Callable[[str], float] | None = None, busy_on: Callable[[str], bool] | None = None) -> dict[str, Any] | None:
    """The row of the open item `gid` when it is to be handed on now (see the module doc), else None. `front(name, project)` says who is a front agent (None reads none as front). An item its mover STARTED stays with the mover,
    who is told by the hourly tell (`tell_due`), unless the mover is asleep and was told since its sleep began `SLEEPER_BOUND` ago or longer: `slept(mover)` is the second its sleep began (0.0 awake; None reads none as asleep), and the row then
    carries `sleeper` True. `busy_on(mover)` says whether the mover is mid-turn on other work (the agent-state snapshot's "busy"; None reads no mover as busy): a started item that is RED on the board's label (`last_activity.red`) and whose
    mover is so busy is due too (`busy_started`), and the row carries `busy` True."""
    row = _idle_row(items, gid, now, front, "", same, anchored)
    meta = (items.get(gid) or {}).get("metadata")
    if row is None or handed_recently(meta, now):
        return None
    if row["started"]:
        if slept is not None and sleeper_told_long(meta, slept(row["mover"]), now):
            return {**row, "sleeper": True}
        if busy_started(_ac._item_view(items, gid)[0], row["mover"], now, front, row["project"], busy_on):
            return {**row, "busy": True}
        return None
    return row


def due_all(items: dict[str, dict[str, Any]], now: float, front: Callable[[Any, str], bool] | None = None,
            same: Callable[[Any, Any], bool] = _same_name, anchored: Callable[[str, dict[str, Any]], bool] | None = None,
            slept: Callable[[str], float] | None = None, busy_on: Callable[[str], bool] | None = None) -> list[tuple[str, dict[str, Any]]]:
    """[(gid, row)] of every item that is to be handed on now, in id order; reads only. An item that cannot be read is left out."""
    out: list[tuple[str, dict[str, Any]]] = []
    for gid in sorted(items, key=_ac._num):
        if items[gid].get("status") != "open":
            continue
        try:
            row = due(items, gid, now, front, same, anchored, slept, busy_on)
        except Exception:  # noqa: BLE001
            continue
        if row is not None:
            out.append((gid, row))
    return out


def tell_enabled() -> bool:
    """`[audit] mover_tell` (default true): a TOML false (or any value that is not a TOML true) switches the idle mover's tell off. Read at use."""
    return _cfg.audit_mover_tell()


def tell_due(items: dict[str, dict[str, Any]], gid: str, now: float, front: Callable[[Any, str], bool] | None = None, behind: str = "",
             same: Callable[[Any, Any], bool] = _same_name, anchored: Callable[[str, dict[str, Any]], bool] | None = None) -> dict[str, Any] | None:
    """The row of the open item `gid` whose mover is to be told now that the item has had no update for over an hour (the item is on an agent, not waiting and not queued behind another, its newest audit line says idle,
    nothing verified, nothing has moved it since, and the mover was not told within `MOVER_EVERY`), else None. A front agent's item with a step of the owner's or of its own open counts too (the row's `front_open`): the hand-over leaves it where it is, the tell does not. The owner is never told. The item is not handed to anyone."""
    row = _idle_look(items, gid, now, front, behind, same, anchored, front_tell=True)[0]
    if row is None or not row["mover_due"] or _members.is_member(row["mover"]):
        return None
    return row


def tell_covers(items: dict[str, dict[str, Any]], gid: str, now: float, front: Callable[[Any, str], bool] | None = None, behind: str = "",
                same: Callable[[Any, Any], bool] = _same_name, anchored: Callable[[str, dict[str, Any]], bool] | None = None) -> bool:
    """Does the idle mover's tell speak for the front agent's item `gid` (the tell is on, the item has a step of the owner's or of its agent's own open, and it is otherwise one the tell tells of, whatever its clock says now)? Then no other
    nudge of the same agent is owed for it: the busy-stretch tell leaves it alone. A non-front item, or one the tell does not reach, is never covered."""
    if not tell_enabled():
        return False
    row = _idle_look(items, gid, now, front, behind, same, anchored, front_tell=True)[0]
    return row is not None and row["front_open"] and not _members.is_member(row["mover"])


def tell_all(items: dict[str, dict[str, Any]], now: float, front: Callable[[Any, str], bool] | None = None, queue: dict[str, str] | None = None,
             same: Callable[[Any, Any], bool] = _same_name, anchored: Callable[[str, dict[str, Any]], bool] | None = None) -> list[tuple[str, dict[str, Any]]]:
    """[(gid, row)] of every item whose mover is to be told now, in id order; reads only. `queue` is `silence.queued`. An item that cannot be read is left out."""
    out: list[tuple[str, dict[str, Any]]] = []
    for gid in sorted(items, key=_ac._num):
        if items[gid].get("status") != "open":
            continue
        try:
            row = tell_due(items, gid, now, front, (queue or {}).get(gid, ""), same, anchored)
        except Exception:  # noqa: BLE001
            continue
        if row is not None:
            out.append((gid, row))
    return out


def busy_movers(items: dict[str, dict[str, Any]], now: float) -> list[str]:
    """The movers of the open items that are on an agent as the board shows them (a hold and a stored wait are not), whatever else is true of them. An item that cannot be read is left out."""
    out: list[str] = []
    for gid in items:
        if items[gid].get("status") != "open":
            continue
        try:
            it, _meta, after_open, mover = _ac._item_view(items, gid)
            if mover and _silence.reading(it, mover, after_open, now) and not _wt.is_parked(it):
                out.append(mover)
        except Exception:  # noqa: BLE001
            continue
    return out


def pick_free(candidates: list[str], busy: list[str], status: Callable[[str], str], dead: Callable[[str], str], same: Callable[[Any, Any], bool], frm: str = "") -> str:
    """The first of `candidates` that is free (see the module doc), "" when none is. `status(who)` → the agent-state snapshot's word for it ("idle" or "busy"; "" when the snapshot cannot say: stale, absent, the agent missing from it, its state not read or unknown); only "idle" is free; `dead(who)` → why the name has no
    pane ("" when it may have one); one that raises leaves the name out. `frm` (the item's present mover) is never picked."""
    for c in candidates:
        if not c or (frm and same(c, frm)) or any(same(c, m) for m in busy):
            continue
        try:
            if status(c) != "idle" or dead(c):
                continue
        except Exception:  # noqa: BLE001
            continue
        return c
    return ""


# ---------------------------------------------------------------------------------------------------------------- the balancer
def balance_enabled() -> bool:
    """`[audit] balance`, on unless a TOML false. Read at use."""
    return _cfg.audit_balance()


def balance_minutes() -> float:
    """`[audit] balance_minutes`: 10 by default, never under 1. Read at use."""
    return _cfg.audit_balance_minutes()


def _brec(meta: dict[str, Any] | None) -> dict[str, Any]:
    r = (meta or {}).get(BALANCE_KEY)
    return r if isinstance(r, dict) else {}


def _num(v: Any) -> float:
    """A stamp as a number, 0.0 for one that is not (a bool, text, nothing): a torn value is no signal."""
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else 0.0


def balance_count(meta: dict[str, Any] | None) -> int:
    """How often the balancer moved the item (a torn count reads as 0)."""
    c = _brec(meta).get("count")
    return c if isinstance(c, int) and not isinstance(c, bool) and c > 0 else 0


def balanced_recently(meta: dict[str, Any] | None, now: float) -> bool:
    return _within(_brec(meta).get("at"), now)


def balance_none_told_recently(meta: dict[str, Any] | None, now: float) -> bool:
    return _within(_brec(meta).get("none_at"), now)


def balance_capped_told(meta: dict[str, Any] | None) -> bool:
    return _num(_brec(meta).get("capped_at")) > 0


def mark_balanced(meta: dict[str, Any], now: float, frm: str, to: str) -> None:
    """The item was moved by the balancer now: `count` goes up by one; the day's notes that no builder was found are over. Written in the save of the move itself, before anything is sent."""
    meta[BALANCE_KEY] = {"at": now, "from": str(frm or "")[:80], "to": str(to or "")[:80], "count": balance_count(meta) + 1}


def _kept(meta: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in _brec(meta).items() if k in ("at", "from", "to", "count", "capped_at")}


def mark_balance_none(meta: dict[str, Any], now: float) -> None:
    """No builder could take the item now and -main was told; the last move is kept."""
    meta[BALANCE_KEY] = {**_kept(meta), "none_at": now}


def mark_balance_capped(meta: dict[str, Any], now: float) -> None:
    """The item is at its lifetime cap, left to the ladders, and -main was told once."""
    meta[BALANCE_KEY] = {**_kept(meta), "capped_at": now}


def handoff_made_at(item: dict[str, Any], mover: str, same: Callable[[Any, Any], bool]) -> float:
    """When the item's latest hand-off to `mover` was made (`at` of the open record when it names the mover, else of the newest record of `handoff_history` that does), 0.0 when none was. A later hand-off to the
    mover starts the item over: what the mover did before it (a step, an earlier taken hand-off) is no start of this one."""
    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    best = 0.0
    r = _ho.record_of(item)
    if r and same(r.get("to"), mover):
        best = _num(r.get("at"))
    hist = meta.get(_ho.HISTORY)
    for h in (hist if isinstance(hist, list) else []):
        if isinstance(h, dict) and same(h.get("to"), mover):
            best = max(best, _num(h.get("at")))
    return best


def untaken_to(item: dict[str, Any], mover: str, same: Callable[[Any, Any], bool]) -> bool:
    """Is the item's latest hand-off a record to the session `mover` that nobody has taken? Unlike `handoff.awaiting_session` a record made without a clock (`no_clock`, the server's own hand-over) counts: that flag is about the
    retake timer, not about whether the mover took the item. A hand-off to the owner never counts."""
    r = _ho.record_of(item)
    return bool(r and _ho.pending(item) and not _members.is_member(r.get("to")) and same(r.get("to"), mover))


def started_reason(item: dict[str, Any], mover: str, now: float, same: Callable[[Any, Any], bool], anchored: Callable[[dict[str, Any]], bool] | None = None) -> str:
    """Why the mover is taken to have STARTED the item ("" when it has not): the hand-off was taken, a step opening with the mover's name has a status in progress or done or is marked done, a subagent is running on it,
    an anchor is scoped to it, or a pull request event is its last activity. Such an item is never taken from its mover. What the mover did BEFORE the item's latest hand-off to it (`handoff_made_at`) is no start of that
    hand-off: an earlier taken hand-off, a status of its step, a step it marked done count only when they are as new as that hand-off (with no hand-off to the mover on the item there is nothing to measure from, and they count as ever)."""
    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    since = handoff_made_at(item, mover, same)
    r = _ho.record_of(item)
    if r and r.get("taken_at") and same(r.get("to"), mover):
        return "its hand-off was taken"
    hist = meta.get(_ho.HISTORY)
    if any(isinstance(h, dict) and h.get("taken_at") and same(h.get("to"), mover) and _num(h.get("taken_at")) >= since for h in (hist if isinstance(hist, list) else [])):
        return "an earlier hand-off to it was taken"      # the latest record may be missing, torn or another session's: what the mover took before still counts, unless a later hand-off to it came
    fresh = lambda at: _num(at) <= 0 or _num(at) >= since      # noqa: E731  — no stamp is no way to tell: it counts
    if any(l["state"] in ("in progress", "done") and same(l["agent"], mover) and fresh(l.get("ts")) for l in _work.lines_of(meta)):
        return "a step of the mover has a status in progress or done"
    if any(s["status"] == _steps.DONE and same(_steps.opener(s["text"]), mover) and fresh(s.get("at")) for s in _steps.view(meta)):
        return "a step of the mover is marked done"
    if _silence.subagent_running(item, now):
        return "a subagent is running"
    if anchored is not None and anchored(item):
        return "an anchor is scoped to it"
    la = _la.read(item, now)
    if la and la.get("kind") in PR_KINDS:
        return "a pull request event is its last activity"
    return ""


def held_started(items: dict[str, dict[str, Any]], gid: str, mover: str, now: float, same: Callable[[Any, Any], bool],
                 anchored: Callable[[str, dict[str, Any]], bool] | None = None) -> list[tuple[str, str]]:
    """[(item, why it counts as started)] of the open items, other than `gid`, that the board shows on an agent with `mover` (names merged with `same`) and that the mover STARTED (`started_reason`), in id order: what a
    congested mover holds. An item that cannot be read is left out."""
    out: list[tuple[str, str]] = []
    for g in sorted(items, key=_ac._num):
        if g == gid or items[g].get("status") != "open":
            continue
        try:
            it, _meta, after_open, m = _ac._item_view(items, g)
            if not m or not same(m, mover) or _silence.reading(it, m, after_open, now) != "agent" or _wt.is_parked(it):
                continue
            why = started_reason(it, mover, now, same, (lambda x, g=g: anchored(g, x)) if anchored is not None else None)
        except Exception:  # noqa: BLE001
            continue
        if why:
            out.append((g, why))
    return out


def balance_queue(items: dict[str, dict[str, Any]], now: float, window: float, front: Callable[[Any, str], bool] | None = None) -> dict[str, str]:
    """{queued item: the item it is queued behind} over the open items the board shows on an agent, by the queue rule of model/queued.py read over `window` seconds, whatever `[model] queued_behind` says (the balancer reads the
    queue itself; the board's reading stays at an hour). An item that cannot be read is no candidate."""
    cands = []
    for gid in sorted(items, key=_ac._num):
        if items[gid].get("status") != "open":
            continue
        try:
            it, _meta, after_open, mover = _ac._item_view(items, gid)
            if _silence.reading(it, mover, after_open, now) == "agent" and not _wt.is_parked(it):
                cands.append(_queued.candidate(gid, it, mover, now))
        except Exception:  # noqa: BLE001
            continue
    return _queued.queue(cands, now, front, window, idle_hand=False)


def balance_look(items: dict[str, dict[str, Any]], gid: str, now: float, minutes: float, front: Callable[[Any, str], bool] | None, behind: dict[str, str], same: Callable[[Any, Any], bool],
                 anchored: Callable[[str, dict[str, Any]], bool] | None = None, builder: Callable[[str], bool] | None = None,
                 mover_state: Callable[[str], str] | None = None) -> tuple[dict[str, Any] | None, str]:
    """(the row `balance_due` gives, why not): for an item that is a candidate (an untaken hand-off to its mover, or queued) but is not to be moved now, the reason in words ("its hand-off was delivered under 10 min ago",
    "started: a subagent is running"); "" for a row, and for an item that is no candidate at all (closed, held, not a builder's, neither untaken nor queued). Reads only."""
    item = items.get(gid) or {}
    if item.get("status") != "open":
        return None, ""
    it, meta, after_open, mover = _ac._item_view(items, gid)
    if not mover or _members.is_member(mover) or _silence.reading(it, mover, after_open, now) != "agent" or _wt.is_parked(it):
        return None, ""
    project = str(meta.get("project") or "")
    if front is not None and front(mover, project):
        return None, ""      # an item a front agent moves is the owner's work, never moved
    if builder is not None and not builder(mover):
        return None, ""      # a reviewer's (or any non-builder's) item is not the balancer's to move
    window = max(_num(minutes), 0.0) * 60.0
    rec = _ho.record_of(it)
    if rec and not same(rec.get("to"), mover):
        rec = None      # an older hand-off, to someone else: it says nothing about this mover
    held: list[tuple[str, str]] = []
    if untaken_to(it, mover, same):
        kind = "untaken"
    elif gid in behind:
        kind = "queued"
    else:
        if now - _silence.clock(it, mover) < CONGESTED_MIN * 60.0:
            return None, ""
        held = held_started(items, gid, mover, now, same, anchored)
        if len(held) < CONGESTED_HELD:
            return None, ""      # a mover with fewer than two started items is not congested
        kind = "congested"      # an untouched item of a mover that holds two or more started ones
        window = max(window, CONGESTED_MIN * 60.0)
    mins = f"{window / 60.0:g}"
    if rec:
        since = _num(rec.get("delivered_at")) or _num(rec.get("at"))
        if since <= 0 or now - since < window:
            return None, f"its hand-off was delivered under {mins} min ago"      # a hand-off waits the whole time from its delivery
    if now - _silence.clock(it, mover) < window:
        return None, f"it had activity under {mins} min ago"
    why = started_reason(it, mover, now, same, (lambda x: anchored(gid, x)) if anchored is not None else None)
    if why:
        return None, (f"started: {why}" if kind != "congested" else "")      # a started item of a congested mover is one of the held, no candidate
    if balanced_recently(meta, now) or handed_recently(meta, now):
        return None, "the balancer or the idle hand-over moved it in the last 24 hours"      # the balancer never moves an item the idle hand-over moved inside a day (`hand_idle.due` does not read `metadata.balance`)
    capped = balance_count(meta) >= BALANCE_LIFETIME
    if capped and balance_capped_told(meta):
        return None, f"it was moved {BALANCE_LIFETIME} times already and -main was told"
    if kind == "congested":
        try:
            word = mover_state(mover) if mover_state is not None else ""
        except Exception:  # noqa: BLE001
            word = ""
        if word not in ("busy", "idle"):
            return None, "its mover's agent state could not be read: unknown, never idle, so nothing is taken from it"      # a mover whose state is unreadable may have a subagent on the item
    tried = [str(t) for t in ((rec or {}).get("tried") or []) if isinstance(t, str)]
    return {"mover": mover, "project": project, "kind": kind, "tried": tried, "told_none": balance_none_told_recently(meta, now), "capped": capped,
            "held": held, "since": _silence.clock(it, mover)}, ""


def balance_due(items: dict[str, dict[str, Any]], gid: str, now: float, minutes: float, front: Callable[[Any, str], bool] | None, behind: dict[str, str], same: Callable[[Any, Any], bool],
                anchored: Callable[[str, dict[str, Any]], bool] | None = None, builder: Callable[[str], bool] | None = None, mover_state: Callable[[str], str] | None = None) -> dict[str, Any] | None:
    """The row of the open item `gid` when the balancer is to move it now (see the module doc), else None: {"mover", "project", "kind" ("untaken" | "queued"), "tried", "told_none", "capped"}. `behind` is the queue
    (`balance_queue`); `anchored(gid, item)` says whether an anchor is scoped to the item; `builder(name)` says whether the mover is a builder (None reads every session as one). A row with `capped` true is an item at its lifetime cap whose -main agent is not yet told: it is not to be moved.
    `untaken` is a latest hand-off to the mover that nobody took (`untaken_to`, with or without a clock)."""
    return balance_look(items, gid, now, minutes, front, behind, same, anchored, builder, mover_state)[0]


def balance_all(items: dict[str, dict[str, Any]], now: float, minutes: float, front: Callable[[Any, str], bool] | None, behind: dict[str, str], same: Callable[[Any, Any], bool],
                anchored: Callable[[str, dict[str, Any]], bool] | None = None, builder: Callable[[str], bool] | None = None, mover_state: Callable[[str], str] | None = None) -> list[tuple[str, dict[str, Any]]]:
    """[(gid, row)] of every item the balancer is to deal with now, in id order (the congested ones last, the one untouched longest first); reads only. An item that cannot be read is left out."""
    out: list[tuple[str, dict[str, Any]]] = []
    for gid in sorted(items, key=_ac._num):
        if items[gid].get("status") != "open":
            continue
        try:
            row = balance_due(items, gid, now, minutes, front, behind, same, anchored, builder, mover_state)
        except Exception:  # noqa: BLE001
            continue
        if row is not None:
            out.append((gid, row))
    out.sort(key=lambda r: (r[1]["kind"] == "congested", r[1].get("since", 0.0) if r[1]["kind"] == "congested" else 0.0))      # stable: the others keep id order
    return out


def load_counts(movers: Iterable[str], same: Callable[[Any, Any], bool]) -> dict[str, int]:
    """Open items per mover, from `busy_movers`: names that are one session (`same`) are one entry."""
    out: dict[str, int] = {}
    for m in movers:
        key = next((k for k in out if same(k, m)), m)
        out[key] = out.get(key, 0) + 1
    return out


def load_of(load: dict[str, int], who: str, same: Callable[[Any, Any], bool]) -> int:
    return sum(n for k, n in load.items() if same(k, who))


def shift(load: dict[str, int], frm: str, to: str, same: Callable[[Any, Any], bool]) -> None:
    """One item moved from `frm` to `to`: the counts follow, so the next item of the pass sees the new load."""
    for who, d in ((to, 1), (frm, -1)):
        key = next((k for k in load if same(k, who)), who)
        load[key] = max(load.get(key, 0) + d, 0)


def pick_least(candidates: list[str], load: dict[str, int], status: Callable[[str], str], dead: Callable[[str], str], same: Callable[[Any, Any], bool], frm: str = "",
               tried: Iterable[str] = (), front: Callable[[Any, str], bool] | None = None, project: str = "") -> str:
    """The candidate with the fewest open items, "" when none can take the item. Left out: a name with no pane (`dead` says why; one that raises is left out too), the item's own mover (`frm`), any name in `tried`, a front agent.
    A builder that is not idle by the agent-state snapshot (busy, or no word) only loses a tie between equal loads (an idle one first); then the candidates' order (the project's own first). Never an exclusion for being busy."""
    tried = [t for t in tried if t]
    best: tuple[int, int, int] | None = None
    pick = ""
    for i, c in enumerate(candidates):
        if not c or (frm and same(c, frm)) or any(same(c, t) for t in tried):
            continue
        try:
            if dead(c) or (front is not None and front(c, project)):
                continue
            busy = 0 if status(c) == "idle" else 1
        except Exception:  # noqa: BLE001
            continue
        key = (load_of(load, c, same), busy, i)
        if best is None or key < best:
            best, pick = key, c
    return pick


def pick_free_why(candidates: list[str], load: dict[str, int], status: Callable[[str], str], dead: Callable[[str], str], same: Callable[[Any, Any], bool], frm: str = "",
                  tried: Iterable[str] = (), front: Callable[[Any, str], bool] | None = None, project: str = "") -> tuple[str, list[str]]:
    """(the first free builder, "" when none, and why each candidate before it was skipped: ["name (reason)"]) for the congested rule. Free: no open item on an agent (`load`), a pane (`dead` says no), and the agent-state
    snapshot's word idle (`status`: busy, or no word, is not free; no word is unknown, never idle). The item's own mover, a name in `tried` and a front agent are no candidates and not listed."""
    tried = [t for t in tried if t]
    skipped: list[str] = []
    for c in candidates:
        if not c or (frm and same(c, frm)) or any(same(c, t) for t in tried):
            continue
        try:
            if front is not None and front(c, project):
                continue
            n = load_of(load, c, same)
            gone = dead(c)
            if gone:
                why = "asleep" if gone == ASLEEP else "no pane"
            elif n > 0:
                why = f"holds {n} open item{'' if n == 1 else 's'}"
            else:
                word = status(c)
                why = "" if word == "idle" else ("agent state busy" if word == "busy" else "agent state unknown")
        except Exception:  # noqa: BLE001
            why = "not readable"
        if not why:
            return c, skipped
        skipped.append(f"{c} ({why})")
    return "", skipped


def congested_why(held: list[tuple[str, str]], skipped: list[str], label: Callable[[str], str] = str) -> str:
    """The reason the History line and the new mover's notice carry for a congested mover's item: that the rule fired, which started items the mover holds and why, and why a free builder before the one picked was skipped."""
    shown = "; ".join(f"{label(g)}: {w}" for g, w in held[:5]) + (f"; and {len(held) - 5} more" if len(held) > 5 else "")
    out = f"no activity for {CONGESTED_MIN:g} min while its mover holds {len(held)} started items ({shown}), so it goes to a free builder"
    return out + (f"; skipped: {', '.join(skipped)}" if skipped else "")


def balance_others(candidates: list[str], frm: str, tried: Iterable[str], same: Callable[[Any, Any], bool], front: Callable[[Any, str], bool] | None = None, project: str = "") -> list[str]:
    """The builders other than the item's own mover that could have taken it but for being unusable: `candidates` less `frm`, any name in `tried` and a front agent. Only when there is one of these and `pick_least` still found none is
    the item's stay worth a History line and a message to -main ("no live builder"); with a mover that is the only builder there is nobody to be unusable and the pass is silent."""
    tried = [t for t in tried if t]
    out = []
    for c in candidates:
        if not c or (frm and same(c, frm)) or any(same(c, t) for t in tried):
            continue
        try:
            if front is not None and front(c, project):
                continue
        except Exception:  # noqa: BLE001
            continue
        out.append(c)
    return out


def balance_ok(kind: str, to_load: int, from_load: int) -> bool:
    """Is a move to a builder with `to_load` open items an improvement of the spread for an item whose mover has `from_load` (the item itself counted)? The item will count for the builder it goes to, so `to + 1 < from`
    for a queued item; an untaken hand-off also moves to an empty builder (`to == 0`: the lone item goes, a swap of equals does not)."""
    return to_load + 1 < from_load or (kind != "queued" and to_load == 0)


def balance_why(kind: str, minutes: float) -> str:
    """The reason the History line and the new mover's notice carry."""
    return (f"not started in {minutes:g} min" if kind == "untaken" else f"queued behind another item for {minutes:g} min") + ", so it goes to the builder with the fewest open items"
