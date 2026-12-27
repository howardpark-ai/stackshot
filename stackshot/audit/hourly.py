"""hourly.py: the hourly audit line: an item on an agent that has had no write for 45 minutes gets one short line saying what the audit verified, so the line lands inside the hour.

Part of the rule that no item an agent moves goes more than an hour without an update. The mover writes the update; when it has nothing new to add, the audit checks that the item is moving and
writes the line itself, so the owner never sees an item on an agent idle for over an hour. A mover's own status write with new text is that update (kind `update`, model/last_activity.py `update_signals`, stamped by service/writes.py): the line is owed only after 45 minutes without one. This is the audit side; handing an idle item on is audit/hand_idle.py. Together they replace the 45-minute news ask. On by default (`[audit] hourly_line`).

  enabled()                                    `[audit] hourly_line`, on unless a TOML false
  due(items, gid, now, env, pane, same, subagents, anchored, queue, wait_hint, merging)   the line an item is owed now, None when none: {"text", "verified", "kind"}
  pass_(items, now, env, pane, same, subagents, anchored)      [(gid, line)] of every open item that is owed one; reads only
  last_line(meta)                              the newest audit line on an item (its log entry), None when it has none
  unread_run(meta)                             how many of its newest lines in a row said "the mover's subagents could not be read" (the audit's fault), and whether the run was told
  stamp_signal(line, now)                      the `audit` signal a line that verified something stamps as the item's last_activity, None for one that did not

An item is owed a line when all of these hold, using the shared readings of silence.py (`silence.reading`, `silence.clock`):

  - it is open and on an agent as the board shows it: a session is its mover, its state is not the owner's move, and the board does not show it waiting. A hold, a parked item and any stored
    wait (a dated wake, an item it waits after, a release, a CI run, a relay, an outside party) and an item queued behind its mover's other item (`[model] queued_behind`, model/queued.py) are left alone, exactly as the board shows them;
  - an untaken hand-off to a back agent is left alone (the hand-off audit clocks it); an untaken hand-off to a front agent is not. A front agent's item is otherwise
    treated like any other: the pass sends nobody anything, it writes a History line, so there is no notice to hold back from a front agent;
  - the item has had no real activity for 45 minutes (`EVERY`, the same figure as the gap between two lines, so the first line lands inside the hour as the later ones do): `silence.clock`, the item's quiet-time clock (a step done or added, a state change, the owner's answer, a message, an event on an anchor,
    a write by the mover). A bare confirm ("no change") and the audit's own and the ladder's lines do not move it, so a "no change" reply is no update;
  - no audit line was written on it lately: the next line is owed 45 minutes after the last (`FAST_GAP`, which is also `EVERY`, what the first line waits for) for the first 24 hours of quiet, then one every 6 hours (`SLOW_EVERY`), so a week of quiet is about
    about fifty lines (51), not 168. The ten-minute tick lands it on the first tick from then on, 50 minutes after the last line on an exact grid and at most about 51 minutes with a round up to a minute late (a round that skips its tick altogether pushes it to about an hour), so the row of a
    verified item, which reads red only strictly past an hour since its last activity (the line's time), never turns red between two lines. The first line is owed after the same 45 minutes, so it lands on the fifth tick after the last real activity and the row
    never turns red before it (the idle hand-over still waits for a full hour: `HOUR`). The newest line of `metadata.hourly_audit.log` is the clock, so a
    second pass in the same 45 minutes writes nothing and a clock that goes backwards only delays the next line.

What the pass verifies, from data the server already holds, and says in the line (`Audit hh:mm: verified …`):

  - the mover's pane is in a turn: the fleet's last agent-state snapshot says so (audit/agent_state.py: the fleet's session manager pushes it, the server reads no pane registry of its own; an agent the snapshot cannot give shows nothing). A busy pane says the mover works, not on which item, so it
    verifies an item only when it is the mover's one item on an agent (`alone`: no other open item of the mover is on an agent as the board shows it); a mover with several items has none verified by its pane;
  - a subagent is running ON THIS ITEM: one of the mover's running subagents, as the same snapshot lists them, has a description or brief that names the item or a pull request anchored to it
    (audit/subagent_tie.py). A step status in progress is no proof (the mover wrote it, and one mover can carry it on several items while one subagent runs), and neither is a busy pane, which says the
    mover works, not on which item: with one subagent running, only the item it is tied to reads verified for it; the mover's other items read idle unless something else verifies them. Two exceptions. A
    front agent's busy pane still verifies each of its items (its items are never handed on, and a stream of idle lines for a session the owner talks to says nothing true). And when the audit cannot tell, the
    item is UNKNOWN, not idle: the mover has a running subagent that is tied to none of its items (a brief that names no item and no pull request, a Build subagent started before its pull request exists), or the
    mover's state or subagents could not be read at all (an error, or no fresh snapshot naming the mover: a snapshot that is missing, older than `agent_state.MAX_AGE_S`, that does not list the mover or did not read it). An unknown line (`Audit hh:mm: a subagent of the mover is running, not tied to an item, nothing
    verified`, kind `audit_unknown`) stamps nothing and is not `audit_idle`, so the row stays as it is and audit/hand_idle.py does not hand the item on while a subagent may be building it. An unknown line of the second kind, "could not be read", is the audit's own fault, not the item's: its log entry carries `"unread": true`, and the same line twice in a row on an item, or on most of one mover's items in one pass, goes to the project's lead (service/audit_ticks.py `_unread_alarm`), once per run, never into the item's History; but only when the cause is the mover's own (not in a fresh snapshot, state not read): a snapshot that is missing, torn, old, without a time or dated ahead (`agent_state.feed_fault`) is a quiet push as a whole, its lines carry no `unread` key and reach neither alarm, and `_stale_feed_tick` tells the builder of the project named in `[audit] stale_feed_project` once per outage;
  - a pull request tied to the item had a new head commit, a verification verdict (a comment whose first line is a `verify:` line, anchors/event_log.py `is_verdict`), a merge, a CI result, a review or a comment
    by a person in the last hour (a verdict whose outcome is FAIL is no verified work: the line is idle and names it, `verdict FAIL on PR n, not verified`; a newer event of any kind takes its place), as `metadata.last_pr_event` keeps it (model/last_activity.py `pr_event`): the mover's later update, step or state change takes `last_activity` over and does not hide it.

  - a pull request tied to the item sits in the merge queue the server holds (the `merging` reader, service/audit_ticks.py: the marker the queueing writes and the release queue, service/green_tick.py `queued`): a live state, "its
    pull request owner/repo#n is queued to merge"; one the release feeder lists as its to queue (core/release_running.py `waiting`) reads "… waits for the release feeder to queue it", and one in the queue the release box told reads "… is in the release queue". A pull request that is green and not queued is not verified (it is what the green tick tells its mover about), and a GitHub auto-merge or merge-queue entry is not read here (no network).

The first, second and this fourth are live states; the third is a recorded event, one the activity record already counts. A line that rests on live states alone says so in its words
(`… (live state only, nothing recorded on the item)`). A line that verified something is the hourly update the item promises, so it is stamped as the item's `last_activity` (kind `audit`, the words
`audit verified …`, `stamp_signal`; newest wins, so it never replaces a newer real event) and the On agent row reads its time and words. A line that verified nothing is no update and stamps nothing; a phrase that
rests on a recorded event alone stamps nothing, since that event is in the record already at its own time. The audit's write still moves no `activity` clock (model/activity.py): only `last_activity`.

No pull request is read from GitHub here: the audit uses recorded data only (a new head commit is one of the recorded events: it breaks a busy stretch, audit/busy_tell.py). When nothing is
verified the line reads `Audit hh:mm: idle, nothing verified` followed by one short clause of the reasons (`idle_why`: the mover's pane busy but with other items on agents, or idle, turn over with a background shell running, asleep or not given; no subagent tied to the item; no recorded event in the hour), and its log entry carries kind `audit_idle`, which audit/hand_idle.py reads to hand the item on (by the kind, never the words).

An idle line also names the wait the item's words state, when they state one the server can name (`wait_hint`, wait_end.py `idle_hint`: a step's status line and its next lines are read for an item, a pull request, a machine or
a link the item waits on, in English and Korean, or a dated park; a status line that waits on CI, a review or a person with no event to name gets a template, `wait_end.unread_wait_hint`): the line ends with the update call that sets it (". The item waits in its words: update(after=[...])"), and the reasons give way to it inside the log's clip.

Pure: no server import, no file, no clock read but the zone for the hour and minute in the line. Stdlib plus the repo's modules."""
from __future__ import annotations

