"""config_audit.py: the [audit] settings, read one by one (`audit_*`), the audit's default names and limits, and the sender test `is_audit_sender`.

Moved out of config.py so that a change to an audit setting edits this file and not the one every program reads. config.py keeps the names as
plain imports, so every caller still reads them off the config module.

Every read goes through the config module at the call (`_get`, and `from stackshot.core import config as _c` inside `audit_summary_to`), so a
patched `config.get` or `config.CFG` reaches these functions as it reached the old ones, and nothing here copies CFG, which a reload rebinds. The
import is inside the functions because config.py imports this module while it is still loading. No statement of this module runs anything at import.
"""
from __future__ import annotations

import re
from typing import Any


def _get(*keys: str) -> Any:
    from stackshot.core import config as _c      # at the call: config imports this module, and a patched config.get or config.CFG must reach these reads
    return _c.get(*keys)


def _raw(key: str) -> Any:
    """[audit] key as written, None when unset. config.py declares the key and its default (`Setting`)."""
    return _get("audit", key)


AUDIT_AGENT = "my-audit"
AUDIT_SENDER = "stackshot audit"      # the label the audit's cue, findings and held notes are sent as (audit_run.SENDER)
AUDIT_PROJECT = "demo/board"
AUDIT_AT = "05:00"


def audit_enabled() -> bool:
    """[audit] enabled: the daily board audit (audit.py). true = install.sh installs its timer and
    the server answers POST /audit/now with a cue to [audit] agent; false (the default) = no timer, and a cue is refused (404)."""
    from stackshot.core import config as _c
    return _c.AUDIT_ENABLED_SETTING.value()


def is_audit_sender(who: Any) -> bool:
    """Is this sender label the audit's own: AUDIT_SENDER, or the [audit] agent's name? A label may carry a uuid suffix or a script's "(a script on <machine>)" (`name (…)`) or a bracketed tag (`name [abc]`):
    only the name before it counts, and it must equal one of the two exactly (a label that merely contains them is not the audit's). A session id is no label: the caller resolves it to the session's name first
    and asks again. The router's want for a background agent and the message tool's both ask this, on the raw label (a script's label is blanked for other tests), so the two cannot drift."""
    name = re.split(r"\s*[(\[]", str(who or "").strip(), maxsplit=1)[0].strip().casefold()
    return bool(name) and name in {AUDIT_SENDER.casefold(), audit_agent().casefold()}


def _board(field: str) -> str:
    """The agent the board's own record names for `field` (core/board_fields.py); "" when it names none."""
    from stackshot.core import board_fields as _bf      # at the call, as _get does
    return _bf.get(field)


def audit_agent() -> str:
    """The Claude Code session that runs the audit and writes its run record; a cue is pushed to it: [audit] agent when the settings still name one, else the board's audit agent (the record's `board` section,
    `project.py board-set audit_agent NAME`). Default "my-audit"."""
    from stackshot.core import config as _c
    return _c.AUDIT_AGENT_SETTING.value() or _board("audit_agent") or AUDIT_AGENT


def audit_project() -> str:
    """[audit] project: the project sala's Agents tab files the audit timer under (<scope>/<project>; install.sh puts it in the unit's X-Project line). Default "demo/board"."""
    from stackshot.core import config as _c
    return _c.AUDIT_PROJECT_SETTING.value()


def audit_at() -> list[str]:
    """[audit] at: the times of day of the scheduled audit, each "HH:MM" in the [instance] timezone, sorted and without repeats (the timer's
    OnCalendar lines and audit.next_run). The key takes one "HH:MM" string (a run a day, as it always did) or a list of them (a run at each
    time). An entry that is not a time of day is left out; with none left, the default ["05:00"]."""
    v = _raw("at")
    out = set()
    for x in (v if isinstance(v, (list, tuple)) else [v]):
        m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(x or "").strip())
        if m:
            out.add(f"{int(m.group(1)):02d}:{m.group(2)}")
    return sorted(out) or [AUDIT_AT]


def audit_hourly() -> bool:
    """[audit] at = "hourly" (or a list that holds "hourly"): the audit runs at the top of every hour, over every board of the registry (audit/all_boards.py), instead of at times of day."""
    v = _raw("at")
    return any(str(x or "").strip().lower() == "hourly" for x in (v if isinstance(v, (list, tuple)) else [v]))


def audit_times() -> list[str]:
    """What the timer's OnCalendar lines are made of, one per entry: ["*:00"] for the hourly audit, else the times of `audit_at`."""
    return ["*:00"] if audit_hourly() else audit_at()


