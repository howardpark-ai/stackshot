"""job_alert.py: `client.py job-failed` and `client.py job-ok`, a scheduled job's failed run as ONE board item per (unit, host) that the job's next successful run closes.

A machine's job that ends in failure runs a failure hook that calls `client.py job-failed <unit> <host> <ISO-Z time of the failing run> <project>`; the same job's later successful run calls
`client.py job-ok <unit> <host> <ISO-Z time>`. The first opens one item for the project's builder (the background agent whose mandate builds, `agents._builder_agent`, as job_gap.py finds it), the second
closes it. The item is marked `metadata.job_alert` = `<unit> on <host>`, and the state a later call needs (the failed runs' times, their count, whether the item sits with a fallback) is in its metadata, never in
memory, so a restart of the server loses nothing. While an item with the mark is open a repeat failure adds the run's time to it (and to its count) and files nothing; a failure after the close opens a new item, unless its time is no later than the success that closed the last one (the close keeps
that success's time in `metadata.closed_by_ok_at`: a retry or a call that came late is that item's); a
`job-ok` with no open item, or older than the latest failed run it was sent for, does nothing. The caller re-sends a `job-ok` that was lost, so both calls are safe to repeat: a time already recorded counts once.

A failure opens that item only once the unit has stayed failed past its grace period (see `_jobalert_grace`: max(10 min, 3 x interval) for a unit that runs every 30 minutes or oftener, at once for a one-shot or a slower unit); until then the failure is one small pending file per
(unit, host) in the state folder, which a good run clears, so a unit that fails and heals itself never makes an item. The item is moved by the project's lead with a pane (`_jobalert_lead`), else the project's stand-in, never a member.

A unit `sala-question.<session>.<epoch>` (a session waits at a question in its terminal) or `sala-promise.<session>.<epoch>` (its promised answer is overdue) is no job but an alert to answer that session (`_jobalert_asks`): it opens at once, is worded
so, is moved by a session that can act (`_jobalert_answerer`), and the alerts of one kind for one session and machine share one open item whatever their epoch.

The project text is a page key, a `scope/project` label or `-`: the instance's own map `[job_alert.projects]` is read first, then the key or slug, then the page whose `display-name:` is the label with `/` made `-`. A project of `-` (the unit has none) or one this server has no page for goes to the general project's builder (the page `[job_alert] fallback_project` names: the code names none, an instance sets its own) and the item says so; with none set the call is a 409. A project with no builder is
moved by its -main agent, as job_gap.py does, and says so. Modelled on job_gap.py (the same create path, the lookup of an open item and the write under one lock, a script's row that owes no page and tells no
front agent); the helpers it files its rows with are service/terminal_prompt.py's.

A service module: it reads the config, the project record and the store and writes through `create_item`, the store's own save and the update tool's code. The route that calls it (`_client_post`) is the surface's.

Imports point down only: this module imports the domain, core and the services beside it, never web/ and never audit/."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sys
import threading
from pathlib import Path
from typing import Any

from fastmcp.exceptions import ToolError

from stackshot.anchors import anchors as _anc
from stackshot.core import behind_door_members as _members
from stackshot.core import behind_door_settings as _door
from stackshot.core import boards as _boards
from stackshot.core import config as _cfg
from stackshot.core import machine_names as _mn
from stackshot.core import datewords as _datewords
from stackshot.core import xlock as _xlock
from stackshot.core.store import _item_files, file_is_test
from stackshot.fleet import sessions_registry as _sr
from stackshot.github import ghsync as _gh
from stackshot.model.field_gates import _close_reason_max, _fit, _next_line_max, _subject_max, fit_subject
from stackshot.projects import projects as _prj
from stackshot.projects.project_registry import _registry
from stackshot.service import admission as _admission
from stackshot.service import create as _create_svc
from stackshot.service import front_turn as _front_turn
from stackshot.service import gates as _gates
from stackshot.service import handoff as _handoff
from stackshot.service import item_read as _item_read
from stackshot.service import job_gap as _job_gap
from stackshot.service import member_scope as _scope
from stackshot.service import messaging as _messaging
from stackshot.service import owner_ok as _owner_ok
from stackshot.service import store as _svcstore
from stackshot.service import telling as _telling
from stackshot.service import terminal_prompt as _terminal
from stackshot.service import update as _update_svc
from stackshot.service import writes as _writes
from stackshot.core import atomic as _atomic
from stackshot.core import statefile as _statefile
from stackshot.model.item import is_open as item_is_open, meta_of


# ----------------------------------------------------------------------------- a failed run of a scheduled job (client.py job-failed, job-ok)
_JOBALERT_LOCK = _xlock.XLock("job-alert")      # the calls run in the server, the minute tick in whichever process runs the minute set
_JOBALERT_REFUSED: dict[str, int] = {}      # mark -> the status its pending filing was last refused with: each is logged once, not at every tick
_JOBALERT_LABEL = "job alert"                                      # the script's own label: the item's creator reads "job alert (a script on <machine>)"
_JOBALERT_HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,62}")
_JOBALERT_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z")      # an ISO time in UTC, the form every script on a machine can write
_JOBALERT_PROJECT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,59}(?:/[A-Za-z0-9][A-Za-z0-9._-]{0,59}){0,2}")      # `scope/project`, an id or a bare slug; a single `-` is no project
# `elsewhere`: "<board> <the project the job named, or ->"
_JOBALERT_ELSEWHERE = re.compile(rf"([A-Za-z0-9][A-Za-z0-9_-]{{0,59}}) (-|{_JOBALERT_PROJECT.pattern})")
_JOBALERT_KEEP = 20                                                                    # failed runs' times kept on the item (the newest); the count goes on past it
_JOBALERT_SHOWN = 3                                                                    # failed runs listed in the description (the newest)
_JOBALERT_AHEAD = dt.timedelta(minutes=5)                                              # how far past the server's clock a run's time may be (the machines' clocks differ a little); a later one is refused

# The grace period: a failed run opens its item only once the unit has stayed failed for `grace` seconds (counted from its FIRST failure), so a unit that fails once and heals itself is never an item.
# grace = max(10 min, 3 x the unit's interval) for a unit that runs every 30 minutes or oftener; 0 (open at once) for a one-shot unit and for one whose interval is over 30 minutes (its next run is later than
# any window, so a failure cannot heal inside one); the default for a unit whose interval is not known is [job_alert] grace_minutes (10). The interval comes from [job_alert.intervals] (unit -> "3m", "90s", "1h",
# a number of seconds, or "once"), then from the table of stackshot's own timers below (units/*.timer.in).
_JOBALERT_GRACE_MIN = 600.0
_JOBALERT_GRACE_TIMES = 3
_JOBALERT_GRACE_CEIL = 1800.0       # an interval over this opens at once
_JOBALERT_OWN_INTERVALS = {"stackshot-standby-push.service": 300, "stackshot-pages-mirror.service": 300, "stackshot-unit-freshness.service": 600, "stackshot-audit.service": 0, "stackshot-health.service": 1800, "stackshot-stale-waits.service": 0, "stackshot-memo-files-clean.service": 0}      # seconds; 0 = once a day or less
_JOBALERT_INTERVAL = re.compile(r"(\d+(?:\.\d+)?)\s*(s|sec|m|min|h|hr|d)?", re.I)
_JOBALERT_ASKS = re.compile(r"sala-(question|promise)\.(.+?)(?:\.\d+)?")      # the two alert units: the kind, the session, the epoch
_JOBALERT_UNIT_SECONDS = {"s": 1, "sec": 1, "m": 60, "min": 60, "h": 3600, "hr": 3600, "d": 86400}
_JOBALERT_PENDING_KEEP = 20          # failed runs' times a pending record keeps (the newest); the count goes on past it


def _jobalert_when(iso: str) -> str:
    """An ISO-Z time as people read it in the instance's timezone: `Mon Nov 23rd 11:16 KST`, with the year when it is not the current one."""
    d = dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(_cfg.tz())
    return f"{_datewords.when_words(d, _jobalert_now().astimezone(_cfg.tz()))} {_cfg.tz_abbr(d)}"


