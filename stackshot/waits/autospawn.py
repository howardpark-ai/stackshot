"""autospawn.py: when an idle item gets a scoped engineer. The pure half: no server import, no clock read, no file. service/autospawn.py reads the boards, asks sala and writes the log; this module decides.

The rule (stage 1 of the scoped engineer auto-spawn; the plan is kept on the owner's dev board): an open p1 or p2 item its project's lead moves, with no real progress for
[autospawn] idle_minutes (60) (`last_activity.PROGRESS_KINDS`: a step done, a pull request opened or merged, a commit, a passed verification; not a confirm, a next or work-line edit), while that lead holds more than
[autospawn] busy_over (6) STARTED items across every board (an open item the lead moves and has started: `audit/hand_idle.started_reason`), and with no scoped engineer on it, gets ONE request to sala for a scoped
engineer. The server counts the caps before it asks: [autospawn] per_project (3) and total (9) engineers at once, an engineer asked for and still pending counting like a running one; one pass raises at most [autospawn] per_pass (2) requests. The feature is off unless [autospawn] enabled = true.

sala's answer is its exit code (OUTCOMES, sala's interface 42): 0 spawned, 2 a wrong shape (a defect of the request), 10 the door is closed (fails closed), 11 over sala's own cap, 12 the item already has an auto engineer,
13 the lead is not on the project's agents map, 14 the lead has no lane row, 15 no free engineer name; anything else (1, 3, no answer, 127) is `failed`. A call that did not end in time is STUCK, not a code of sala's."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

MINUTES = 60.0          # [autospawn] idle_minutes: no real progress for this long
BUSY_OVER = 6           # [autospawn] busy_over: the lead holds more than this many STARTED items
PER_PROJECT = 3         # [autospawn] per_project: scoped engineers at once on one project's items (beyond the lead)
TOTAL = 9               # [autospawn] total: scoped engineers at once; three projects can each reach per_project
PER_PASS = 2            # [autospawn] per_pass: requests to sala one pass (one minute) may raise; the rest wait for the next pass
GAP = 3600.0            # a refused or closed-door item is asked again at most once in this long
PENDING_RETRY = 300.0   # a stuck spawn (a call that did not end in time) is asked once more after this long
NEVER_UP = 1800.0       # an engineer asked for this long ago with no live session gives up its place (exit 0 only says the start was queued)
PRIORITIES = ("p1", "p2")
SALA_TIMEOUT = 30.0     # [autospawn] sala_timeout: seconds one `sala op spawn` may take (a longer call is a stuck one)
STUCK = -1              # the private code of a call that did not end in sala_timeout: none of sala's (its exit codes are 0 to 255)


@dataclass(frozen=True)
class Outcome:
    kind: str           # the word the log carries
    active: bool        # an engineer now works on the item (counts toward the caps while the item is open)
    retry: float | None # ask again after this many seconds; None: not again
    escalate: bool      # a lead gets one message about it (service/autospawn.py `escalate`)


OUTCOMES: dict[int, Outcome] = {
    0: Outcome("spawned", True, None, False),
    2: Outcome("refused", False, None, True),           # sala read the request as the wrong shape: a defect of ours, never asked again
    10: Outcome("door_off", False, GAP, False),         # sala's door is closed: fail closed, ask again in an hour
    11: Outcome("cap_reached", False, GAP, True),       # over sala's own cap (its default is lower than ours)
    12: Outcome("exists", True, None, False),           # sala holds an auto engineer for this item already: recorded as active
    13: Outcome("refused", False, GAP, True),           # the lead is not on the project's agents map: sala cannot place the engineer
    14: Outcome("refused", False, GAP, True),           # the lead has no lane row
    15: Outcome("refused", False, GAP, True),           # no free engineer name
    STUCK: Outcome("pending", False, PENDING_RETRY, False),  # asked, no answer: once more, then escalated
}
OTHER = Outcome("failed", False, GAP, False)            # sala missing or any other exit (1, 3, ...): logged, asked again in an hour


def outcome(code: int | None) -> Outcome:
    return OUTCOMES.get(STUCK if code is None else code, OTHER)


def minutes(raw: Any, default: float = MINUTES) -> float:
    """A positive number from the setting, else `default`."""
    try:
        v = float(raw)
        return v if v > 0 else default
    except (TypeError, ValueError):
        return default


def count(raw: Any, default: int) -> int:
    """A whole number of at least 1 from the setting, else `default` (a bool is no number)."""
    if isinstance(raw, bool):
        return default
    try:
        v = int(raw)
        return v if v >= 1 else default
    except (TypeError, ValueError):
        return default


def live(rec: dict[str, Any] | None) -> bool:
    """Does this record's engineer count toward the caps: one running (active) or one asked for and still pending (a stuck call; it may yet appear)."""
    return bool(rec) and bool(rec.get("active") or rec.get("code") == STUCK)


def no_session(rec: dict[str, Any], alive: bool | None, now: float) -> bool:
    """Has this active record's place come free: NEVER_UP past the request and its session is known not to be live (`alive` None, liveness unread, frees nothing)."""
    return bool(rec.get("active")) and alive is False and now - float(rec.get("at") or 0) >= NEVER_UP


def refusable(*words: str) -> bool:
    """A project key, lead or item id that starts with `-` would read as an option on the spawn command line: it is refused before any request."""
    return any(w.lstrip().startswith("-") for w in words)


def idle(prog_at: float, since: float, now: float, mins: float) -> bool:
    """No real progress for `mins` minutes, counted from the later of the last progress and `since` (when the pass first saw the item in scope for this mover)."""
    base = max(float(prog_at or 0), float(since or 0))
    return base > 0 and now - base >= mins * 60.0


def busy(open_count: int, over: int) -> bool:
    return open_count > over


def cap_hit(in_project: int, in_total: int, per_project: int, total: int) -> str:
    """"" when one more engineer fits, else the cap in words ("project": the project's own cap, "total": the whole board's)."""
    if in_project >= per_project:
        return f"the project already has {in_project} scoped engineer(s) (cap {per_project} per project)"
    if in_total >= total:
        return f"{in_total} scoped engineers already run (cap {total} in total)"
    return ""


def due(rec: dict[str, Any] | None, now: float) -> bool:
    """May the item be asked about now: never asked, or its last answer allows a retry that has come (a stuck call once more, not twice)."""
    if not rec:
        return True
    if rec.get("active"):
        return False
    o = outcome(rec.get("code"))
    if o.retry is None:
        return False
    if o.kind == "pending" and int(rec.get("tries") or 0) >= 2:
        return False
    return now - float(rec.get("at") or 0) >= o.retry


def asked(rec: dict[str, Any] | None) -> bool:
    """An engineer asked for and still pending (a stuck call; it may yet appear): live but not yet running."""
    return live(rec) and not (rec or {}).get("active")


def counts_line(row: dict[str, Any]) -> str:
    """One builder's counts as one line of key=value words, for a session to read: the started items it holds, the cap they are read against, the engineers asked for and the engineers running."""
    return (f"autospawn builder={row['builder']} started={row['started']} cap={row['cap']} asked={row['asked']} running={row['running']} "
            f"per_project={row['per_project']} total={row['total']}")