import datetime as dt
from typing import Any, Callable

from stackshot.audit import agent_state as _as
from stackshot.audit import audit_checks as _ac
from stackshot.audit import hourly_log as _log
from stackshot.audit import silence as _silence
from stackshot.audit import subagent_tie as _tie
from stackshot.core import config as _cfg
from stackshot.model import last_activity as _la
from stackshot.waits import handoff as _ho
from stackshot.waits import waiting as _wt

HOUR = 3600.0            # one hour: the On agent row turns red strictly past it; a tied pull request's event verifies an item within it; a log entry dated this far ahead of the clock is torn; the idle hand-over (audit/hand_idle.py) waits this long without activity
FAST_GAP = 45 * 60.0     # …and the next line this long after the last (not an hour): the ten-minute tick lands it 50 minutes on (at most about 51 with a round up to a minute late), so the On agent row, which reads the line's time as the item's last activity and turns red strictly past an hour, never reads "idle over 1 h" between two lines
EVERY = FAST_GAP         # the FIRST line is owed after this long without activity, the same 45 minutes as the gap between two lines: the ten-minute tick lands it 45 to 55 minutes after the last activity, so the row (red strictly past an hour) never reads "idle over 1 h" before its first line
LONG_AFTER = 24 * 3600.0     # …until it has been silent this long; then the lines thin out to one every SLOW_EVERY
SLOW_EVERY = 6 * 3600.0
SLACK = 300.0            # in the slow stretch (a line every SLOW_EVERY): the ten-minute tick reads its clock a few seconds later or earlier each time, so the line is owed once this much less than the gap has passed and 6 hours on the tick grid is never missed by seconds and pushed a whole tick on
PREFIX = "Audit "        # every line starts with it, then the time: `Audit 14:05: verified …`
KIND_OK, KIND_IDLE, KIND_UNKNOWN = _log.KIND_OK, _log.KIND_IDLE, _log.KIND_UNKNOWN      # the `kind` of the log entry of a line that verified something, of one that verified nothing, and of one that could not tell
PANE = "the mover's pane is in a turn"      # the phrase of a busy pane; a line whose only phrase it is is `pane_only` (audit/busy_tell.py)
LIVE_ONLY = " (live state only, nothing recorded on the item)"
IDLE = "idle, nothing verified"      # an idle line starts with it, whatever clause follows (`WHY_MAX`): every reader that matches the line by its start keeps working
WHY_MAX = 160            # the reasons of the clause after `IDLE`, joined with "; ", in characters (without the surrounding " (" and ")", so the whole clause can reach WHY_MAX + 3): whole reasons are dropped from its end past this, so a line stays well inside the log's own clip (hourly_log.CLIP)
PANE_STATE = {"idle": "the mover's pane is idle", "shell": "the mover's turn is over, a background shell still runs", "sleeping": "the mover's pane is asleep"}      # a pane that is not in a turn, by the state the snapshot gives
CLAUDE_GONE = "claude exited at a shell prompt; sala's bare-pane revive restarts it within about 6 minutes"      # the unknown line's words when the sender found no live pane of the mover's session (`agent_state.NO_PANE`: the pane runs a shell, claude is gone); a pane whose claude lives with its turn over is the pane word `shell` (PANE_STATE), not this
PANE_UNREAD = "the mover's pane state was not given"      # an idle line reaches it only when a fresh snapshot lists the mover and gives no pane word, or no pane reading was given to the pass: a missing, old (agent_state.MAX_AGE_S) or unread snapshot makes the line `audit_unknown`, never idle (audit_ticks._mover_subagents)
NO_SUBAGENT = "no subagent is running for the mover"
SUBAGENT_ELSEWHERE = "its running subagents are tied to other items"
NO_EVENT = "no commit, review or CI in the hour"
UNTIED_S = 2 * HOUR      # a running subagent that is tied to no item keeps an item out of the rule (an unknown line, not an idle one) only while the item has been quiet less than this: the label turns red at an hour, and two hours is the bound the idle hand-over already waits for a sleeper (hand_idle.SLEEPER_BOUND)