def _jobalert_instant(iso: str) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None


def _jobalert_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _jobalert_canon(d: dt.datetime) -> str:
    """One spelling for one instant (`...:00Z` and `...:00.000Z` are the same run): UTC, the fraction only when it is not zero."""
    return d.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def _jobalert_asks(unit: str) -> tuple[str, str] | None:
    """(`question` or `promise`, the session) for one of the two alert units, None for every other unit."""
    m = _JOBALERT_ASKS.fullmatch(unit)
    return (m.group(1), m.group(2)) if m else None


def _jobalert_mark(unit: str, host: str) -> str:
    if asks := _jobalert_asks(unit):      # the epoch is no part of the mark: a later alert of the session joins the open item
        unit = f"sala-{asks[0]}.{asks[1]}"
    return f"{unit} on {_mn.current_name(host)}"


def _jobalert_same(stored: str, mark: str) -> bool:
    """Whether an item's mark is `mark`, the machine under any of its names."""
    unit, on, host = stored.rpartition(" on ")
    return bool(on) and _jobalert_mark(unit, host) == mark


def _jobalert_items(mark: str, is_open: bool) -> list[str]:
    """The ids of the items marked as this (unit, host)'s failed run, the open ones or the others (the mark is read as text first, so a store of thousands is cheap to scan). The key is the item's own: it survives a restart."""
    out = []
    for gid, p in _item_files():
        try:
            if '"job_alert"' not in p.read_text(encoding="utf-8"):
                continue
            it = _svcstore._load(gid)
        except (OSError, ValueError, ToolError):
            continue
        if (item_is_open(it)) == is_open and _jobalert_same(str((meta_of(it)).get("job_alert") or ""), mark):
            out.append(gid)
    return out


def _jobalert_open_items(mark: str) -> list[str]:
    return _jobalert_items(mark, True)


def _jobalert_last_ok(mark: str) -> tuple[str, dt.datetime | None]:
    """The closed item of this (unit, host) whose success is the latest -> (its id, that success's instant), or ("", None) when no closed item holds one (an item closed before the success was kept, or closed by hand, holds none)."""
    best: tuple[str, dt.datetime | None] = ("", None)
    for gid in _jobalert_items(mark, False):
        at = _jobalert_instant(str((meta_of(_svcstore._load(gid))).get("closed_by_ok_at") or ""))
        if at is not None and (best[1] is None or at > best[1]):
            best = (gid, at)
    return best


