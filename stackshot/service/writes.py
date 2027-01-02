"""writes.py: the one write path of an item: the item lock, the save and what a write must do differently (the write context).

`ITEM_LOCK` is the one lock every read-change-save of an item takes (a session's update, an answer, a wake, a pass that rewrites items); it is re-entrant (core/xlock.py: a thread lock with a flock behind it, so a second process that writes the store takes turns with this one), so a writer that holds it may call another writer that
takes it again on the same thread (an update that saves twice, a pass that calls a write). `save` is the one writer of an item's file: it compares the item with the file it is about to replace,
brings the stored fields into agreement (the mover, his step on the checklist, the ask's record, the hand-off record, the phase), stamps who wrote the revision and the clocks, writes the file, and then
records the change where others read it (the For you list, the Landed list, the search index, the hand-back line, the GitHub mirror, the pending answer). The order of those steps is part of what a save
means and is kept as it was in server.py.

What a write must do differently from the usual one is the `WriteContext` passed to `save`: `settle`. It was a thread-local flag set around the save (`_NO_SETTLE`); it is an argument now, so
nothing a save does depends on what else the thread did before it. What the gates read about a write before it is saved (whose call it is) is here too, in one record per thread, `Marks`, which a route or tool adds to
around a write with the managers below (`script_write`, `session_write` and the like, each restoring what it found); it is read by the create and update services, the gates and the telling, never by this save. The flags of the telling (`CLOSE_WAS`, `FRONT_HINT`,
`MENTIONED`, `HO_STATE`) are on service/telling.py. `RELEASED_READS` holds what one request, write or pass has read of another repository's checkout (released_live.reading sets it and restores it).

The steps of a save (the mover's settling, his step, the ask record, the three hand-off steps, the phase, the hand-back line, the pending answer) are called on their owner modules under service/, imported
inside the function that calls them because each of those imports this module. The search index is web/'s, so it is reached through `Steps`, which web/wiring.py fills once with `install` (web/server.py calls it
at its import). Every call is looked up when a save runs, so a suite that replaces one on its owner module reaches the save.

Imports point down only: this module imports the domain and core, and the store's readers beside it (service/store.py), never web/."""
from __future__ import annotations

import contextlib
import copy
import json
import sys
import threading
import time
from dataclasses import dataclass, replace
from typing import Any, Callable

from stackshot.anchors import anchors as _anc
from fastmcp.exceptions import ToolError

from stackshot.core import config as _cfg
from stackshot.core import readonly as _ro
from stackshot.core import store as _cstore
from stackshot.core import xlock as _xlock
from stackshot.core.instance import NAME
from stackshot.fleet.sessions_registry import _session_label
from stackshot.github import ghsync as _gh
from stackshot.model import canvas_field as _cfield
from stackshot.model import activity as _activity
from stackshot.model import draft as _draft
from stackshot.model import item_project as _ip
from stackshot.model import key_card as _key_card
from stackshot.service import member_scope as _scope
from stackshot.service import owner_ok as _owner_ok
from stackshot.model import last_activity as _lastact
from stackshot.model import migration as _mig
from stackshot.model import model as _model
from stackshot.model import steps as _checklist
from stackshot.core import members as _members
from stackshot.router import routing as _routing
from stackshot.service import agent_keys as _agent_keys
from stackshot.service import foryou_events as _fyev
from stackshot.service import measure_stamps as _measures
from stackshot.service import outside_agents as _outside_agents
from stackshot.service import recheck as _recheck
from stackshot.service import vm_held as _vm
from stackshot.service.store import _path
from stackshot.model.item import is_completed, is_open, meta_of

ITEM_LOCK = _xlock.XLock("item")      # a session's update and a failed delivery's record read, change and save an item under it