def audit_registry_on() -> bool:
    """Does a run the registry-level unit makes (STACKSHOT_AUDIT_REGISTRY=1, audit/all_boards.py) cover this board? Yes unless its own [audit] enabled says false: a board made by `board-create` carries no [audit] table and is audited."""
    return _raw("enabled") is not False


AUDIT_MODES = ("script", "agent")
AUDIT_ORPHAN_MODES = ("apply", "report", "off")
AUDIT_WAIT_END_MODES = ("fix", "ask", "off")
AUDIT_WAIT_END_SETTLE_MINUTES = 60.0      # an item last written less than this long ago is left to its mover before the wait-end rule fixes anything (wait_end.py)
AUDIT_MAX_CALLS = 40
AUDIT_MAX_MINUTES = 100
AUDIT_MAX_MINUTES_CEIL = 110      # the unit's TimeoutStartSec is 2 h; a longer setting reads as this
AUDIT_THRESHOLD = 5
AUDIT_REMIND_HOURS = 6.0               # a ten-minute finding nobody answered is sent again this long after its last send (audit_run.split_sent)
AUDIT_FRONT_STEP_MOVE_HOURS = 3.0      # a front agent's step that stays stuck-elsewhere this long moves to the item's mover (front_step.py)
AUDIT_BUILDER = "my-engineer"
AUDIT_MAIN = "my-main"


def audit_mode() -> str:
    """[audit] mode: who runs the audit. "script" (the default) = audit_run.py reads the board in code and makes one `claude -p` call per suspect item; "agent" = the old way,
    one cue line pushed to the audit agent ([audit] agent). Switching back to "agent" is the rollback; a value that is neither reads as the default."""
    v = str(_raw("mode") or "").strip().lower()
    from stackshot.core import config as _c
    return v if v in AUDIT_MODES else _c.AUDIT_MODE_SETTING.default


def _audit_int(key: str, default: int, low: int = 0) -> int:
    v = _raw(key)
    try:
        n = int(v)
    except (TypeError, ValueError):
        return default
    return n if isinstance(v, (int, str)) and not isinstance(v, bool) and n >= low else default


def audit_max_calls() -> int:
    """[audit] max_calls: the most model calls one script run makes (one per suspect item, one at a time); the suspects past it wait for the next run. Default 40; 0 = no call."""
    return _audit_int("max_calls", AUDIT_MAX_CALLS)


def audit_max_minutes() -> int:
    """[audit] max_minutes: the wall-clock a script run may spend on model calls; once this many minutes have passed since the run started, no new call is begun (the suspects left wait for the
    next run) and the record says so. Default 100, kept under the audit unit's 2 h TimeoutStartSec: a value above 110 reads as 110, one below 1 as the default."""
    return min(_audit_int("max_minutes", AUDIT_MAX_MINUTES, 1), AUDIT_MAX_MINUTES_CEIL)


def audit_threshold() -> int:
    """[audit] threshold: a run that finds at least this many findings of one check sends the builder one message naming the check and the items. Default 5; a value below 1 reads as the default."""
    return _audit_int("threshold", AUDIT_THRESHOLD, 1)


def audit_front_step_move_hours() -> float:
    """[audit] front_step_move_hours: how many hours a step held by a front agent (or a retired session) may stay the first open step of an item another session moves, with the stuck-elsewhere finding up, before the
    ten-minute filing pass rewords it to the item's mover (front_step.py). Default 3; 0 = never moves one (the clocks are not kept either). A number (an integer or a decimal); anything else, a negative number or a boolean reads as the default."""
    v = _raw("front_step_move_hours")
    if isinstance(v, bool) or v is None or v == "":
        return AUDIT_FRONT_STEP_MOVE_HOURS
    try:
        n = float(v)
    except (TypeError, ValueError):
        return AUDIT_FRONT_STEP_MOVE_HOURS
    return n if n >= 0 and n == n and n != float("inf") else AUDIT_FRONT_STEP_MOVE_HOURS


def audit_remind_hours() -> float:
    """[audit] remind_hours: how many hours a finding of the ten-minute passes that its item has not answered (no write since) waits before it is sent again, in words that mark it as a later try, up to
    audit_run.REMIND_TRIES sends and then once to the project's builder as unmoved. Default 6; 0 = once only, as before. A number; anything else, a negative number or a boolean reads as the default."""
    v = _raw("remind_hours")
    if isinstance(v, bool) or v is None or v == "":
        return AUDIT_REMIND_HOURS
    try:
        n = float(v)
    except (TypeError, ValueError):
        return AUDIT_REMIND_HOURS
    return n if n >= 0 and n == n and n != float("inf") else AUDIT_REMIND_HOURS


