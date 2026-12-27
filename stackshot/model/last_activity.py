"""last_activity.py: the item's one "last activity" record, `metadata.last_activity = {"at": epoch seconds, "kind": what sort of activity (KINDS), "what": "short words"}`.

Beside it, `metadata.last_pr_event` (the same shape) keeps the newest event on a tied pull request (PR_KINDS: a push, a verification verdict (a FAIL included, which verifies nothing), a merge, a CI result, a review, a comment), so a later update, step or
state change, which takes the record over, does not hide it from the readers that judge an item by those events (`pr_event`; the hourly audit line, audit/hourly.py). `apply` stores both.

The pure half: no server import, no clock read, no file. Part A of the rule that no item an agent moves goes more than an hour without visible activity: this records the
last visible activity. The home page's On agent rows and the item page show it (ui/render_home.py `act_parts`); no flag and no notice read it yet, a later part does.

The one definition of activity. Something visible happened to the item when:

  a save moved the item (model/progress.py `moved`, the same test, so this adds no second opinion): a step marked done or dropped, a state change (status, phase, the kind
  of a wait, mover, state, needs), a pull request recorded as merged, the item created. A save that is no one's write about the work (progress.moved with real=False) is the server's
  own bookkeeping and counts only by a status or phase change, as it does for progress; or
  a pull request tied to the item had an event: a CI result (failed, or a new head passing), a comment by a person, a review, a merge, a new head commit, a verification verdict (anchors/event_log.py, tied by merge_tie).

What is not activity: a status line that repeats the previous text, or one written by anyone but the item's mover (a new text by the mover is an `update`, below), a reply or a "no change" answer, a note, a message, a bare confirm, a new or reworded step, a description edit; and the server's own
writes about the item, which are not in progress either: a History line (the ladder's, an audit pass's, a merge pass's reason), the ask itself, the step a session or the server
makes for the owner. Those move the `activity` clock (activity.py), which this does not touch, and not this record.

Signals have named kinds, and the record keeps the kind of the newest: `step_done`, `step_dropped`, `state_change`, `pr_merged`, `ci_result`, `review`, `comment`, `commit`, `verdict`, `verdict_fail` (stamped today: the
progress signals of a save and the events of a tied pull request), `audit` (stamped by the hourly audit line, audit/hourly.py `stamp_signal`, when the line verified something: a pane in a turn, a subagent running; its `what` is "audit verified …"; a line that verified nothing stamps nothing),
and `update` (a mover's own status write whose text differs from the previous status text: `update_signal` is the test, `update_signals` finds the writes of a save, and service/writes.py stamps it when the writer is the item's mover; its `what` is the short text itself).
A reply that says nothing changed is no `update` (same text as before), a status written by anyone but the mover is none, and the ladder's and the server's own lines are none of these kinds.

Newest wins: a candidate replaces the stored record only when it is strictly later; a record never goes back. A candidate that is torn (no time, no words, a time that is not a number or is past MAX_AT, a kind that is none of KINDS)
is skipped. The caller passes `now`; a candidate time after it is read as `now`.

How a page reads the record (the On agent rows and the item page, model/last_activity.py `age_s`, `band`): the age is the time since `at`, taken at render and by the page script after; a band by that age: `ok` under
BAND_WARN_S (45 minutes), `warn` from there up to and including BAND_BAD_S (1 hour: exactly an hour is still amber), `bad` only past an hour (strictly more than 60 minutes). An item with no record has no age here and nothing is made up for it.
A stored time ahead of the reader's clock by more than SKEW_S (the window an event's own time is allowed, anchors/event_log.py AHEAD_S) is not a time that happened: the reader (`read`, `at`, `age_s` given a `now`) treats it as
no record, never as "0 minutes ago"; one ahead by less is a skew of clocks and reads as just now. A time that is not a number (a bool, a string) is torn, whatever it spells.

A `commit` is the pull request's head commit changing: GitHub sends no push notification, so the hub's GitHub receiver notices the new head sha in the pull request read it already makes. Seen live it is stamped at the time
the hub saw it (a push of an old commit, or a commit whose author clock is off, still happened now); seen after the hub was away it is stamped at the commit's committer date, so downtime does not shift it, and at the time seen
when that date cannot be read. A force-push to an older commit is a push like any other."""
from __future__ import annotations