def enabled() -> bool:
    """`[audit] hourly_line` (default true): a TOML false (or any value that is not a TOML true) switches the pass off. Read at use, so a reload turns it on or off."""
    return _cfg.audit_hourly_line()


def last_line(meta: dict[str, Any] | None, now: float | None = None) -> dict[str, Any] | None:
    """The newest audit line on an item, as its `metadata.hourly_audit.log` entry ({"at", "text", "kind"}); None when it has none or the entry is torn. With `now` given, an entry dated more than
    `HOUR` ahead of it is torn too (a clock set far ahead once, or a bad write): it would otherwise hide every line until real time caught up. A clock stepped back by less than that only delays the next line."""
    best = None
    for e in _log.log_of(meta):
        if e.get("kind") in (KIND_OK, KIND_IDLE, KIND_UNKNOWN) and isinstance(e.get("at"), (int, float)) and not isinstance(e.get("at"), bool) and (now is None or e["at"] <= now + HOUR) and (best is None or e["at"] >= best["at"]):
            best = e
    return best


def unread_run(meta: dict[str, Any] | None, now: float | None = None, key: str = "told") -> tuple[int, bool]:
    """(how many of the item's newest audit lines in a row are `unread` ones, whether one of them was already told: `key` "told" = to the project's lead, "mover_told" = to the item's mover). The newest line counts first and the run ends at the first line that is not one (a line dated far ahead of `now` is not read, as in `last_line`).
    What audit_ticks._unread_alarm reads: two in a row is an audit fault, told once per run."""
    n, told = 0, False
    for e in sorted(_log.log_of(meta), key=lambda x: x["at"], reverse=True):
        if now is not None and e["at"] > now + HOUR:
            continue
        if e.get("kind") != KIND_UNKNOWN or not e.get("unread"):
            break
        n += 1
        told = told or bool(e.get(key))
    return n, told