def audit_wait_end() -> str:
    """[audit] wait_end: what the ten-minute filing pass does with an open item whose next line waits for something nothing tells the item has happened (wait_end.py): "fix" (the default) sets the wait the
    line names where the server can (after, an event wait, an anchor wait, a step proof) and asks the mover about the rest, "ask" only asks the mover, "off" makes no such check. Anything else reads as the default."""
    v = str(_raw("wait_end") or "").strip().lower()
    from stackshot.core import config as _c
    return v if v in AUDIT_WAIT_END_MODES else _c.AUDIT_WAIT_END_SETTING.default


def audit_wait_end_settle_minutes() -> float:
    """[audit] wait_end_settle_minutes: minutes since an item's last write before the wait-end rule fixes anything on it (a mover still at work on its next is left alone). Default 60; 0 = no wait. A number;
    anything else, a negative number or a boolean reads as the default."""
    v = _raw("wait_end_settle_minutes")
    if isinstance(v, bool) or v is None or v == "":
        return AUDIT_WAIT_END_SETTLE_MINUTES
    try:
        n = float(v)
    except (TypeError, ValueError):
        return AUDIT_WAIT_END_SETTLE_MINUTES
    return n if n >= 0 and n == n and n != float("inf") else AUDIT_WAIT_END_SETTLE_MINUTES


def audit_hourly_line() -> bool:
    """[audit] hourly_line: the hourly audit line (audit/hourly.py): an item on an agent with no activity for 45 minutes gets one line saying what the audit verified. Default true (it replaces the 45-minute news ask); a TOML false, or any value that is not a TOML true, switches it off, read at use."""
    from stackshot.core import config as _c
    return _c.AUDIT_HOURLY_LINE_SETTING.value()


def agent_state_shared_path() -> str:
    """[agent_state] shared_path: the agent-state snapshot of ANOTHER board on the same box (its `<paths.state>/agent-state.json`), read by the audit when this board has no snapshot of its own (audit/agent_state.py `snapshot`).
    A text path, `~` expanded; empty, missing or not a text (the default) = off. Read at use."""
    from stackshot.core import config as _c
    return _c.AGENT_STATE_SHARED_PATH.value()


def audit_hand_idle() -> bool:
    """[audit] hand_idle: an item the hourly audit marked idle (nothing verified) goes to a free builder and the project's -main agent is told (audit/hand_idle.py). Default true (it is the net under the hourly line); a TOML false, or any value that is not a TOML true, switches it off, read at use."""
    from stackshot.core import config as _c
    return _c.AUDIT_HAND_IDLE_SETTING.value()


def audit_mover_tell() -> bool:
    """[audit] mover_tell: the mover of an item on an agent whose newest audit line says idle, nothing verified, is told once an hour until it works on the item or hands it back (audit/hand_idle.py `tell_all`). It does not hand the item to anyone and
    runs whether or not `hand_idle` is on. Default true; a TOML false, or any value that is not a TOML true, switches it off, read at use."""
    from stackshot.core import config as _c
    return _c.AUDIT_MOVER_TELL_SETTING.value()


AUDIT_BUSY_TELL_HOURS = 4.0


def audit_busy_tell() -> bool:
    """[audit] busy_tell: an item on an agent whose hourly audit lines have said only "the mover's pane is in a turn" for `busy_tell_hours` with no other sign of progress tells the project's -main agent once (audit/busy_tell.py); an item a front agent holds
    that has had only hourly lines for that long tells that front agent itself once. Never the owner. Default true; a TOML false, or any value that is not a TOML true, switches it off, read at use."""
    from stackshot.core import config as _c
    return _c.AUDIT_BUSY_TELL_SETTING.value()


def audit_busy_tell_hours() -> float:
    """[audit] busy_tell_hours: how long a busy stretch lasts before it is told. Default 4, never under 1; a number is taken, anything else (a boolean, text, a non-finite number) reads as the default. Read at use."""
    v = _raw("busy_tell_hours")
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf")):
        return AUDIT_BUSY_TELL_HOURS
    return max(1.0, float(v))


AUDIT_BALANCE_MINUTES = 10.0


def audit_balance() -> bool:
    """[audit] balance: an item not started, or queued behind its mover's other item, that has waited `balance_minutes` goes to the builder of its own project with the fewest open items (never another project's), and the mover it left is told to disregard it
    (audit/hand_idle.py, audit_ticks._balance_tick; one journal line per pass). Default true; a TOML false, or any value that is not a TOML true, switches it off, read at use."""
    from stackshot.core import config as _c
    return _c.AUDIT_BALANCE_SETTING.value()