import math
import re
import unicodedata
from typing import Any, Iterable

from stackshot.model import progress as _progress
from stackshot.model import steps as _steps
from stackshot.core.text import one_line
from stackshot.model.item import is_open

FIELD = "last_activity"
PR_FIELD = "last_pr_event"      # the newest event on a tied pull request, whatever came after it
PROGRESS_FIELD = "last_progress"      # the newest REAL progress (PROGRESS_KINDS), whatever came after it: the stalled top-priority alarm (waits/stall_alarm.py) reads it
MAX_WHAT = 80         # characters of the words kept
MAX_STEPS_NAMED = 3   # steps named in one save's words
MAX_AT = 32503680000.0  # the latest time kept (the start of year 3000): a time past it (a count of milliseconds, say) is torn, because no clock and no date reader can take it
BAND_WARN_S = 45 * 60   # the age from which a row's activity reads "quiet" (amber)
BAND_BAD_S = 60 * 60    # the age past which it reads "idle over 1 h" (red): strictly more than this; exactly this is still amber
SKEW_S = 3600.0         # how far ahead of the reader's clock a stored time may stand and still read as just now (anchors/event_log.py AHEAD_S, the window a hub event's own time is allowed); further ahead it is no record
OK, WARN, BAD = "ok", "warn", "bad"

# The named kinds of signal. All of them are stamped today.
STEP_DONE, STEP_DROPPED, STATE_CHANGE, PR_MERGED, CI_RESULT, REVIEW, COMMENT, COMMIT = "step_done", "step_dropped", "state_change", "pr_merged", "ci_result", "review", "comment", "commit"
VERDICT, VERDICT_FAIL = "verdict", "verdict_fail"
PR_OPENED = "pr_opened"
UPDATE, AUDIT = "update", "audit"
STAMPED = (STEP_DONE, STEP_DROPPED, STATE_CHANGE, PR_MERGED, PR_OPENED, CI_RESULT, REVIEW, COMMENT, COMMIT, VERDICT, VERDICT_FAIL, AUDIT, UPDATE)
KINDS = frozenset(STAMPED)
PR_KINDS = frozenset({CI_RESULT, REVIEW, COMMENT, PR_MERGED, PR_OPENED, COMMIT, VERDICT, VERDICT_FAIL})      # the signals that are an event on a tied pull request
PR_VERIFIED = PR_KINDS - {VERDICT_FAIL}      # …those that are work seen going on: a FAIL verdict is an event, but it verifies nothing and no build is in flight for it

# The kinds of a tied pull request's events as anchors/event_log.py files them, the signal each is, and the words each is given.
PROGRESS_KINDS = frozenset({STEP_DONE, PR_OPENED, PR_MERGED, COMMIT, VERDICT})      # REAL progress: a step marked done, a pull request opened or merged, a commit on a tied pull request, a verification that passed. Not a confirm, a next or work-line edit, a note, a CI result, a comment, a review, an audit line or a state change

PR_SIGNAL = {"opened": PR_OPENED, "ci_failed": CI_RESULT, "ci_passed": CI_RESULT, "comment": COMMENT, "review": REVIEW, "merged": PR_MERGED, "commit": COMMIT, "verdict": VERDICT, "verdict_fail": VERDICT_FAIL}
PR_WORDS = {"opened": "PR {n} opened", "ci_failed": "CI failed on PR {n}", "ci_passed": "CI passing on PR {n}", "comment": "comment on #{n}", "review": "review on PR {n}", "merged": "PR {n} merged", "commit": "commit on PR {n}",
            "verdict": "verdict on PR {n}", "verdict_fail": "verdict FAIL on PR {n}, not verified"}