def idle_marked(meta: dict[str, Any] | None, now: float | None = None) -> bool:
    """Is the newest audit line on the item one that verified nothing? What audit/hand_idle.py reads to find the items to hand on (given `now`, an entry dated far ahead of it is not read, as in `last_line`)."""
    e = last_line(meta, now)
    return bool(e) and e.get("kind") == KIND_IDLE


def verified(item: dict[str, Any], meta: dict[str, Any], mover: str, now: float, pane: Callable[[str], str] | None, same: Any = None, tied: Callable[[], bool] | None = None,
             alone: Callable[[], bool] | None = None, merging: Callable[[], str] | None = None) -> tuple[list[str], list[str]]:
    """What the audit can verify about the item now: (all the short phrases, the ones that rest on a recorded event). Both empty: nothing verified. `pane(mover)` → the status of the mover's
    pane ("busy", "idle", "shell", "sleeping", or "" when unknown); one that raises is read as unknown. A busy pane says the mover works, not on which item, so it counts for this item only when `alone()` says it is the
    mover's one item on an agent (None reads as alone: a caller that gives no view of the mover's other items). `tied()` → True when a subagent that is running is tied to THIS item (audit/subagent_tie.py: its description or
    brief names the item or a pull request anchored to it); None, or one that raises, verifies no subagent. `merging()` → the phrase for a pull request anchored to the item that is waiting in the merge queue
    ("its pull request owner/repo#n is queued to merge"), "" when none is, None or one that raises verifies none: a live state, read from the server's own record of what it queued (audit_ticks), never from GitHub. A step status in progress is no proof of one (the mover wrote it, and it can sit on several items
    while one subagent runs). A recorded event is one in the past: a record dated ahead of `now` is no event."""
    out: list[str] = []
    recorded: list[str] = []
    try:
        if pane is not None and pane(mover) == "busy" and (alone is None or alone()):
            out.append(PANE)
    except Exception:  # noqa: BLE001  (a pane that cannot be read verifies nothing)
        pass
    try:
        if tied is not None and tied():
            out.append("a subagent is running on it")
    except Exception:  # noqa: BLE001  (a subagent that cannot be read verifies nothing)
        pass
    try:
        if merging is not None and (queued := merging()):
            out.append(queued)
    except Exception:  # noqa: BLE001  (a queue that cannot be read verifies nothing)
        pass
    rec = _la.pr_event(item, now)
    if rec and rec["kind"] in _la.PR_VERIFIED and now - rec["at"] <= HOUR:      # the newest event is a FAIL verdict: nothing verified, and `failed_why` says so
        out.append(rec["what"])
        recorded.append(rec["what"])
    return out, recorded