def _jobalert_check(body: dict[str, Any], keys: tuple[str, ...]) -> tuple[dict[str, str], tuple[int, dict[str, Any]] | None]:
    """The body's text fields checked -> ({unit, host, time[, project]}, None) or ({}, the 400)."""
    stray = sorted(str(k) for k in body if k not in keys)
    if stray:
        return {}, (400, {"error": f"not taken: {', '.join(stray)}; this call takes {', '.join(keys)} and nothing else"})
    got = {}
    for k in keys:
        v = body.get(k)
        if not isinstance(v, str) or not v.strip():
            return {}, (400, {"error": f"{k} is required: text"})
        got[k] = v.strip()
    if not _job_gap._JOBGAP_TIMER.fullmatch(got["unit"]):
        return {}, (400, {"error": "unit = the systemd unit's name (nightly.service): letters, digits and @ : _ . - only, at most 120 characters"})
    if not _JOBALERT_HOST.fullmatch(got["host"]):
        return {}, (400, {"error": "host = the machine's name: letters, digits and . _ - only, at most 63 characters"})
    at = _jobalert_instant(got["time"]) if _JOBALERT_TIME.fullmatch(got["time"]) else None
    if at is None:
        return {}, (400, {"error": "time = the run's time as an ISO time in UTC, 2026-11-23T02:15:00Z"})
    if at > _jobalert_now() + _JOBALERT_AHEAD:
        ahead = int((at - _jobalert_now()).total_seconds() // 60)
        return {}, (400, {"error": f"time = the run's time, which cannot be later than now (the server allows 5 minutes for clocks that differ): the machine's clock is ahead of the server's by {ahead} minutes; check the machine's clock"})
    try:
        _jobalert_when(got["time"])
    except (OverflowError, ValueError):
        return {}, (400, {"error": "time = a run's time the board can show, 2026-11-23T02:15:00Z"})
    got["time"] = _jobalert_canon(at)
    if "project" in got and got["project"] != "-" and not _JOBALERT_PROJECT.fullmatch(got["project"]):
        return {}, (400, {"error": "project = a project page key, a `scope/project` label, or - when the job has no project"})
    return got, None


def _jobalert_page(key: str, reg: dict[str, Any]) -> dict[str, Any] | None:
    """The record of the page whose full key is `key` (None when the registry has no such page, or the page is not active: an archived, retired, done or moved stub is no place to file under)."""
    return next((r for r in _prj.refs(key, reg) if r["key"] == key), None) if isinstance(reg.get(key), dict) and _prj.page_active(reg[key]) else None


def _jobalert_resolve(project: str, reg: dict[str, Any]) -> tuple[dict[str, Any] | None, tuple[int, dict[str, Any]] | None]:
    """The project page a unit's project text names -> (its record, None), (None, None) when it names none, or (None, the 409) when it names several. In order: the instance's own map of labels to page
    keys (`[job_alert.projects]`, read at each call; a key that names no page falls through), then the text as an id, a full page key or a bare slug (`projects.refs`), then, for a `scope/project` label, the one
    top-level page whose `display-name:` line is the label with its `/` made `-` (`projects.name_line`, the line every name check reads; compared without regard to case, and only a page of `type: project` that is
    active (`projects.page_active`: not done, retired, archived or moved) counts, so a finished page of the same name is no second match). A text that matches two pages of either kind is refused: the caller names one by its full key,
    or the instance pins the label in its map. A record that was found by the map or by the name carries `via`, the words the item's note says it by."""
    target = str(_cfg.JOB_ALERT_PROJECTS.value().get(project) or "").strip().strip("/")
    if target and (rec := _jobalert_page(target, reg)):
        return {**rec, "via": f"{project} is mapped to {rec['key']} by [job_alert.projects]"}, None
    recs = [r for r in _prj.refs(project, reg) if isinstance(reg.get(r["key"]), dict) and _prj.page_active(reg[r["key"]])]
    if len(recs) > 1:
        return None, (409, {"error": f"{project} names several project pages ({', '.join(r['key'] for r in recs)}), so the item would go to a guess; send the full key of the one that owns the job, or pin it with the `[job_alert.projects]` map"})
    if recs:
        return recs[0], None
    if "/" not in project:
        return None, None
    fold = project.replace("/", "-").casefold()
    keys = [k for k, e in sorted(reg.items()) if isinstance(e, dict) and str(e.get("type") or "").strip().lower() == "project" and _prj.page_active(e) and _prj.name_line(e).casefold() == fold
            and not _prj.is_sub_page(k, reg, e)]
    recs = [r for r in (_jobalert_page(k, reg) for k in keys) if r]
    if len(recs) > 1:
        return None, (409, {"error": f"{project} is the project name of several pages ({', '.join(r['key'] for r in recs)}), so the item would go to a guess; send the full key of the one that owns the job, or pin it with the `[job_alert.projects]` map"})
    return ({**recs[0], "via": f"{project} is the project name of {recs[0]['key']}"}, None) if recs else (None, None)


def _jobalert_holder(project: str) -> tuple[str, str] | None:
    """(board name, project key) of the other board whose live page the project text names (the text itself, and the page the instance's `[job_alert.projects]` map sends it to), else None.
    Asked only for a text that names no active page here (`other_board_hit`: a page this board holds live wins), and again at every filing, so the board is never stored."""
    target = str(_cfg.JOB_ALERT_PROJECTS.value().get(project) or "").strip().strip("/")
    return next((hit for name in (target, project) if name and (hit := _gates.other_board_hit(name))), None)


def _jobalert_refused_words(elsewhere: str) -> str:
    """The item's words for a job that another board did not let its machine file (`elsewhere`, see
    _JOBALERT_ELSEWHERE), "" for none or a text of another form (it never costs the alarm)."""
    if not (m := _JOBALERT_ELSEWHERE.fullmatch(elsewhere)):
        return ""
    board, named = m.groups()
    return (f"the job named {named}; " if named != "-" else "") + f"board {board} refused this machine's call"


def _jobalert_project(project: str, elsewhere: str = "") -> tuple[
        dict[str, Any] | None, str, tuple[int, dict[str, Any]] | None]:
    """The project the item is filed under -> (its record, why it is the general project's instead or "", None), or (None, "", the refusal). A project text names its page by the instance's label map, a page key or a
    `scope/project` label (`_jobalert_resolve`). A `-` or a project this server has no page for is the general project's: the page [job_alert] fallback_project names (none by default: an instance sets it); with that missing,
    or naming no page, nothing can be filed and the caller is told (409). A text that names several pages is refused
    (409) too: the caller names the one it means by its full key. `elsewhere` (a `-` sent after another board
    refused the job's machine) is said in place of "the job names no project"."""
    why = ""
    try:
        reg = _registry("projects")
        rec, bad = _jobalert_resolve(project, reg) if project != "-" else (None, None)
        if bad:
            return None, "", bad
        if rec:
            return rec, "", None
        if project != "-" and (hit := _jobalert_holder(project)):      # the live page is another board's: nothing can be filed here, and the client sends the call there
            return None, "", (409, {"error": f'project {hit[1]} is on board {hit[0]}, not here: send the call to that board (client.py --board {hit[0]} job-failed ...)', "board": hit[0], "project": hit[1]})
        why = (f"{project} is no project page here" if project != "-"
               else _jobalert_refused_words(elsewhere) or "the job names no project")
        general = _cfg.JOB_ALERT_FALLBACK_PROJECT.value()
        recs = _prj.refs(general, reg) if general else []
    except ValueError as e:
        return None, "", (503, {"error": f"the project record cannot be read right now, nothing was filed: {e}"})
    if len(recs) != 1:
        return None, "", (409, {"error": f"{why}, and " + (f"the general project {general} is {'no project page' if not recs else 'ambiguous'} in the registry" if general else "no general project is set") + ", so there is nobody to file under; set [job_alert] fallback_project to a project page"})
    return recs[0], f"{why}, so this is under {recs[0]['key']}'s builder", None


def _jobalert_text(unit: str, host: str, meta: dict[str, Any], machine: str) -> str:
    """The description, from what the item's metadata holds: the failed runs' times, their count, the note on where it was filed; then the stage. Made again from the metadata at every failure, so it is never out of step with it.
    Who is fixing it is the item's mover, which a hand-over changes, so no name is written here; what to do is the item's `next`."""
    runs = [str(t) for t in meta.get("job_alert_runs") or []]
    if asks := _jobalert_asks(unit):      # no stage line: `_job_stage` words a job's next run
        kind, session = asks
        lines = [f"Goal: {session}'s question is answered" if kind == "question" else f"Goal: the answer {session} promised is in",
                 f"{session} waits at a question in its terminal on {host}" if kind == "question" else f"The answer {session} on {host} promised is overdue",
                 *(f"Alert at {_jobalert_when(t)}" for t in runs[-_JOBALERT_SHOWN:]),
                 *([str(meta["job_alert_note"])] if meta.get("job_alert_note") else []),
                 f"Opened by {_JOBALERT_LABEL} (a script on {machine})"]
        return _terminal._terminal_bullets(*lines)
    lines = [f"{unit} on {host} ended a scheduled run in failure", f"Failed runs since this item opened: {int(meta.get('job_alert_count') or len(runs))}"]
    lines += [f"Failed run at {_jobalert_when(t)}" for t in runs[-_JOBALERT_SHOWN:]]
    if meta.get("job_alert_note"):
        lines.append(str(meta["job_alert_note"]))
    lines.append(_writes.JOB_STAGE_FIXING)      # every save keeps this line in step with the item's status (writes._job_stage)
    lines.append(f"Opened by {_JOBALERT_LABEL} (a script on {machine})")
    return _terminal._terminal_bullets(*lines)


def _jobalert_interval(unit: str) -> float | None:
    """How often the unit runs, in seconds: 0.0 for a one-shot (or once a day or less often), None when it is not known. [job_alert.intervals] first (read at each call), then stackshot's own timers."""
    table = _cfg.JOB_ALERT_INTERVALS.value()
    v = table[unit] if unit in table else _JOBALERT_OWN_INTERVALS.get(unit)
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return max(0.0, float(v))
    t = str(v).strip().lower()
    if t in ("once", "none", "oneshot", "one-shot"):
        return 0.0
    m = _JOBALERT_INTERVAL.fullmatch(t)
    return float(m.group(1)) * _JOBALERT_UNIT_SECONDS[(m.group(2) or "s").lower()] if m else None


def _jobalert_grace(unit: str) -> float:
    """Seconds a unit must have stayed failed, from its first failure, before its item opens (0: at once): max(10 min, 3 x interval) up to a 30 minute interval; at once for a one-shot unit and for an interval
    over 30 minutes; `[job_alert] grace_minutes` (default 10) when the interval is not known. An alert unit (`_jobalert_asks`) opens at once."""
    if _jobalert_asks(unit):
        return 0.0
    every = _jobalert_interval(unit)
    if every is None:
        return _cfg.JOB_ALERT_GRACE_MINUTES.value() * 60
    if every <= 0 or every > _JOBALERT_GRACE_CEIL:
        return 0.0
    return max(_JOBALERT_GRACE_MIN, _JOBALERT_GRACE_TIMES * every)


def _jobalert_pending_path(mark: str) -> Path:
    return _cfg.state("job_alert") / (hashlib.sha256(mark.encode("utf-8")).hexdigest()[:32] + ".json")


def _jobalert_pending_read(p: Path) -> dict[str, Any]:
    """A pending record ({unit, host, project, machine, first, last, count, runs}) or {} when the file is gone or is no record."""
    rec = _statefile.read_object(p)
    ok = rec is not None and all(isinstance(rec.get(k), str) and rec[k] for k in ("unit", "host", "project", "machine", "first", "last")) and isinstance(rec.get("runs"), list)
    return rec if ok and _jobalert_instant(rec["first"]) and _jobalert_instant(rec["last"]) else {}


def _jobalert_pending_clear(mark: str) -> None:
    _JOBALERT_REFUSED.pop(mark, None)
    try:
        _jobalert_pending_path(mark).unlink()
    except OSError:
        pass


def _jobalert_pending_note(mark: str, unit: str, host: str, when: str, project: str, machine: str,
                           elsewhere: str = "") -> dict[str, Any]:
    """The failed run joins the unit's pending record (one small file per unit and host, in the state folder; written whole to a temp name and renamed, so a reader never sees half of it); a time already on it counts once.
    The caller holds _JOBALERT_LOCK."""
    p = _jobalert_pending_path(mark)
    rec = _jobalert_pending_read(p) or {"unit": unit, "host": host, "project": project, "machine": machine, "first": when, "last": when, "count": 0, "runs": []}
    runs = [str(t) for t in rec["runs"]]
    at = _jobalert_instant(when)
    if not any(_jobalert_instant(t) == at for t in runs):
        runs = sorted([*runs, when], key=lambda t: _jobalert_instant(t))[-_JOBALERT_PENDING_KEEP:]
        rec.update(count=int(rec.get("count") or 0) + 1, runs=runs, project=project, machine=machine,
                   elsewhere=elsewhere)
        rec["first"] = min(rec["first"], when, key=lambda t: _jobalert_instant(t))
        rec["last"] = max(rec["last"], when, key=lambda t: _jobalert_instant(t))
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f".{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        _atomic.write_text(p, json.dumps(rec, sort_keys=True) + "\n", tmp=tmp, unlink_on_error=True)
    return rec


def _jobalert_open_pending(mark: str, rec: dict[str, Any], placed: tuple | None = None) -> tuple[int, dict[str, Any]]:
    """The unit stayed failed past its grace period: its item opens with every failed run the record holds, and the record goes (kept when the item could not be filed, so the next call tries again). `placed` is _jobalert_place's answer for the record's project when the caller has it already: the roster is then not asked again."""
    got = _jobalert_open(rec["project"], rec["unit"], rec["host"], [str(t) for t in rec["runs"]],
                         int(rec.get("count") or len(rec["runs"])), rec["machine"],
                         f"{_JOBALERT_LABEL} (a script on {rec['machine']})", mark, placed,
                         str(rec.get("elsewhere") or ""))
    if got[0] == 200:
        _jobalert_pending_clear(mark)
    return got


def _jobalert_sweep(skip: str) -> None:
    """Open the item of every pending record that has stayed failed past its grace period, except `skip`'s (a unit that failed once and never ran again has no later call of its own). The minute set runs it
    (`jobalert_tick`), and so does every call of a failure or a success. The caller holds _JOBALERT_LOCK and has set the script flags. A record that cannot be filed now stays for the next run."""
    d = _cfg.state("job_alert")
    for p in sorted(d.glob("*.json")) if d.is_dir() else []:
        rec = _jobalert_pending_read(p)
        mark = _jobalert_mark(rec["unit"], rec["host"]) if rec else ""
        if not mark or mark == skip:
            continue
        if _jobalert_open_items(mark):      # an item is open for it already (it holds the runs): the record is no longer needed
            _jobalert_pending_clear(mark)
        elif (_jobalert_now() - _jobalert_instant(rec["first"])).total_seconds() >= _jobalert_grace(rec["unit"]):
            try:
                code, answer = _jobalert_open_pending(mark, rec)
                if code == 200:
                    print(f"job alert: filed {answer['item']} for the pending failure of {mark}", file=sys.stderr, flush=True)
                elif _JOBALERT_REFUSED.get(mark) != code:
                    _JOBALERT_REFUSED[mark] = code
                    print(f"job alert: the pending failure of {mark} was not filed ({code}): {answer.get('error', '')}", file=sys.stderr, flush=True)
            except Exception as e:      # one unit's failure never stops the sweep: it stays pending and the next unit is tried
                print(f"job alert: the pending failure of {mark} was not filed: {e}", file=sys.stderr, flush=True)


def jobalert_tick() -> None:
    """The minute set's step: file the held failures that are past their grace period, whether or not any job calls again. It never waits for the lock (the runner's one thread would wait with it): while another holds it, the next round tries."""
    if not any(_cfg.state("job_alert").glob("*.json")):
        return
    if not _JOBALERT_LOCK.acquire(blocking=False):
        print("job alert: the lock is held, so the held failures wait for the next round", file=sys.stderr, flush=True)
        return
    try:
        with _writes.script_write():
            _jobalert_sweep("")
    finally:
        _JOBALERT_LOCK.release()


def _jobalert_failed_post(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """`client.py job-failed <unit> <host> <ISO-Z time> <project>`: a scheduled job ended a run in failure on a machine.
    body: unit, host, time (ISO UTC, the failing run's), project (a page key, a `scope/project` label, or `-` for
    none): all text. The only other key is `elsewhere` (the route writes it from the X-Stackshot-Job-Elsewhere
    header: the board that refused this machine's call and the project the job named), which the item of a `-` says.
    One open item per (unit, host), filed through create_item (the create tool's own code: the subject, description and next gates, the project page, the GitHub mirror; a refusal is the tool's text, 400), marked
    metadata.job_alert = "<unit> on <host>". The mover is the project's builder (agents._builder_agent), named in needs and told once, at the create; the creator is the project's front agent (its -main
    first; a project that lists none has its lead instead, `anchors.background_lead`: the page's keeper, else its builder); a project with no builder is moved by that -main agent and says so. A `-` or a project this server has no page for goes to the general project ([job_alert] fallback_project: the page that holds it; none by default) and
    says so; with none set or no such page, 409. The item says which job, which machine, the time of the failed run, how many failed runs since it opened and what to do. While an item with the mark is open the call adds the
    run's time and counts it (a time already on the item counts once, so a call sent twice is one failure) and files nothing; with none open, a time no later than the latest success that closed an item of the mark is that item's (`seen`), so a
    retry or a call that came late opens nothing. The time is kept as one spelling (UTC, the fraction only when not zero) and may not be later than now plus 5 minutes (400). The row owes no page. The creator reads `job alert (a script on <machine>)`.
    The grace period (`_jobalert_grace`): with no item open, a failure of a unit whose grace is over zero is only noted (a small file per unit and host in the state folder, `_jobalert_pending_note`) and answers
    `action: pending` with no item; the item opens at the first failure that comes once the unit has stayed failed for its grace, counted from the first failure, or at the next minute tick (or call of any other unit) once
    that time has passed (`_jobalert_sweep`), with every failed run the record holds. A project whose live page is another board's (`_jobalert_holder`) is refused at once, 409 with `board` set: the client posts it to that board. A good run (`job-ok`) clears the record. A unit with a grace of zero (a one-shot, or one that runs less often than every 30 minutes) opens at once.
    The mover is the project's lead with a pane (`_jobalert_lead`), else its stand-in (marked keeper, else -main agent), never a member.
    -> (200, {item, unit, host, project, mover, owner, action: opened | added | seen | pending, failures, fallback}); 400 a check, 409 no front agent is listed (the board's roster) and the page no background agent, no project to file under or a key or label of several pages, 503 the project record cannot be read."""
    body = dict(body)
    elsewhere = str(body.pop("elsewhere", "")).strip()
    got, bad = _jobalert_check(body, ("unit", "host", "time", "project"))
    if bad:
        return bad
    unit, host, when, project = got["unit"], got["host"], got["time"], got["project"]
    mark, by = _jobalert_mark(unit, host), f"{_JOBALERT_LABEL} (a script on {machine})"
    try:
        with _JOBALERT_LOCK:         # the look for an open item and the write that follows are one step, so two calls for one job file one item
            with _writes.script_write(), _owner_ok.card_write():      # the job's own words are not judged for alarming ones: a script's item must not be lost on a wording refusal; a script's notification: it owes no page, and the builder is told at the create, by the needs notice
                _jobalert_sweep(mark)
                found = _jobalert_open_items(mark)
                if found:
                    _jobalert_pending_clear(mark)
                    return _jobalert_add(found[0], unit, host, when, machine)
                last_gid, last_ok = _jobalert_last_ok(mark)
                if last_ok is not None and _jobalert_instant(when) <= last_ok:      # a failure no later than the success that closed the last item (a retry, a call that came late): that item had it
                    return 200, _jobalert_answer(last_gid, unit, host, "seen")
                if _jobalert_grace(unit) <= 0:      # a one-shot unit, or one that cannot heal inside any window: its item opens at once
                    return _jobalert_open(project, unit, host, [when], 1, machine, by, mark, elsewhere=elsewhere)
                placed = _jobalert_place(project, elsewhere)      # the one roster read for this call's own project
                if (refused := placed[4]):      # nowhere to file it: the call says so now, not at the later call that would open it
                    return refused
                rec = _jobalert_pending_note(mark, unit, host, when, project, machine, elsewhere)
                if (_jobalert_instant(when) - _jobalert_instant(rec["first"])).total_seconds() >= _jobalert_grace(unit):      # it has stayed failed past its grace period, counted from the first failure
                    # a record whose first failure named another project is placed afresh
                    same = (rec["project"], rec.get("elsewhere", "")) == (project, elsewhere)
                    return _jobalert_open_pending(mark, rec, placed if same else None)
                return 200, {"item": "", "unit": unit, "host": host, "project": project, "mover": "", "owner": "", "action": "pending", "failures": int(rec["count"]), "fallback": False}
    except ToolError as e:
        return 400, {"error": str(e)}


def _jobalert_answer(gid: str, unit: str, host: str, action: str) -> dict[str, Any]:
    meta = meta_of(_svcstore._load(gid))
    return {"item": _gh.shown(gid), "unit": unit, "host": host, "project": str(meta.get("project") or ""), "mover": _sr._session_label(str(meta.get("mover") or "")),
            "owner": _sr._session_label(str(meta.get("owner") or "")), "action": action, "failures": int(meta.get("job_alert_count") or 0), "fallback": bool(meta.get("job_alert_fallback"))}


def _jobalert_add(gid: str, unit: str, host: str, when: str, machine: str) -> tuple[int, dict[str, Any]]:
    """A failure of a job whose item is open: the run's time joins the item (the count, the description) unless it is on the item already (a call sent twice)."""
    with _writes.ITEM_LOCK:
        item = _svcstore._load(gid)
        meta = item.setdefault("metadata", {})
        runs = [str(t) for t in meta.get("job_alert_runs") or []]
        at = _jobalert_instant(when)
        seen = any(_jobalert_instant(t) == at for t in runs) or (len(runs) >= _JOBALERT_KEEP and at < _jobalert_instant(runs[0]))      # a time older than every one kept is a time the item has had
        if seen:
            return 200, _jobalert_answer(gid, unit, host, "seen")
        meta["job_alert_runs"] = sorted([*runs, when], key=lambda t: _jobalert_instant(t))[-_JOBALERT_KEEP:]
        meta["job_alert_count"] = int(meta.get("job_alert_count") or len(runs)) + 1
        ok_at = _jobalert_instant(str(meta.get("closed_by_ok_at") or ""))
        again = bool(meta.get("job_alert_recovered")) and (ok_at is None or at > ok_at)      # broken again after the success that held the item; an earlier run that came late is not
        _writes.save(gid, item, note="job alert: another failed run")      # the metadata first: the description below is made from it, so a refusal of the description leaves a count that is right
    if again:
        _jobalert_again(gid, unit, host, machine)
    desc = _jobalert_text(unit, host, meta, machine)
    _update_svc._update(gid, description=desc, sender=f"{_JOBALERT_LABEL} (a script on {machine})")
    return 200, _jobalert_answer(gid, unit, host, "added")


def _jobalert_answerer(key: str, keeper: str, stuck: str) -> tuple[str, str, str]:
    """`_jobalert_mover` for an alert unit: (the session told of it or "", the mover, ""). The mover is the session that can answer `stuck` now, down the order an alert message takes (`messaging._alert_taker`: never `stuck`, a sleeper, a gone or a front session), past one
    the create would refuse to name. With nobody there to take it the item is filed all the same, with the first of the project's agents, then its keeper, then the session an item of the project always may name."""
    own = _telling.fallback_mover(key)
    held = _scope.restricted(_scope.CALLER.get())

    def barred(who: str) -> bool:
        if held and who != own and _scope.foreign(who):      # gates._refuse_foreign
            return True
        try:
            _gates.gate_needs_session(who, key, keeper)
        except ToolError:
            return True
        return False

    if who := _messaging._alert_taker(key, "", {}, about=stuck, barred=barred):
        return who, who, ""
    names = [_jobalert_lead(key, _admission.pick_for(key)), *(n for _c, _o, n in _handoff.handoff_ranked(key)), _telling.stand_in_keeper(key), keeper]
    who = next((n for n in names if n and n != stuck and _sr.same(n, stuck) is not True and not barred(n)), own or keeper)
    mover = _front_turn.mover_for(key, who)[0]
    return mover if _front_turn.needs_for(mover) and not barred(mover) else "", mover, ""


def _jobalert_mover(key: str, keeper: str, unit: str) -> tuple[str, str, str]:
    """(the project's lead with a pane or "", the item's mover, the words for a mover that stands in for the front agent or ""), for a first failure and for one on a held item. An alert unit's is `_jobalert_answerer`'s."""
    if asks := _jobalert_asks(unit):
        return _jobalert_answerer(key, keeper, asks[1])
    builder = _jobalert_lead(key, _admission.pick_for(key))      # the least-loaded builder (service/admission.py), else the first with a pane
    stand_in = _telling.stand_in_keeper(key) or keeper
    mover, as_ = (builder, "") if builder else _front_turn.mover_for(key, stand_in)      # never the board's front agent while the board's `back` field is set: the create would be refused and the alert lost
    return builder, mover, as_


def _jobalert_again(gid: str, unit: str, host: str, machine: str) -> None:
    """A new failure on an item a success left open: the server's step comes back and the mover is told, as at the first failure. The held mark goes only once that is written, so a refused write is tried again at the next failure."""
    meta = meta_of(_svcstore._load(gid))
    builder, mover, as_ = _jobalert_mover(str(meta.get("project") or ""), str(meta.get("owner") or ""), unit)
    tell = [builder] if builder else _front_turn.needs_for(mover) if as_ else []
    step = _jobalert_step_of(gid, unit, host)
    _terminal._script_refailed(gid, step, lambda t: _terminal._is_line(t, step), mover, tell, f"{_JOBALERT_LABEL} (a script on {machine})")
    with _writes.ITEM_LOCK:
        item = _svcstore._load(gid)
        item.setdefault("metadata", {}).pop("job_alert_recovered", None)
        _writes.save(gid, item, note="job alert: failing again")


def _jobalert_place(project: str, elsewhere: str = "") -> tuple[
        dict[str, Any] | None, str, str, bool, tuple[int, dict[str, Any]] | None]:
    """Where the item would be filed -> (the project's record, why it is the general project's instead or "", the keeper of record (its front agent, the -main one first; a project with none lists its lead, `anchors.background_lead`), whether that keeper is a front agent (False: the lead), None), or (None, "", "", False, the refusal).
    Asked at the first failure too, so a refusal (no project to file under, no front agent) is the call's answer even while the failure is only pending."""
    rec, why, bad = _jobalert_project(project, elsewhere)
    if bad:
        return None, "", "", False, bad
    assert rec is not None
    front = _item_read._front_keepers(rec["key"], "job_alert")      # the one roster read of this call: _jobalert_open takes `fronted` from here
    keeper = front[0] if front else _anc.background_lead(rec["key"])      # a project that lists no front agent: its lead keeps the item (its page's keeper, else its background agent, the builder first), as the audit's chores of such a project go
    if not keeper:
        return None, "", "", False, (409, {"error": f"no front agent is listed for {rec['key']} in {_item_read.FRONT_SRC}, and the project (or its hub) lists no background agent to keep the item, so there is nobody to keep it; " + _item_read.FRONT_FIX})
    return rec, why, keeper, bool(front), None


def _jobalert_lead(key: str, builder: str) -> str:
    """The project's lead for the item: its builder when that session has a pane, else the first other background agent of the project that builds, maintains, merges or engineers and has one (a builder whose
    pane is gone would hold the item until the audit moves it); with no pane among them, the builder (the audit takes it from there). "" when the project has no builder."""
    if not builder:
        return ""
    for name in [builder, *(n for cls, _o, n in _handoff.handoff_ranked(key) if cls < 2 and n != builder)]:
        if not _handoff.handoff_pane(name):
            return name
    return builder


def _jobalert_step(unit: str, host: str) -> str:
    """The one step the server makes on the item (after its `<mover>: ` opener): the only step a success marks done."""
    if asks := _jobalert_asks(unit):
        return f"go answer {asks[1]}'s question in its terminal" if asks[0] == "question" else f"go get the overdue answer from {asks[1]}"
    return f"read the journal of {unit} on {host}, fix the cause; the next successful run closes this item"


def _jobalert_step_of(gid: str, unit: str, host: str) -> str:
    """The server's step as item `gid` has it: it names the machine as it was called when the item opened, so a renamed machine's run still finds it."""
    return _jobalert_step(unit, str(meta_of(_svcstore._load(gid)).get("job_alert_host") or host))


def _jobalert_open(project: str, unit: str, host: str, runs: list[str], count: int, machine: str, by: str, mark: str,
                   placed: tuple | None = None, elsewhere: str = "") -> tuple[int, dict[str, Any]]:
    """File the item of a unit that stays failed: `runs` are its failed runs' times (the newest kept), `count` how many there were. Its mover is the project's lead (`_jobalert_lead`), never a member and never the
    front agent while the project has a stand-in: with no builder, the project's stand-in (its marked keeper, else its -main agent, as the router's passes go), and where that is the board's front agent behind the board's `back` field, the
    project's lead or the back session (front_turn.mover_for); only the keeper of record is the front agent."""
    # `placed`: the caller read it already, so the roster is asked once for this filing
    rec, why, owner, fronted, bad = placed or _jobalert_place(project, elsewhere)
    if bad:
        return bad
    assert rec is not None
    key = rec["key"]
    asks = _jobalert_asks(unit)
    builder, mover, as_ = _jobalert_mover(key, owner, unit)
    notes = [why] if why else ([str(rec["via"])] if rec.get("via") else [])
    if not builder and not asks:
        notes.append(f"{key} lists no builder, so this is with {mover}, " + (as_ or (("its front agent" if fronted else "its lead") if mover == owner else "its stand-in")))
    meta: dict[str, Any] = {"job_alert_runs": runs[-_JOBALERT_KEEP:], "job_alert_count": max(count, len(runs)), "job_alert_note": "; ".join(notes)}
    desc = _jobalert_text(unit, host, meta, machine)
    head_, tail_ = "Fix ", f" on {host}"      # a task, as every title is: the failure is in the description
    unit_ = _svcstore._shown_ids(unit)
    if asks:
        head_, tail_, unit_ = "Go answer " if asks[0] == "question" else "Go get the overdue answer from ", "", _svcstore._shown_ids(asks[1])
    subject = f"{head_}{unit_}{tail_}"      # the whole unit name: fit_subject says a long one short below, so no cut title is ever stored
    if _subject_max():
        subject = fit_subject(subject)
    nxt = _fit(f"{mover}: {_jobalert_step(unit, host)}", _next_line_max())
    extra: dict[str, Any] = {"job_alert": mark, "job_alert_unit": unit, "job_alert_host": host, **meta, "job_alert_fallback": bool(why or not (builder or asks))}
    gid, _reply = _create_svc.create_item(subject=subject, description=desc, project=key, owner=owner, next=nxt, needs=[builder] if builder else _front_turn.needs_for(mover) if as_ else "", priority="p2", mover=mover, by=by, extra=extra)
    return 200, _jobalert_answer(gid, unit, host, "opened")


def _jobalert_ok_post(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """`client.py job-ok <unit> <host> <ISO-Z time>`: a scheduled job's run succeeded. body: unit, host, time (ISO UTC): all text, nothing else is taken.
    Closes the open item of (unit, host) through the update tool's own close (outcome done, the run's time as the reason within [close] reason_max, the end state in outcome_text).
    With any open step besides the server's own, nothing is closed (terminal_prompt._script_recovered): only that step is marked done and History says the run succeeded; the next failed run brings the step back and tells the mover (_jobalert_again).
    With no open item it answers 200 (`closed` empty); so does a time older than the latest failed run the item holds (a success sent late, after a newer failure opened it, is no news about that failure). A call sent twice closes once.
    -> (200, {unit, host, closed: [ids as shown], note}); 400 a check."""
    got, bad = _jobalert_check(body, ("unit", "host", "time"))
    if bad:
        return bad
    unit, host, when = got["unit"], got["host"], got["time"]
    mark, by = _jobalert_mark(unit, host), f"{_JOBALERT_LABEL} (a script on {machine})"
    done: list[str] = []
    held = ""
    stale = False      # a success older than a failed run is no news
    try:
        with _JOBALERT_LOCK:
            with _writes.script_write(), _owner_ok.card_write():
                pend = _jobalert_pending_read(_jobalert_pending_path(mark))
                if pend and _jobalert_instant(when) >= _jobalert_instant(pend["last"]):      # a good run after the last failure: the unit healed inside its grace period, nothing was ever filed
                    _jobalert_pending_clear(mark)
                _jobalert_sweep(mark)
                for gid in _jobalert_open_items(mark):
                    runs = [str(t) for t in (meta_of(_svcstore._load(gid))).get("job_alert_runs") or []]
                    if runs and _jobalert_instant(when) < max(_jobalert_instant(t) for t in runs):      # sent for a success that is older than a failed run this item holds
                        held = f"the success at {when} is older than the item's latest failed run; the item stays open"
                        stale = True
                        continue
                    meta = meta_of(_svcstore._load(gid))
                    news = not meta.get("job_alert_recovered")      # the first success since the item opened, or since its latest failed run
                    history = f"{unit} on {host} succeeded at {_jobalert_when(when)}; the item stays open for its other open steps"
                    step = _jobalert_step_of(gid, unit, host)
                    if _terminal._script_recovered(gid, lambda t, s=step: _terminal._is_line(t, s), history, by, news):
                        with _writes.ITEM_LOCK:
                            item = _svcstore._load(gid)
                            meta = item.setdefault("metadata", {})
                            if news:
                                meta["job_alert_recovered"] = True
                                meta["closed_by_ok_at"] = when      # closed later by hand, a failure no later than this success is still this item's
                                _writes.save(gid, item, note="job alert: the run succeeded")
                        held = f"the success at {when} is recorded; the item stays open for its other open steps"
                        continue
                    outcome = _terminal._terminal_bullets(f"{unit} on {host} ran successfully at {_jobalert_when(when)}", f"Closed by {_JOBALERT_LABEL} (a script on {machine}): the job's next run succeeded")
                    _update_svc._update(gid, outcome_text=outcome, status="completed", outcome="done", reason=_fit(f"the next run of {unit} on {host} succeeded at {_jobalert_when(when)}", _close_reason_max()), sender=by)
                    with _writes.ITEM_LOCK:      # the success is kept on the closed item: a failure no later than it is that item's, and opens nothing
                        item = _svcstore._load(gid)
                        item.setdefault("metadata", {})["closed_by_ok_at"] = when
                        _writes.save(gid, item, note="job alert: the run that closed it")
                    done.append(_gh.shown(gid))
    except ToolError as e:
        return 400, {"error": str(e)}
    if not stale and not _scope.board_held():      # the run is news to an item that waits on `job_ok <unit>` (not from a board-held token: a wait names no host) (event_waits.py), outside the alert lock
        from stackshot.service import event_waits as _evwaits
        from stackshot.waits import event_waits as _ew
        try:
            _evwaits.evwait_report(_ew.event(_ew.JOB_OK, name=unit, what=f"{unit} on {host} ran successfully at {_jobalert_when(when)}" + ("" if held else ", so its failure alert is closed")))
        except Exception as e:  # noqa: BLE001  — the alert is closed either way; a wait that was not woken still has its backstop day
            print(f"job-ok: waits on {unit} not woken: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return 200, {"unit": unit, "host": host, "closed": done, "note": "" if done else (held or f"no open item for {_jobalert_mark(unit, host)}; nothing was closed")}


# ----------------------------------------------------------------------------- what a create that names a failing job is told
def _jobalert_names(unit: str, text: str) -> bool:
    """Whether `text` names the unit as a whole word, a `.service` unit with or without that ending. A longer name that holds it (`x-2`, `old-x`, `x.timer`) is another unit."""
    stem = unit.removesuffix(".service")
    tail = r"(?:\.service)?" if stem != unit else ""
    return re.search(rf"(?<![A-Za-z0-9_@:.-]){re.escape(stem)}{tail}(?![A-Za-z0-9_@-]|[.:][A-Za-z0-9])", text) is not None


def _jobalert_main_board() -> tuple[str, "_boards.Board"] | None:
    """(its id in the members file, the board) for the main board as another board sees it, None with no `[board_create] main_state` or one that cannot be looked at. That key gives the state folder only. The store
    is read from the config beside the boards folder (the standard layout) when its [paths] state is that same folder; else only the pending failures can be read."""
    try:
        known = _boards.main_state_board()
    except OSError as e:
        print(f"create: job alerts of the main board not read: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return None
    if known is None:
        return None
    try:
        beside = _boards._read(_boards.boards_dir().parent)
        if os.path.realpath(beside.state) == os.path.realpath(known.state):
            return _boards.board_name_of(beside), beside
    except (OSError, ValueError) as e:
        print(f"create: job alert items of the main board not read: {e.__class__.__name__}", file=sys.stderr, flush=True)
    return _boards.MAIN, known


def _jobalert_boards(who: str) -> list[tuple[str, "_boards.Board"]]:
    """(the words that say where, the board) for this board, then each other board of the machine that the front door's members file lists the caller `who` (a sign-in address) on. No such file, or no address: this board alone."""
    own = _boards.main_board()
    out = [("this board", own)]
    mine = dict(_members.board_ids_of(who) or ()) if who else {}
    if not mine:
        return out
    here = _door.settings().board
    others = [(_boards.board_name_of(b), b) for b in _boards.listing()[0] if not b.main]
    if main := _jobalert_main_board():
        others.append(main)
    return out + [(f"board {mine[bid]}", b) for bid, b in others if bid in mine and bid != here]


def _jobalert_shown_there(b: "_boards.Board", name: str, gid: str) -> str:
    """Another board's item as a call names it: `<board>#N` for an issue-numbered one (by that board's own [github] issues_letter), else its store id."""
    doc = _cfg.load(Path(b.config)) if b.config else {}
    letter = str((doc.get("github") or {}).get("issues_letter") or _gh.DEFAULT_LETTER).strip().lower()
    return f"{name}#{gid[1:]}" if gid[0] == letter else gid


def _jobalert_found(where: str, b: "_boards.Board", text: str) -> list[str]:
    """What one board holds about a job `text` names: a clause per open alert item, then one per pending failure that has no item yet. A file that cannot be read is skipped."""
    out: list[str] = []
    filed: set[str] = set()
    for p in sorted(b.store.glob("?/*.json")) if b.store is not None else []:
        if not (p.parent.name.isalpha() and p.stem.isdigit()):
            continue
        try:
            raw = p.read_bytes()
            if b'"job_alert"' not in raw or file_is_test(p):
                continue
            item = json.loads(raw)
            meta = item["metadata"]
            unit, host = str(meta["job_alert_unit"]), str(meta["job_alert_host"])
            if "job_alert" not in meta or not item_is_open(item) or not _jobalert_names(unit, text):
                continue
            gid = p.parent.name + p.stem
            ref = _gh.shown(gid) if b.main else _jobalert_shown_there(b, where.removeprefix("board "), gid)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        filed.add(_jobalert_mark(unit, host))
        mover = str(meta.get("mover") or "")
        out.append(f"{unit} on {host} already has a failure alert, {ref} on {where}, " + (f"moved by {_sr._session_label(mover)}" if mover else "with no mover named"))
    for p in sorted((b.state / "job_alert").glob("*.json")) if b.state is not None else []:
        rec = _jobalert_pending_read(p)
        if rec and _jobalert_mark(rec["unit"], rec["host"]) not in filed and _jobalert_names(rec["unit"], text):
            out.append(f"{rec['unit']} on {rec['host']} has failed and its alert item is about to be filed on {where}")
    return out


def create_line(subject: str, description: str, who: str) -> str:
    """The create reply's line when the new item's title or description names a job with a pending or open failure alert, on this board or on another one the caller `who` is a member of; "" otherwise.
    A note only, read from files with no lock: any failure gives what was found without it, and the create stands."""
    text = f"{subject}\n{description}"
    found: list[str] = []
    try:
        for where, b in _jobalert_boards(who):
            try:
                found += _jobalert_found(where, b, text)
            except Exception as e:  # noqa: BLE001  — one board that cannot be read never hides the others
                print(f"create: job alerts of {where} not read: {e.__class__.__name__}", file=sys.stderr, flush=True)
    except Exception as e:  # noqa: BLE001  — the item is filed
        print(f"create: job alerts not looked up: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return f"\n(job alert: {'; '.join(found)}: check that alert before working the same fix)" if found else ""