_PR_NUMBER = re.compile(r"#(\d+)\s*$")


def _meta(item: dict[str, Any] | None) -> dict[str, Any]:
    m = (item or {}).get("metadata")
    return m if isinstance(m, dict) else {}


def _words(v: Any) -> str:
    """One line of at most MAX_WHAT characters: control and format characters (a newline, an escape, a zero-width mark) become spaces, runs of spaces one."""
    text = "".join(" " if unicodedata.category(ch)[0] == "C" else ch for ch in str(v or ""))
    return " ".join(text.split())[:MAX_WHAT]


def clean(c: Any, now: float | None = None) -> dict[str, Any] | None:
    """A signal as {"at": float, "kind": str, "what": str}, None for one that is torn: not a dict, a kind that is none of KINDS, a time that is not a number (a bool or a string is none, whatever it spells), no finite positive
    time no later than MAX_AT, no words. A time after `now` (when given) is read as `now`."""
    if not isinstance(c, dict):
        return None
    raw = c.get("at")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):      # True is 1.0 and "123" is 123.0 to float(): neither is a time that was written
        return None
    try:
        at = float(raw)
    except (OverflowError, ValueError):
        return None
    what = _words(c.get("what"))
    kind = c.get("kind")
    if not what or not isinstance(kind, str) or kind not in KINDS or not math.isfinite(at) or at <= 0 or at > MAX_AT:      # a kind that is a list or a dict is torn, not a crash (it cannot be looked up in a set)
        return None
    return {"at": min(at, now) if now is not None else at, "kind": kind, "what": what}


def read(item: dict[str, Any] | None, now: float | None = None) -> dict[str, Any] | None:
    """The stored record of an item, None when it has none or it is torn. With `now`, a record stamped more than SKEW_S ahead of it is none too (a time that did not happen; a clock that jumped)."""
    r = clean(_meta(item).get(FIELD))
    return None if r is not None and now is not None and r["at"] > now + SKEW_S else r


def at(item: dict[str, Any] | None, now: float | None = None) -> float:
    """When the item last had visible activity, 0 when no record is stored (an item from before the record, or one with none yet; with `now`, one stamped further ahead than SKEW_S counts as none)."""
    r = read(item, now)
    return r["at"] if r else 0.0


def pr_event(item: dict[str, Any] | None, now: float | None = None) -> dict[str, Any] | None:
    """The newest event on a tied pull request the item holds, None when it holds none: `metadata.last_pr_event`, or the record itself when that is one (stamped before the field existed). With `now`, one
    dated after it has not happened and is left out."""
    found = [r for r in (clean(_meta(item).get(PR_FIELD)), read(item)) if r and r["kind"] in PR_KINDS and (now is None or r["at"] <= now)]
    return max(found, key=lambda r: r["at"], default=None)


def progress(item: dict[str, Any] | None, now: float | None = None) -> dict[str, Any] | None:
    """The item's last REAL progress (PROGRESS_KINDS): `metadata.last_progress`, None when it has none or a torn one; with `now`, one dated more than SKEW_S ahead of it is none."""
    r = clean(_meta(item).get(PROGRESS_FIELD))
    return r if r is not None and r["kind"] in PROGRESS_KINDS and not (now is not None and r["at"] > now + SKEW_S) else None


def age_s(item: dict[str, Any] | None, now: float) -> float | None:
    """Seconds since the item's last activity, None when it has no record (the caller keeps its old age and draws no activity line), and none when the record is stamped more than SKEW_S ahead of `now`. A record
    ahead by no more than that is a skew of clocks and reads as just now (0)."""
    r = read(item, now)
    return max(0.0, now - r["at"]) if r else None