@dataclass(frozen=True)
class Marks:
    """What a route or tool has marked the write it is making as: set around that write by the managers below, read by the gates, the telling and the create and update services while it runs. No save reads it."""
    session_next: bool = False   # the create and update tools' own calls: only a session's write is judged by the write checks of Next (N1, N3, N6; next_rules.py), and by the bare-URL check; a script's, the re-bullet route's and the minute loop's writes are not
    terminal_row: bool = False   # the terminal-prompt and job-gap routes' writes: the row is a script's notification of its own, so it owes no page and no session is told of it (create_item, _update, the tell_* notices; a job-gap item's builder is told by the needs notice of its create, which this does not stop)
    question: bool = False       # the script question route's create: guard 11 (alarming words) does not judge a headless run's own question text, so it is never stranded on a wording refusal
    cold_ask: bool = False       # the cold call's own write (service/handoff_cold.py, `cold_write`) and nothing else: the ask it writes links what it links, a script cannot make a decision page. No tool parameter reaches it
    close_tool: bool = False     # the complete tool's own call: its close is a session's, so it ticks only the sender's own open steps
    reformat: bool = False       # the re-bullet route's update: a description written in bullets with the same content is a filing edit, no state change
    key_item: bool = False       # the key enrollment's own close (service/caller_pass.py, `key_write`, around that one write): an item that asks whether to trust a caller's key takes no other session's or script's write (`key_item_guard`)


UNMARKED = Marks()
MARKS = threading.local()            # `.now`: the Marks of the write running on this thread; unset = UNMARKED, so a new thread starts with none
RELEASED_READS = threading.local()   # `.now`: what the request, write or pass running on this thread has read of the [released.repos] checkouts (released_live.reading sets it round that work and restores it)


def marks() -> Marks:
    """The marks of the write running on this thread."""
    return getattr(MARKS, "now", UNMARKED)


def session_next() -> bool:
    """Is this the create or update tool's own call (a session's write)?"""
    return marks().session_next


def close_tool() -> bool:
    """Is this the complete tool's own close?"""
    return marks().close_tool


def question() -> bool:
    """Is this the script question route's create?"""
    return marks().question


def cold_ask() -> bool:
    """Is this the cold call's own write (the server's, in the cold call's thread)? Never a label a caller passes."""
    return marks().cold_ask


def reformat() -> bool:
    """Is this the re-bullet route's update?"""
    return marks().reformat


def terminal_row() -> bool:
    """Is this the terminal prompt's or the job-gap route's write?"""
    return marks().terminal_row


@contextlib.contextmanager
def _marked(**on: bool):
    """Adds marks for the thread running the block; on exit they are what they were, whatever the block does."""
    was = marks()
    MARKS.now = replace(was, **on)
    try:
        yield
    finally:
        MARKS.now = was


def close_write():
    """Marks the complete tool's own call."""
    return _marked(close_tool=True)


def cold_write():
    """Marks the cold call's own write. Only service/handoff_cold.py uses it."""
    return _marked(cold_ask=True)


def key_write():
    """Marks the key enrollment's own write to the item that asks about a key."""
    return _marked(key_item=True)


def session_write():
    """Marks the create or update tool's own call as a session's write for the write checks of Next."""
    return _marked(session_next=True)


def script_write():
    """Marks a script route's write: no alarm-word judgement, no page owed and no session told."""
    return _marked(question=True, terminal_row=True)


def question_write():
    """Marks a create whose own words are not judged for alarming ones; the item is otherwise told of as usual."""
    return _marked(question=True)


def row_write():
    """Marks a write of a script's or the server's own row: no page owed, no session told."""
    return _marked(terminal_row=True)


def reformat_write():
    """Marks the re-bullet update."""
    return _marked(reformat=True)


def held_guard(gid: str, item: dict[str, Any] | None) -> None:
    """Refuse a session's write to an item that waits for the owner's OK (service/owner_ok.py). The member whose change waits may write on: the next save keeps the hold. A job or prompt card's own write is not refused (owner_ok.card_write)."""
    if _owner_ok.record(item) is not None and not _owner_ok.by_member() and not _owner_ok.in_card_write():
        raise ToolError(f"Refused: {_gh.shown(gid)} waits for {_members.first_name()} to OK a member's change, and no session acts on it until then. The answer is on the item.")


def key_item_guard(gid: str, item: dict[str, Any] | None) -> None:
    """Refuse a write to an item that asks the owner whether to trust a caller's key (model/key_card.py), open or closed: Approve on it grants the key, so it says what the server wrote and stays on the
    owner's move until they answer. Every path a session or a script writes an item by calls it before it changes anything, and `save` calls it for whatever carries a writer."""
    if _key_card.asks_about(item) and not marks().key_item:
        raise ToolError(f"Refused: {_gh.shown(gid)} asks {_members.first_name()} whether to trust a caller's key, and only the server writes it: no session rewords, hands on, confirms, closes or reopens it. "
                        f"{_members.first_name()} answers it with its buttons, and the server closes it. On the server box `stackshot client keys approve` or `keys revoke` settles the key too.")