def pane_only(line: dict[str, Any] | None) -> bool:
    """Did the line verify NOTHING but that the mover's pane is in a turn (no subagent, no recorded event)? What audit/busy_tell.py counts a long stretch of."""
    return bool(line) and line.get("kind") == KIND_OK and list(line.get("verified") or []) == [PANE] and not line.get("recorded")


def stamp_signal(line: dict[str, Any] | None, now: float) -> dict[str, Any] | None:
    """The `audit` signal a line stamps as the item's `last_activity` (model/last_activity.py), None when it stamps nothing. Only a line that VERIFIED something (kind `audit`) does: it is the hourly update the item
    promises, so the On agent row reads its time and words (`audit verified ` and the line's phrases). A line that verified nothing (`audit_idle`) is no update and stamps nothing. A line whose phrases all rest on a
    recorded event stamps nothing either: that event is in the record already, at its own time and kind, and a line stamped at `now` over it would only move it later. Newest wins when it is applied
    (`last_activity.apply`), so an older line never replaces a newer real event. The words are the live phrases, then the recorded ones that still fit in one short line."""
    if not line or line.get("kind") != KIND_OK:
        return None
    recorded = set(line.get("recorded") or [])
    live = [w for w in (line.get("verified") or []) if w and w not in recorded]
    if not live:
        return None
    words = "audit verified " + ", ".join(live)
    for w in (w for w in (line.get("verified") or []) if w in recorded):      # the recorded phrases follow, whole or not at all: the record keeps one short line (last_activity.MAX_WHAT), and a phrase cut in the middle says nothing
        if len(words) + 2 + len(w) <= _la.MAX_WHAT:
            words += ", " + w
    return _la.audit_signal(words, now)


def stamp(item: dict[str, Any], line: dict[str, Any] | None, now: float) -> bool:
    """Stamp the line as the item's `last_activity` (`stamp_signal`, then `last_activity.apply`: newest wins) → True when the record changed. The record never goes backwards for an audit line: a stored record dated
    ahead of `now` that still reads (within `last_activity.SKEW_S`: a clock stepped back a little, or an event the hub dated just ahead) stays, where `last_activity.record` alone would ignore a time past `now` and
    replace it with the earlier one. A record dated further ahead than that is no record (`last_activity.read`), and is replaced as everywhere."""
    sig = stamp_signal(line, now)
    if sig is None:
        return False
    cur = _la.read(item, now)
    if cur is not None and cur["at"] > sig["at"]:
        return False
    return _la.apply(item, [sig], now)