def band(seconds: float) -> str:
    """The color band of an age: OK under 45 minutes, WARN from 45 minutes up to and including an hour, BAD only past an hour (strictly more than 60 minutes: exactly an hour is amber). The lower bound belongs to the
    worse band (45 minutes is amber). The page script (ui/render_js.py _LACT_JS) reads the same two bounds in seconds."""
    return BAD if seconds > BAND_BAD_S else WARN if seconds >= BAND_WARN_S else OK


def age_band(rec: dict[str, Any], now: float) -> tuple[float, str]:
    """(seconds since the record's activity, its band) for a record `read` gave. The ONE place the board's red label and the passes that act on it take an age: whole seconds (the value the row's data-at carries, which the
    page script bands too), so the server and the page cannot differ at the boundary."""
    sec = max(0.0, now - float(int(rec["at"])))
    return sec, band(sec)


def red(item: dict[str, Any] | None, now: float) -> bool:
    """Is the item's activity red (`BAD`) on the board: it has a record and the record is older than an hour? The label (ui/render_home.py `act_parts`) and the idle hand-over (audit/hand_idle.py) both read it through `age_band`."""
    rec = read(item, now)
    return rec is not None and age_band(rec, now)[1] == BAD


def band_of(rec: dict[str, Any], now: float) -> str:
    """The band the row draws for a stored record at `now`: the age from the record's whole seconds (the value the page's data-at carries), banded by `band`. The red-minutes count reads it; the home row bands the same whole-second age."""
    return band(max(0.0, now - float(int(rec["at"]))))


def is_red(item: dict[str, Any] | None, now: float) -> bool:
    """Does the item's activity line read "idle over 1 h" (the BAD band)? False for an item with no usable record. Says nothing of whether the item is on an agent: the caller's list decides that (audit/red_minutes.py)."""
    rec = read(item, now)
    return rec is not None and band_of(rec, now) == BAD


def signal(kind: str, at: Any, what: Any = "") -> dict[str, Any] | None:
    """A signal of a named kind at a time, None when it is torn (an unknown kind, a bad time, no words). `what` is the words; for `update` and `audit` it is the short text itself."""
    return clean({"at": at, "kind": kind, "what": what})


def pr_what(kind: str, n: int) -> str:
    """The words for an event of kind `kind` (event_log's kinds) on pull request `n`, "" for a kind that is no activity."""
    w = PR_WORDS.get(kind)
    return w.format(n=int(n)) if w and int(n) > 0 else ""


def pr_candidate(kind: str, n: int, ts: Any, now: float) -> dict[str, Any] | None:
    """The signal for one event of a tied pull request, as the event log holds it (its kind, number and the time the hub saw it); None for a kind that is no activity or a torn time."""
    sig = PR_SIGNAL.get(kind)
    return clean({"at": ts, "kind": sig, "what": pr_what(kind, n)}, now) if sig else None


def update_signal(previous: Any, text: Any, at: Any) -> dict[str, Any] | None:
    """The `update` signal for a mover's status write: its text is the words, but only when it differs from the previous status text (compared as words, case and spacing aside). The same text again
    ("no change" said twice), a blank one and a torn time give None: that is no update. `update_signals` applies it to a save; service/writes.py stamps it."""
    now_t, was = one_line(text), one_line(previous)
    if not now_t or now_t.casefold() == was.casefold():
        return None
    return signal(UPDATE, at, now_t)