def audit_balance_minutes() -> float:
    """[audit] balance_minutes: how long an item waits, not started or queued, before the balancer moves it. Default 10, never under 1; a number is taken, anything else (a boolean, text, a non-finite number) reads as the default. Read at use."""
    v = _raw("balance_minutes")
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf")):
        return AUDIT_BALANCE_MINUTES
    return max(1.0, float(v))


def audit_orphan_handover() -> str:
    """[audit] orphan_handover: what the audit does with an open item whose mover is gone (successor.py): "report" (the default for the first week of use) only lists it, "apply" hands it to the closest live agent, "off" makes no check.
    A value that is none of these reads as the default."""
    v = str(_raw("orphan_handover") or "").strip().lower()
    from stackshot.core import config as _c
    return v if v in AUDIT_ORPHAN_MODES else _c.AUDIT_ORPHAN_HANDOVER_SETTING.default


def audit_builder() -> str:
    """The session a tripped threshold, and an unmoved finding or the unmoved digest of a project with no builder of its own, is sent to: [audit] builder when the settings still name one, else the board's builder (the record's
    `board` section, `project.py board-set builder NAME`). A front-only project (anchors.front_only) is the exception: its -main agent takes those (audit_run.Env.chase_of), and this session only when that agent cannot be named. Default "my-engineer".
    "" on a board with no agent ([board] agents = false): there is nobody to tell, and a line queued for the default name would wait for ever."""
    if _get("board", "agents") is False:
        return ""
    from stackshot.core import config as _c      # at the call: a test sets config.AUDIT_BUILDER, and the default is read off the config module
    return _c.AUDIT_BUILDER_SETTING.value() or _board("builder") or _c.AUDIT_BUILDER


def audit_stale_feed_project() -> str:
    """[audit] stale_feed_project: the project whose builder is told, once per outage, that the fleet's agent-state push has gone quiet (service/audit_ticks.py `_stale_feed_tick`). Default "" = nobody is told: the tick prints a stderr line and the per-item faults are still held back."""
    from stackshot.core import config as _c
    return _c.AUDIT_STALE_FEED_PROJECT_SETTING.value()


def audit_main() -> str:
    """The -main agent that receives the findings addressed to the owner (marked `[for <owner>]`) and the run's summary: [audit] main when the settings still name one, else the board's builder (the one the
    settings named for both until now; a board that wants another gives it the setting). Default "my-main"."""
    from stackshot.core import config as _c
    return _c.AUDIT_MAIN_SETTING.value() or _board("builder") or AUDIT_MAIN


def audit_summary_to() -> str:
    """[audit] summary_to: the page key (or session name) the summary of each audit run is sent to (audit_run). Default "projects/example", the stand-in; a value that is not
    a page key or session name reads as the default (notes() says so)."""
    from stackshot.core import config as _c      # at the call, as _get does
    return _c._report_slug(_c.AUDIT_SUMMARY_TO_SETTING.table, _c.AUDIT_SUMMARY_TO_SETTING.key)


def audit_model() -> str:
    """[audit] model: the model of the script's per-suspect calls; "" (the default) = the [router] model."""
    from stackshot.core import config as _c
    return _c.AUDIT_MODEL_SETTING.value()


def audit_lane() -> str:
    """[audit] lane: the sala lane the script's per-suspect `claude -p` calls run on (`salamander lane exec <lane> -- claude …`, for example "bedrock"); "" (the default) = the [router]
    command as it is, the lane every other router call uses. Only the audit's calls take it. A value that is not a lane name (lowercase letters, digits and hyphens) reads as the default."""
    from stackshot.core import config as _c
    v = _c.AUDIT_LANE_SETTING.value()
    return v if re.fullmatch(r"[a-z][a-z0-9-]*", v) else ""


AUDIT_PATTERN_REVIEWS = ("off", "shadow")


def audit_pattern_review() -> str:
    """[audit] pattern_review: the pattern review, the last stage of a model run (audit_run.pattern_stage): it reads the findings the audits made since the review before it, groups the repeats by kind, agent and
    project, and makes ONE model call (on the audit's lane and model, inside max_minutes and max_calls) that drafts one guardrail per pattern. "off" (the default) = no review, no call, and no findings log is kept;
    "shadow" = the drafts are logged on the run record and named in the summary line, and nothing is sent or opened. A value that is neither reads as the default."""
    v = str(_raw("pattern_review") or "").strip().lower()
    from stackshot.core import config as _c
    return v if v in AUDIT_PATTERN_REVIEWS else _c.AUDIT_PATTERN_REVIEW_SETTING.default