def idle_why(state: str, others: int, running: int) -> list[str]:
    """Why nothing was verified, one short reason each, from what `due` knows: the mover's pane (`state`: "busy", "idle", "shell", "sleeping" or "" when it could not be read; `others`: the mover's other items on an agent, which is why a busy pane proves nothing of this one),
    the subagents (`running`: how many the mover has running; none of them is tied to this item), and the recorded events (none in the hour: an item that had one would have been verified)."""
    if state == "busy":      # `others` 0 cannot come from `due`: a busy pane with no other item on an agent verifies the item; the branch is left as it is
        pane = "the mover's pane is busy" + (f", but it carries {others} other item{'' if others == 1 else 's'} on {'an agent' if others == 1 else 'agents'}" if others else "")
    elif not state:
        pane = PANE_UNREAD
    else:
        pane = PANE_STATE.get(state, f"the mover's pane is {state}")
    return [pane, SUBAGENT_ELSEWHERE if running else NO_SUBAGENT, NO_EVENT]


def failed_why(item: dict[str, Any], now: float) -> str:
    """The words of a FAIL verdict that is the newest event on the item's tied pull request within the hour, "" otherwise: an idle line names it first, so it does not read as no news."""
    rec = _la.pr_event(item, now)
    return rec["what"] if rec and rec["kind"] == _la.VERDICT_FAIL and now - rec["at"] <= HOUR else ""


def _clause(why: list[str], room: int = WHY_MAX) -> str:
    """` (a; b; c)` for the reasons that fit in `room` (at most `WHY_MAX`) characters (whole reasons, the first ones kept: the first that does not fit ends it), "" for none."""
    kept: list[str] = []
    for w in why:
        if not w or len("; ".join([*kept, w])) > min(room, WHY_MAX):
            break
        kept.append(w)
    return f" ({'; '.join(kept)})" if kept else ""


HINT_MAX = 150      # a fix call longer than this is left off the idle line (a call cut in the middle is no call)
HINT_LEAD = ". The item waits in its words: "


def text(now: float, what: list[str], recorded: list[str] | None = None, why: list[str] | None = None, hint: str = "") -> str:
    """The line: `Audit hh:mm: verified a, b` or `Audit hh:mm: idle, nothing verified`, the time in the instance zone. A line that rests on live states alone (nothing in `recorded`) says so. An idle line may carry `why` (`idle_why`) after those words, `idle, nothing verified (the mover's pane is idle; no subagent …)`: the words themselves never change. `hint`: the update call that sets the wait the item's words state (wait_end.idle_hint), after the reasons, so the line ends on what to write; the reasons give way to it (the stored line keeps 240 characters)."""
    hm = dt.datetime.fromtimestamp(now, _cfg.tz()).strftime("%H:%M")
    if not what:
        head = f"{PREFIX}{hm}: {IDLE}"
        if hint and len(hint) <= HINT_MAX:
            tail = HINT_LEAD + hint
            return head + _clause(why or [], _log.CLIP - len(head) - len(tail) - 3) + tail
        return head + _clause(why or [])
    return f"{PREFIX}{hm}: verified " + ", ".join(what) + ("" if recorded else LIVE_ONLY)


def mover_others(items: dict[str, dict[str, Any]], gid: str, mover: str, same: Any = None) -> list[tuple[str, dict[str, Any], Any, str]]:
    """[(id, item, after_open, mover)] of the mover's other open items (any state): with `gid`, the items a running subagent of the mover may be at work on."""
    eq = same or (lambda a, b: str(a or "").casefold() == str(b or "").casefold())
    out = []
    for g in items:
        if g == gid or items[g].get("status") != "open":
            continue
        try:
            it2, _m2, after2, mover2 = _ac._item_view(items, g)
            if mover2 and eq(mover2, mover):
                out.append((g, it2, after2, mover2))
        except Exception:  # noqa: BLE001  (an item that cannot be read is no other item of the mover's)
            continue
    return out


def ties_of(subs: list[dict[str, Any]], gids: list[str], anchored: dict[str, Any] | None) -> list[set[str]]:
    """For each running subagent, the items among `gids` (the mover's) it is tied to (audit/subagent_tie.py `tied_to`: its description first, its brief only when the description names none of them)."""
    from stackshot.tools import next_report as _nr  # noqa: PLC0415
    cands = {g: (_nr.shown(g), (anchored or {}).get(g, ())) for g in gids}
    return [_tie.tied_to(s, cands) for s in subs]