SETTLE_NAMED = "named"      # settle: an update that names the mover itself: the save's mover settling leaves it as the write has it, and his step on the checklist still follows the stored fields
SETTLE_QUIET = "quiet"      # settle: a write that only files, re-bullets or confirms: no mover is settled and no hand-off record is ended


@dataclass(frozen=True)
class WriteContext:
    """What one save must do differently from the usual one, passed to `save` instead of set on the thread around it.

    settle: "" = a save settles the mover and his step and ends the hand-off records it should (every save that is not one of the two below, the server's own passes included);
    SETTLE_NAMED = the write names the mover itself, so the mover is left as written, but his step on the checklist follows the stored fields; SETTLE_QUIET = the write only files or confirms, so neither the
    mover nor the checklist is touched and no hand-off record is ended (unless the save carries an `author`, the owner's own answer)."""
    settle: str = ""

    def __post_init__(self) -> None:
        if self.settle not in ("", SETTLE_NAMED, SETTLE_QUIET):
            raise ValueError(f"WriteContext.settle must be '', {SETTLE_NAMED!r} or {SETTLE_QUIET!r}, not {self.settle!r}")


PLAIN = WriteContext()                          # the usual save
NAMED = WriteContext(settle=SETTLE_NAMED)       # an update that names the mover
QUIET = WriteContext(settle=SETTLE_QUIET)       # a write that only files, re-bullets or confirms


@dataclass(frozen=True)
class Steps:
    """The one step of a save that sits above service/: the search index is web/'s, so web/wiring.py builds this and gives it to `install`. The other steps are called on their owner modules. A step that fails
    inside is its own to catch (each one prints its failure and never fails the write), as before."""
    search_touch: Callable[[str], Any]


_steps: Steps | None = None


def install(steps: Steps) -> None:
    """Give the save the step it cannot import (once, at web/server.py's import)."""
    global _steps
    _steps = steps