def update_signals(before: dict[str, Any] | None, after: dict[str, Any] | None, now: float) -> list[dict[str, Any]]:
    """The `update` signals of one save: for each open step of `after` (an item's metadata) whose status line carries text that differs from the status text that step had in `before`, the `update_signal`
    at `now`. A first status on a step that already existed (with no status line yet) counts, whatever other steps said before it (statuses are a few words and are reused from stage to stage). The same text again, a status
    moved to another state with its text unchanged, a cleared status, a step that is no longer open and a step that was only reworded are none: a step is found by its words, so a reworded step is not among the steps of `before`
    at all, and its status text is compared with every status text the same session had in `before`; a text that session already had is no new text. Input that is not an item's metadata (not a dict, `steps` not a list) gives none.
    Pure: whose write it was is the caller's test (service/writes.py: the item's mover, a real write)."""
    if not isinstance(after, dict) or (before is not None and not isinstance(before, dict)):
        return []
    present: set[str] = set()      # every step of `before`, with a status line or without
    old: dict[str, str] = {}
    had: dict[str, set[str]] = {}
    for s in _steps._valid((before or {}).get("steps")):
        k = _steps.key(s["text"])
        present.add(k)
        t = _steps.tag_of(s)
        if t is not None:
            old[k] = t["text"]
            had.setdefault(_steps.opener(s["text"]).casefold(), set()).add(" ".join(t["text"].split()).casefold())
    out: list[dict[str, Any]] = []
    for s in _steps._valid(after.get("steps")):
        t = _steps.tag_of(s) if s["status"] == _steps.OPEN else None
        if t is None:
            continue
        k = _steps.key(s["text"])
        if k not in present and " ".join(t["text"].split()).casefold() in had.get(_steps.opener(s["text"]).casefold(), set()):
            continue      # a reworded step (not a step of `before`) keeping a status its session already had
        sig = update_signal(old.get(k), t["text"], now)
        if sig is not None:
            out.append(sig)
    return out


def audit_signal(verified: Any, at: Any) -> dict[str, Any] | None:
    """The `audit` signal for a line the audit wrote saying what it verified (a pane in a turn, a subagent running, a commit, a review or CI on the pull request); the words are that short text. The hourly
    line stamps it (audit/hourly.py `stamp_signal`). A line that verified nothing is no signal."""
    return signal(AUDIT, at, verified)


def _pr_of(key: str) -> str:
    m = _PR_NUMBER.search(str(key))
    return m.group(1) if m else ""


def _step_signal(after: dict[str, Any], added: Iterable[tuple[str, str]], now: float) -> dict[str, Any] | None:
    """One signal for the steps just marked: "step 3 done", or several in one phrase ("step 1 done, step 3 dropped", the first three named); its kind is that of the last step named."""
    want = set(added)
    out: list[tuple[int, str]] = []
    for i, s in enumerate(_meta(after).get("steps") or [], 1):
        if isinstance(s, dict) and (_progress._norm(s.get("text")), str(s.get("status"))) in want:
            out.append((i, str(s.get("status"))))
    if not out:
        return None
    words = ", ".join(f"step {i} {st}" for i, st in out[:MAX_STEPS_NAMED]) + (f" (+{len(out) - MAX_STEPS_NAMED})" if len(out) > MAX_STEPS_NAMED else "")
    return clean({"at": now, "kind": STEP_DROPPED if out[-1][1] == _progress.DROPPED else STEP_DONE, "what": words})


def _state_words(before: dict[str, Any], after: dict[str, Any], real: bool) -> str:
    """"state: waiting" for what changed in progress.state_of, the first that differs in this order: the phase (alive or waiting), the state, the status, the mover, the needs."""
    stored = "phase" in _meta(before)
    b, a = _progress.state_of(before, stored, real), _progress.state_of(after, stored, real)
    # state_of order: status, phase, waits_on, mover, state, needs
    if b[1] != a[1] or b[2] != a[2]:
        return f"state: {a[1] or 'alive'}" + (f" ({a[2]})" if a[2] else "")
    if b[4] != a[4]:
        return f"state: {a[4] or 'none'}"
    if b[0] != a[0]:
        return f"state: {a[0] or 'none'}"
    if b[3] != a[3]:
        return "mover changed"
    if b[5] != a[5]:
        return "needs changed"
    return "state changed"


def _merge_words(before: dict[str, Any], after: dict[str, Any]) -> str:
    keys = sorted(_progress.merges(after) - _progress.merges(before))
    nums = [n for n in (_pr_of(k) for k in keys) if n]
    return ", ".join(f"PR {n} merged" for n in nums[:MAX_STEPS_NAMED]) if nums else "PR merged"