def due(items: dict[str, dict[str, Any]], gid: str, now: float, env: Any = None, pane: Callable[[str], str] | None = None, same: Any = None,
        subagents: Callable[[str], list[dict[str, Any]]] | None = None, anchored: dict[str, Any] | None = None, queue: dict[str, str] | None = None,
        wait_hint: Callable[[str, dict[str, Any], str], str] | None = None, merging: Callable[[str, Any], str] | None = None) -> dict[str, Any] | None:
    """The line the open item `gid` is owed now (see the module doc), or None. → {"text", "verified" (the phrases), "recorded" (those that rest on a recorded event), "kind" (audit, audit_idle or audit_unknown), "mover", and for an unknown line of the mover's subagents that could not be read "unread": the reader's reason}. `env.is_front(name, project)` says who is a front agent (None reads none as front). `queue` is {item: the item it is queued behind} (`silence.queued`, model/queued.py; None reads it here).
    `subagents(mover)` → the mover's running subagents ([{"text": description and brief, ...}], as `_mover_subagents` gives them from the agent-state snapshot; None reads none; one that raises reads the mover's subagents as unknown), `anchored` {item id: the pull requests ("owner/repo#n") anchored to it}: a subagent counts for the item only when it names
    the item or one of those pull requests. `wait_hint(gid, item, mover)` → the update call that sets the wait the item's words state ("" when they state none; one that raises gives none): an idle line carries it. `merging(gid, anchored pull requests)` → the phrase of a queued pull request of the item ("" none): it verifies the item."""
    item = items.get(gid) or {}
    if item.get("status") != "open":
        return None
    it, meta, after_open, mover = _ac._item_view(items, gid)
    if queue is None:
        queue = _silence.queued(items, now, env, EVERY)      # the mover's other items it is busy on (model/queued.py), over the span a line waits for: `pass_` reads it once for every item
    if not _silence.reading(it, mover, after_open, now, queue.get(gid, "")) or _wt.is_parked(it):
        return None      # not on an agent as the board shows it (a hold, a park, a stored wait, an item queued behind another of its mover's, the owner's or an outsider's move), or on hold
    raw_front = getattr(env, "is_front_or_unread", None) or getattr(env, "is_front", None)      # an env that cannot tell who is front because its registry cannot be read says front (Env.is_front_or_unread), not builder

    def front(who: Any, project: str) -> bool:
        """Is `who` a front agent? None reads none as front. A test that raises reads as front: a front agent's items are never handed on and its busy pane verifies them, so an error leaves the item where it is."""
        if raw_front is None:
            return False
        try:
            return bool(raw_front(who, project))
        except Exception:  # noqa: BLE001
            return True
    if _ho.awaiting_session(it) and not front(mover, str(meta.get("project") or "")):
        return None      # an untaken hand-off to a back agent is the hand-off audit's (a front agent's is checked)
    last = _silence.clock(it, mover)
    if not (last > 0 and now - last >= EVERY):
        return None
    prior = last_line(meta, now)
    if prior is not None and now - prior["at"] < (SLOW_EVERY - SLACK if now - last >= LONG_AFTER else FAST_GAP):
        return None      # a line was written lately, within the gap (a clock that went backwards lands here too: the next line is only delayed)
    mine: list[str] = []          # the mover's other open items
    elsewhere = 0                 # …and how many of them are on an agent as the board shows it (then a busy pane says nothing of this item)
    for g, it2, after2, mover2 in mover_others(items, gid, mover, same):
        mine.append(g)
        try:
            if _silence.reading(it2, mover2, after2, now, queue.get(g, "")) and not _wt.is_parked(it2):
                elsewhere += 1
        except Exception:  # noqa: BLE001
            continue
    is_front = front(mover, str(meta.get("project") or ""))
    subs: list[dict[str, Any]] = []
    readable = True
    unread = ""      # why the mover's subagents could not be read (the reader's own words), for the audit-fault message
    if subagents is not None:
        try:
            subs = [s for s in (subagents(mover) or []) if isinstance(s, dict)]
        except Exception as e:  # noqa: BLE001  (a read error is no proof that nothing runs)
            readable = False
            unread = " ".join(str(e).split())[:200] or e.__class__.__name__
    anch = anchored or {}
    ties = ties_of(subs, [gid, *mine], anch)
    tied_here = readable and any(gid in t for t in ties)
    # a busy pane verifies the item when it is the mover's one item on an agent, or the mover is a front agent (the owner's own session: its items are never handed on, and its pane in a turn is the old, honest claim)
    what, recorded = verified(it, meta, mover, now, pane, same, lambda: tied_here, lambda: is_front or not elsewhere, (lambda: merging(gid, anch.get(gid, ()))) if merging is not None else None)
    if what:
        return {"text": text(now, what, recorded), "verified": what, "recorded": recorded, "kind": KIND_OK, "mover": mover}
    why = ""
    if not readable:
        why = CLAUDE_GONE if _as.NO_PANE in unread else "the mover's subagents could not be read"
    elif any(not t for t in ties) and now - last < UNTIED_S:
        why = "a subagent of the mover is running, not tied to an item"
    if why:      # unknown, not idle: nothing is verified and nothing is stamped, but the item is not marked idle either (audit/hand_idle.py reads `audit_idle` alone), so it is not handed on over a subagent that may be building it
        out = {"text": f"{PREFIX}{dt.datetime.fromtimestamp(now, _cfg.tz()).strftime('%H:%M')}: {why}, nothing verified", "verified": [], "recorded": [], "kind": KIND_UNKNOWN, "mover": mover}
        if not readable:
            out["unread"] = unread
            out["silent"] = now - last      # seconds since the item's last activity: over `HOUR` is what tells the mover (audit_ticks._unread_alarm)
            # the audit's own fault, not the item's: what `unread_run` counts (a subagent that is tied to no item is a real subagent, not a fault)
        return out
    state = ""
    try:
        state = str(pane(mover) or "") if pane is not None else ""      # the same reading `verified` made; one that raises is unknown
    except Exception:  # noqa: BLE001
        pass
    hint = ""
    if wait_hint is not None:
        try:
            hint = str(wait_hint(gid, it, mover) or "")
        except Exception:  # noqa: BLE001  (words that cannot be read give no hint)
            hint = ""
    running = sum(1 for t in ties if t)      # the running subagents, each tied to some other item of the mover's (an untied one made the line unknown above)
    return {"text": text(now, [], [], ([failed] if (failed := failed_why(it, now)) else []) + idle_why(state, elsewhere, running), hint), "verified": [], "recorded": [], "kind": KIND_IDLE, "mover": mover}


def pass_(items: dict[str, dict[str, Any]], now: float, env: Any = None, pane: Callable[[str], str] | None = None, same: Any = None,
          subagents: Callable[[str], list[dict[str, Any]]] | None = None, anchored: dict[str, Any] | None = None,
          wait_hint: Callable[[str, dict[str, Any], str], str] | None = None, merging: Callable[[str, Any], str] | None = None) -> list[tuple[str, dict[str, Any]]]:
    """[(gid, line)] of every open item that is owed a line now, in id order; reads only. An item that cannot be read is left out (the server logs nothing for it: the board's other passes report it)."""
    out: list[tuple[str, dict[str, Any]]] = []
    queue = _silence.queued(items, now, env, EVERY)      # over the span a line waits for, not the board's hour: an item idle 45 minutes beside its mover's active one is queued here, as the board shows it a quarter hour on
    for gid in sorted(items, key=_ac._num):
        if items[gid].get("status") != "open":
            continue
        try:
            line = due(items, gid, now, env, pane, same, subagents, anchored, queue, wait_hint, merging)
        except Exception:  # noqa: BLE001
            continue
        if line is not None:
            out.append((gid, line))
    return out