def record_mover_write(item: dict[str, Any], before: dict[str, Any] | None, sender: str, author: tuple[str, str] | None) -> None:
    """Stamp `mover_wrote_at` when this write is by someone an audit finding on the item is addressed to: the audit's pr-ended check takes it as the answer (audit/pr_ended.py). `sender` is who the caller
    said it is, never a writer the server filled in; it counts when it is a member's name (not an alias: the update and confirm tools refuse the names only, so an alias may be a session's), or the session that moved the item before this write or moves it after (a write that takes the item over), or, on an
    item a member moves, the project's -main agent (his findings go there: audit_run.recipient). `author` is a member's answer on the board; the server's own tick from a sent mail ("mail") is not one. A script's label and another session match none.
    Unlike `written_by`, a later write by someone else leaves the stamp standing."""
    try:
        own = author is not None and author[1] == "board"
        if not own and sender:
            if _members.is_member(sender):
                own = _members.is_member_name(sender)
            else:
                from stackshot.service import handoff as _handoff  # noqa: PLC0415
                movers = [_model.raw_mover(x) for x in (before, item) if x]
                own = any(_handoff.ho_same(sender, m) for m in movers)
                if not own and any(_members.is_member(m) for m in movers):
                    project = str((meta_of(item)).get("project") or "")
                    own = _handoff.ho_same(sender, _anc.fallback_main(project) or _cfg.audit_main())
        if own:
            item["mover_wrote_at"] = time.time()
    except Exception as e:  # noqa: BLE001  — an extra stamp: a failure never fails the write
        print(f"mover write: {item.get('id')} not stamped: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)


def record_writer(item: dict[str, Any], writer: str, author: tuple[str, str] | None) -> None:
    """Stamp the item with who is writing this revision (the store keeps every revision as a commit of the item's file, and until now none said who wrote it,
    every commit being the server's). `written_by` is the name: the session's name as the fleet tool shows it, the owner's name for his answer on the board (`author`) or a
    script's label; a server save (no writer: a wake, an idle mark, a migration) leaves the item untouched, so the hand-off clock reads the last real writer; `written_by_id` is the session's transcript or permanent id when the writer
    is one (the owner's board answer: `board`), absent otherwise, so a later step compares by id and shows by name. A revision with no field predates this.
    `written_by_verified` is the agent the call's agent key proves (stage four of the agent key plan), whatever sender it wrote: present only for a write made with a key the store knows, absent for any other (so a later
    unkeyed write clears it, as it clears `written_by_id`); it is recorded, never compared, and nothing is refused for it.
    `written_by_outside` and `written_by_for` are the outside agent the write came through and the member it acts for (service/outside_agents.py): both or neither, set and cleared the same way."""
    if not author and not writer:      # the server's own bookkeeping (a wake, an idle mark, a check close, a migration): the item is left exactly as it is, the last real writer stays
        return
    if author:
        who, wid = author[0], author[1]
    else:
        who, wid = _session_label(writer) or writer, (writer if _anc.is_id(writer) else "")
    item["written_by"] = who
    item["written_at"] = time.time()      # when this stamp was written; `updated` also moves for a server save that leaves the stamp alone, so "did this session write the item since T" reads this
    if wid:
        item["written_by_id"] = wid
    else:
        item.pop("written_by_id", None)
    proven = _agent_keys.verified()      # the agent this call's key proves (service/agent_keys.py): "" with no key, and always with `[agent_keys] mode` off
    if proven:
        item["written_by_verified"] = proven
    else:
        item.pop("written_by_verified", None)
    via = _outside_agents.via()
    if via:
        item["written_by_outside"], item["written_by_for"] = via.name, via.member
    else:
        item.pop("written_by_outside", None)
        item.pop("written_by_for", None)


def audit_writer_names() -> set[str]:
    """The names whose writes are an audit's own and never move an item's `activity` clock (activity.counts): the audit agent, the label the audit's cue is pushed as, the instance's own
    name and the router's ruling name, and the migration's label."""
    out = {NAME, _routing.AUTO_RULER, _mig.AUTHOR, "stackshot audit"}
    try:
        out.add(_cfg.audit_agent())
    except Exception:  # noqa: BLE001  — a config that does not read leaves the fixed names
        pass
    return out


def _stamp_activity(item: dict[str, Any], before: dict[str, Any] | None, writer: str, author: tuple[str, str] | None, kind: str, when: float | None = None) -> None:
    """Move the item's `activity` clock when this save is real activity, seed it for an item that has none (activity.stamp). A failure here never fails the write."""
    try:
        k = _activity.kind_of(writer, author, kind)
        who = [writer, _session_label(writer) if writer else "", author[0] if author else ""]
        _activity.stamp(item, before, time.time(), k, who, audit_writer_names(), when=when)
    except Exception as e:  # noqa: BLE001  — the clock is groundwork for a later pass; a write is never refused for it
        print(f"activity: {item.get('id')} clock not stamped: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)


def _is_mover(item: dict[str, Any], writer: str) -> bool:
    """Is `writer` (a session's name or id) the item's mover as the item stands now: the model's mover while it is alive, the post-wake mover while it waits, else the stored mover (the board's own reading,
    tools/board_report.mover_of)? A name, an alias and an id of one session are one mover (`anchors.canonical`: the registry's permanent id, else the fleet's). No writer, no mover or the owner as mover is no."""
    who = str(writer or "").strip()
    if not who:
        return False
    mod = _model.derive(item)
    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    mover = (mod.mover if mod.state == _model.ALIVE else (mod.wait.mover if mod.wait else "")) or _model.clean(meta.get("mover"))
    if not mover or _members.is_member(mover):
        return False
    nm = _anc.names()
    return bool({who.casefold(), _anc.canonical(who, nm).casefold()} & {mover.casefold(), _anc.canonical(mover, nm).casefold()})


def _update_signals(item: dict[str, Any], before: dict[str, Any] | None, writer: str, now: float) -> list[dict[str, Any]]:
    """The `update` signals of a save that is a session's real write as the item's mover: what `last_activity.update_signals` finds, kept only when `writer` is the mover (asked last: it reads the fleet's sessions).
    [] for anything else, and for a save whose item or earlier version is not what it should be; it never raises."""
    try:
        meta = item.get("metadata")
        sigs = _lastact.update_signals(before.get("metadata") if isinstance(before, dict) else None, meta if isinstance(meta, dict) else None, now)
        return sigs if sigs and _is_mover(item, writer) else []
    except Exception as e:  # noqa: BLE001  — never takes the step, state or merge stamp of the same save with it
        print(f"last activity: {item.get('id')} update not recorded: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return []


def _stamp_last_activity(item: dict[str, Any], before: dict[str, Any] | None, writer: str = "", author: tuple[str, str] | None = None, kind: str = "") -> None:
    """Record in `metadata.last_activity` what this save did that is visible activity (last_activity.stamp: model/progress.py's own test, with the words for it); the events on a tied pull request come
    through `_event_activity_tick`. A session's own write as the item's mover that sets a status line (the update tool's `work`) to text different from the step's previous status is an `update`, the item's
    hourly update, counted here beside the audit's line (`last_activity.update_signals`): the same text again, a write by anyone else (a front agent relaying, the owner's answer, the audit) and the server's own
    save are none. It only records, with no publish of its own (the home page is kept for 30 s, then drawn again, and picks the record up); the On agent rows and the item page show it. A failure here never fails the write."""
    try:
        who = [writer, _session_label(writer) if writer else "", author[0] if author else ""]
        k = _activity.kind_of(writer, author, kind)
        real = _activity.counts(k, who, audit_writer_names())
        now = time.time()
        extra = _update_signals(item, before, writer, now) if real and k == _activity.WRITE and is_open(item) else []
        _lastact.stamp(item, before, now, real, extra)
    except Exception as e:  # noqa: BLE001  — groundwork for a later part; a write is never refused for it
        print(f"last activity: {item.get('id')} not recorded: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)


def _settle_members(gid: str, item: dict[str, Any], before: dict[str, Any] | None, written: str) -> None:
    """steps.settle_members for an open item's save. A failure here never fails the write."""
    meta = item.get("metadata")
    if not is_open(item) or not isinstance(meta, dict):
        return
    try:
        _checklist.settle_members(meta, (before or {}).get("metadata"), written)
    except Exception as e:  # noqa: BLE001
        print(f"member steps: {gid} not settled: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)


def _settle_stored(gid: str, item: dict[str, Any], before: dict[str, Any] | None, writer: str, author: tuple[str, str] | None, ctx: WriteContext, written: str) -> None:
    """What a save brings into agreement before it stamps anything: the mover, his step on the checklist, whose each step is, and the draft's record. `save` and `settled` share it."""
    from stackshot.service import mover_steps as _mover_steps  # noqa: PLC0415  (it imports this module back)
    if not ctx.settle:
        _mover_steps._settle_mover_on_save(item, before)      # an item that waits on him has him as mover (the agent in then), and the mover he held goes back when it leaves his state: for every save, the server's own included
        _mover_steps._owner_steps_on_save(item, before, writer, author)      # N2/N4/N5: an item that waits on him has his open step on its checklist, and one that stops waiting on him by a session's write loses it: every save, the server's own included
    elif ctx.settle == SETTLE_NAMED:
        _mover_steps._owner_steps_on_save(item, before, writer, author)      # an update that names the mover leaves the mover as written, but his step still follows the stored fields (a step= with a named mover in one call must leave a step of his for his note to tick); only a write that merely files or confirms (QUIET) leaves the checklist alone
    _settle_members(gid, item, before, written)      # once the checklist is final: whose each bare step is, on a board of several members
    if isinstance(item.get("metadata"), dict):
        _cfield.settle(item["metadata"], None if before is None else meta_of(before))      # whether the kept canvas is still this question's: every save, the server's own included
    _draft.settle(item, before)      # …and whether this write closed the last step of his the draft could serve: every save, the server's own included


# A failed job's item (service/job_alert.py) says in its description where it stands: 2 of 3 while open (1 is the sender's own rerun, before any item), 3 of 3 once closed
JOB_STAGE_FIXING = "Stage 2 of 3, fixing: the next successful run closes this item"
JOB_STAGE_CLOSED = "Stage 3 of 3, closed"
JOB_STAGE_RECOVERED = "Stage 2 of 3, the job's run succeeded: the item stays open for its other steps"


def _job_stage(item: dict[str, Any]) -> None:
    """That line follows the item's status on every save, so it is true however the item was closed or opened again. A closed item filed before there were stages has its `To do:` line replaced; every other line is left as it is."""
    meta = meta_of(item)
    if not meta.get("job_alert"):
        return
    closed = is_completed(item)
    if closed:
        meta.pop("job_alert_recovered", None)
    stage = JOB_STAGE_CLOSED if closed else JOB_STAGE_RECOVERED if meta.get("job_alert_recovered") else JOB_STAGE_FIXING
    stale = tuple(f"- {x}" for x in (JOB_STAGE_FIXING, JOB_STAGE_RECOVERED, JOB_STAGE_CLOSED) if x != stage) + (("- To do: ",) if closed else ())
    now = f"- {stage}"
    item["description"] = "\n".join(now if x.startswith(stale) else x for x in str(item.get("description") or "").split("\n"))


def settled(gid: str, item: dict[str, Any], before: dict[str, Any], writer: str = "", ctx: WriteContext = PLAIN, written: str = "") -> dict[str, Any]:
    """A copy of `item` as `save` would leave its mover, checklist and draft record, nothing written and `item` untouched: for a write guard that judges what the save will store."""
    after = copy.deepcopy(item)
    _settle_stored(gid, after, copy.deepcopy(before), str(writer or "").strip(), None, ctx, written)
    return after


def save(gid: str, item: dict[str, Any], writer: str = "", note: str = "", author: tuple[str, str] | None = None, mirror: bool = True, background: bool = False, activity: str = "", activity_at: float | None = None,
         ctx: WriteContext = PLAIN, *, written: str = "", sender: str = "") -> None:
    """Write the item's file. `writer` is the session whose write this is (a name or id; '' = the server's own act: a wake,
    a release, a migration). `note` is the server's own line on one of its passes that is an event on the item
    (a wake, a release from hold, a recycle done) and `author` = (name, id) of a write that is neither a session's nor the server's
    own pass: only the owner's answer on the board, `(a member's name, "board")`. Neither reaches GitHub since an earlier change (the issue mirror carries the subject, open or
    closed and the description alone, with no comment); the arguments stay for the callers. `author` still stamps the revision (record_writer). A session's write to an item settles an answer it was told of (the pending answer's ack). `ctx`: what this write
    must do differently (WriteContext): an update that names the mover, or only files, passes NAMED or QUIET, and the save leaves the mover as the write has it (his step on the checklist is still made or dropped when the update names the mover; a filing save leaves it).
    `mirror` False: no job for the GitHub queue (the migration
    pass writes an item that has no issue so: a "changed" job for such an item would create one). `background` True: a bulk repair's save, whose description sync
    is queued behind every live job (ghsync.on_change) and stays inside the reserve a live write keeps. `activity` files the save under an activity kind (activity.py) when the writer
    alone does not say: the confirm tool (`confirm`), an anchor event (`event`), a message written onto the item (`message`), the owner's comment on GitHub (`answer`); left blank a session's
    write is a `write`, the owner's board answer an `answer`, and a save with no writer the server's own bookkeeping, which does not move the item's `activity` clock. `activity_at`: when the
    activity happened, for one the server reads later (the owner's GitHub comment): the clock takes that time, never later than now and never earlier than it already read (activity.stamp).
    `written`: the next text the writer's call set, which says what each of its lines stood under (steps.settle_members, run on every save of an open item)."""
    steps = _steps
    if steps is None:
        raise RuntimeError("the write path has no steps installed (web/wiring.py installs them, called from web/server.py at its import)")
    from stackshot.service import answer as _answer_svc, asks as _asks, handoff as _handoff, stamp as _stamp_svc, telling as _telling  # noqa: PLC0415  (each imports this module back)
    _ro.guard("item write")                   # the lowest store-write layer; a warm standby copy never writes an item
    writer = str(writer or "").strip()        # a blank writer is the server's own act, never an author-less `[author: unknown · -]`
    p = _path(gid)
    p.parent.mkdir(parents=True, exist_ok=True)
    before = None
    if p.exists():                            # the version before, for the comment that says what changed; the For you list reads it too (a state change is an event)
        try:
            with open(p, encoding="utf-8") as f:
                before = json.load(f)
            _ip.read_through(before)              # read as `item` was: through the project's id, so a page that moved is no re-file of the item
        except Exception:  # noqa: BLE001
            before = None
    if writer or (author and author[1] == "board" and author[0] != _members.first_name()):      # a session's or a script's write, or another member's answer; the server's own passes and the owner's answer go through
        key_item_guard(gid, before)
    if writer:
        held_guard(gid, before)
    if _owner_ok.in_card_write():
        _owner_ok.keep(before, item)
    elif _owner_ok.by_member():      # before the save settles whose move it is: a held item is the owner's decision
        _owner_ok.hold(before, item, writer or _scope.CALLER.get(), before is None and not p.exists())
    _settle_stored(gid, item, before, writer, author, ctx, written)
    _vm.check_save(gid, _gh.shown(gid), before, item)      # a VM-held key's write of its item leaves what is a member's as it was
    _job_stage(item)
    quiet = ctx.settle == SETTLE_QUIET
    record_writer(item, writer, author)     # every revision names who wrote it (the hand-off clock reads it)
    record_mover_write(item, before, str(sender or "").strip(), author)
    _stamp_activity(item, before, writer, author, activity, activity_at)      # the activity clock: only a real write about the work moves it (an audit's write and a bare confirm do not)
    _asks._ask_stamp(item, before, writer)      # who wrote the ask and when (metadata.ask_rec), on a save that changes it
    _handoff.handoff_on_save(gid, before, item, writer, author)      # step 2: the writer touches the item (a hand-off to it is taken); a new mover is a hand-off record
    _handoff.handoff_his_over(gid, item, author, quiet)     # his hand-off ends with his answer, or when the item is no longer his to move
    _handoff.handoff_follow(gid, before, item, writer, author, quiet)      # the record follows the mover whatever changed it: the server's own save, a script's, his answer; a stale open record ends
    _stamp_svc._phase_stamp(gid, item)      # last, once the fields are final: the phase the board shows the item as (alive or waiting) is stored beside the fields it is read from
    _stamp_last_activity(item, before, writer, author, activity)      # the last-activity record takes the same signals, with the words for them
    _measures.stamp(gid, before, item, time.time(), lambda: settled(gid, before, before))      # when something was put to a member and when it left their move (asked_at, decided_at)
    _vm.mark(gid, before, item, writer or (author[0] if author else ""))      # for a VM-held key's write: whose key wrote the ask, and a question written again is put to the member anew; for another's: it may end a taken-down question's hold
    _ip.stamp(item.get("metadata"))      # and the project's permanent id beside the page it is filed on (a key that names a project sets it)
    _cstore._write_item(p, item)
    _recheck.on_save(gid, before, item)      # a close or a new subject is queued for the line recheck; never raises
    try:
        _fyev._foryou_on_save(gid, before, item, writer, bool(author and author[1] == "board"))
    except Exception as e:  # noqa: BLE001  — the list never fails a write
        print(f"for-you: {gid} not recorded: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    try:
        _fyev._landed_on_save(gid, before, item, writer, bool(author and author[1] == "board"))
    except Exception as e:  # noqa: BLE001  — the list never fails a write
        print(f"landed: {gid} not recorded: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    test = _cstore.is_test(item)      # a test item is in no search result, and has no issue on GitHub
    if not test:
        steps.search_touch(gid)                       # step 3: the search index takes the item a moment later, in its own thread (never in this write's time)
    if is_completed(item):
        try:
            _telling.handback_drop(gid, "the item closed")      # the keeper hears the close alone
        except Exception as e:  # noqa: BLE001  — never fails a write
            print(f"hand-back: {gid} held line not dropped: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    if mirror and not test and _gh.enabled():
        try:
            _gh.on_change(gid, before, item, background=background)     # a job only when the subject, open or closed, or the description changed; no comment
        except Exception as e:  # noqa: BLE001  — the mirror never fails a write
            print(f"ghsync: {gid} not queued: {e}", file=sys.stderr, flush=True)
    if writer:
        try:
            _answer_svc._answer_ack(gid, writer)
        except Exception as e:  # noqa: BLE001  — the escalation's bookkeeping never fails a write
            print(f"answer: {gid} ack not recorded: {e}", file=sys.stderr, flush=True)