def save_signals(before: dict[str, Any] | None, after: dict[str, Any], now: float, real: bool = True) -> list[dict[str, Any]]:
    """The signals of what one save did that is visible activity, [] when it did none. It asks progress.moved, so the definition of a step, a state change and a merge is progress's own. A save
    that creates the item is a `state_change` ("created")."""
    flags = _progress.moved(before, after, real)
    if not flags:
        return []
    if before is None:
        return [s for s in (clean({"at": now, "kind": STATE_CHANGE, "what": "created"}),) if s]
    out: list[dict[str, Any] | None] = []
    if "step" in flags:
        out.append(_step_signal(after, _progress.marks(after) - _progress.marks(before), now))
    if "state" in flags:
        out.append(clean({"at": now, "kind": STATE_CHANGE, "what": _state_words(before, after, real)}))
    if "merged" in flags:
        out.append(clean({"at": now, "kind": PR_MERGED, "what": _merge_words(before, after)}))
    return [s for s in out if s]


def record(item: dict[str, Any] | None, events: Iterable[Any] = (), now: float | None = None) -> dict[str, Any] | None:
    """The item's last activity: the newest of the stored record and the signals `events` ({"at", "kind", "what"}: a save's visible activity, a tied pull request's event, and in later parts an update or an audit line), None when there is nothing.
    A candidate replaces the stored record only when strictly later; of candidates at the same time the last given wins. A torn candidate is skipped. A stored record dated after `now` (given) is ignored."""
    best = read(item)
    if best is not None and now is not None and best["at"] > now:
        best = None      # a stored time ahead of the clock (it jumped forward once) is not a time that happened: it would block every later signal, so a later signal replaces it
    top: dict[str, Any] | None = None
    for e in events or ():
        c = clean(e, now)
        if c is not None and (top is None or c["at"] >= top["at"]):
            top = c
    if top is not None and (best is None or top["at"] > best["at"]):
        best = top
    return best


def apply(item: dict[str, Any], events: Iterable[Any] = (), now: float | None = None) -> bool:
    """Store the newest of the stored record and `events` in `metadata.last_activity`, and the newest tied pull request event among them in `metadata.last_pr_event` when later than the one the item holds (it
    may be older than the record: a push the hub reports after the mover's update). → True when either field changed (a candidate that is not later changes nothing, so a repeat is no write)."""
    meta = item.get("metadata")
    if not isinstance(meta, dict):
        return False
    events = list(events or ())
    held = pr_event(item, now)      # before the record is replaced
    top = max((c for c in (clean(e, now) for e in events) if c and c["kind"] in PR_KINDS), key=lambda c: c["at"], default=None)
    changed = False
    if top is not None and (held is None or top["at"] > held["at"]):
        meta[PR_FIELD] = top
        changed = True
    real = max((c for c in (clean(e, now) for e in events) if c and c["kind"] in PROGRESS_KINDS), key=lambda c: c["at"], default=None)
    held_real = progress(item, now)
    if real is not None and (held_real is None or real["at"] > held_real["at"]):
        meta[PROGRESS_FIELD] = real
        changed = True
    new = record(item, events, now)
    if new is not None and meta.get(FIELD) != new:
        meta[FIELD] = new
        changed = True
    return changed


def stamp(item: dict[str, Any], before: dict[str, Any] | None, now: float, real: bool = True, extra: Iterable[Any] = ()) -> bool:
    """Apply one save: the signals it made (save_signals) become the record when later (and a merge among them the pull request event, `apply`). `extra` are further signals of the same save the caller found (the mover's `update`, `update_signals`); they come first, so of signals at the same time a
    progress signal wins over them (the last given wins). Only an open item has one. → True when a field changed."""
    if not is_open(item):
        return False
    sigs = [*extra, *save_signals(before, item, now, real)]
    return bool(sigs) and apply(item, sigs, now)
