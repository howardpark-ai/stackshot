"""audit.py — the server side of the daily board audit (a script; the audit agent is the alternative mode).

The module note is in docs/audit-modules.md. Warnings: a run record with a null `finished` that started two hours or more ago is a crashed run and holds no new cue back. Switching `[audit] mode` back to "agent" is the rollback.
"""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import contextlib
import datetime as dt
import fcntl
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from stackshot import paths as _paths

REGISTRY_ENV = "STACKSHOT_AUDIT_REGISTRY"      # "1" in the environment of a run the registry-level audit starts for one board (all_boards.py): a board with no [audit] enabled is audited too
HERE = _paths.ROOT
from stackshot.core import config as _cfg  # noqa: E402
from stackshot.core.lines import append_record  # noqa: E402
from stackshot.core import interp as _interp  # noqa: E402  — a missing interpreter (its uv environment deleted) never stops a delivery
from stackshot.core import proc as _proc  # noqa: E402
from stackshot.audit.run_records import _epoch, last, running, runs  # noqa: E402, F401  — the records are read there; callers go on reading them here

FINDINGS_LOG = "findings-log.jsonl"   # <audit state>/findings-log.jsonl: audit_run.log_findings appends to it, audit_overview reads it
PUSH = [sys.executable, _paths.program("fleet", "push")]


def state_dir() -> Path:
    """<paths.state>/audit, made on first use (a folder that is there is only returned, so a read-only copy that reads the records does not write)."""
    d = _cfg.state("audit")
    if not d.is_dir():
        d.mkdir(parents=True, exist_ok=True)
    return d


def _when(ts: float) -> str:
    """An epoch as the server writes a time elsewhere (the message envelope): 2099-03-05 05:00 UTC (the zone's own abbreviation)."""
    return dt.datetime.fromtimestamp(float(ts), _cfg.tz()).strftime("%Y-%m-%d %H:%M %Z")


def next_run(now: float | None = None) -> float | None:
    """The epoch of the next scheduled run ([audit] at, each time of it in the [instance] timezone, as the timer has it: the soonest of today's
    times still ahead, else the first of tomorrow's), or None when the audit is not enabled. A run at exactly `now` counts as gone."""
    if not _cfg.audit_enabled():
        return None
    z = _cfg.tz()
    t = dt.datetime.fromtimestamp(time.time() if now is None else now, z)
    if _cfg.audit_hourly():      # `at = "hourly"`: the top of the next hour
        return (t.replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1)).timestamp()
    best: float | None = None
    for day in (t.date(), t.date() + dt.timedelta(days=1)):
        for hhmm in _cfg.audit_at():
            hh, mm = (int(x) for x in hhmm.split(":"))
            at = dt.datetime(day.year, day.month, day.day, hh, mm, tzinfo=z)
            if at > t and (best is None or at.timestamp() < best):
                best = at.timestamp()
    return best


def status(now: float | None = None) -> dict[str, Any]:
    """GET /audit/status: whether the audit is on, its agent, whether a run is in progress and since when, the last run in
    brief (its findings as a count) and the next scheduled run. Every time in it (`running_since`, the last run's `started` and
    `finished`, `next`) is epoch seconds or null, whether the record holds a number or an ISO-8601 string."""
    run = running(now)
    rec = last()
    brief = None
    if rec is not None:
        f = rec.get("findings")
        brief = {"date": rec.get("date"), "started": _epoch(rec.get("started")), "finished": _epoch(rec.get("finished")),
                 "items_read": rec.get("items_read"),
                 "findings": len(f) if isinstance(f, list) else (f if isinstance(f, int) and not isinstance(f, bool) else 0),
                 "by_category": rec.get("by_category") or {}, "by_session": rec.get("by_session") or {}}
    return {"enabled": _cfg.audit_enabled(), "agent": _cfg.audit_agent(), "running": run is not None,
            "running_since": _epoch(run.get("started")) if run else None, "last": brief, "next": next_run(now)}


def _push(agent: str, text: str) -> tuple[bool, str]:
    """One line to the agent through push.py (the message source, as the wake pass sends). → (delivered, push.py's answer:
    its last stdout line, and its last stderr line when there is one)."""
    try:
        r = _proc.run([*_interp.resilient(PUSH), "--from", "stackshot audit", agent, text], text=True, timeout=110,
                      env={**os.environ, "ANCHOR_PUSH_SOURCE": "msg"})
        out = (r.stdout.strip().splitlines() or [""])[-1]
        err = (r.stderr.strip().splitlines() or [""])[-1]
    except subprocess.TimeoutExpired:
        return False, "push.py did not return within 110 s"
    except Exception as e:  # noqa: BLE001
        return False, f"push.py failed: {e}"
    return out.startswith("delivered"), (out or "no result") + (f" — {err}" if err else "")


def _log(reason: str, code: int, text: str, now: float) -> None:
    try:
        append_record(state_dir() / "cues.jsonl", {"ts": now, "reason": reason, "code": code, "text": text})
    except Exception as e:  # noqa: BLE001
        print(f"audit: cue log not written: {e}", file=sys.stderr, flush=True)


def _spawn_run(started: float) -> None:
    """Start `audit.py run --started <epoch>` as a process of its own (a new session: it outlives the server's request and a restart of the server). The server's button path; the child checks
    that the running record `started` names is there before it does anything. Its output goes to <audit state>/run.log, so a crash that happens before the run can write its own record is not silent."""
    with open(state_dir() / "run.log", "a", encoding="utf-8") as log:
        log.write(f"--- {_when(started)}: audit.py run --started {float(started)!r}\n")
        log.flush()
        subprocess.Popen([*_interp.resilient([sys.executable, _paths.program("audit", "audit")]), "run", "--started", repr(float(started))],
                         stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True, cwd=str(HERE))


@contextlib.contextmanager
def _cue_lock():
    """An exclusive flock on <audit state>/cue.lock, held while a cue checks that no run is in progress and writes the running record, so two cues at once cannot both pass the check. Held for
    milliseconds, never across a run. A lock file that cannot be opened lets the cue go on without it (a note on stderr)."""
    try:
        f = open(state_dir() / "cue.lock", "a+")
    except OSError as e:
        print(f"audit: cue lock not taken: {e}", file=sys.stderr, flush=True)
        yield
        return
    with f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def claim(now: float) -> tuple[int, str]:
    """Under the lock: the guards a run has to pass and, in script mode, the running record. -> (202, "") the running record for `now` is written and the caller is to run the audit · (409, text) a run
    is in progress · (404, text) the audit is not enabled · (0, "") the mode is "agent": no record, the caller cues the agent. Used by `cue` and by `audit.py run`."""
    with _cue_lock():
        run = running(now)
        if run is not None:
            return 409, f"an audit is running since {_when(_epoch(run.get('started')))}"
        if not _cfg.audit_enabled() and not (os.environ.get(REGISTRY_ENV) == "1" and _cfg.audit_registry_on()):
            return 404, "the audit is not enabled on this instance ([audit] enabled)"
        if _cfg.audit_mode() != "script":
            return 0, ""
        from stackshot.audit import audit_run as _run  # noqa: PLC0415 — only a script-mode run needs it
        _run.start_record(now)
        return 202, ""


def _cue_script(now: float, inline: bool) -> tuple[int, str]:
    """Script mode, the running record written by `claim`: run the audit now. `inline` (the command line, the timer's unit): in this process; -> 202 and the run's one-line summary when it ends. Not inline
    (the server's button): start the run as a detached process and answer at once. A run that dies has finished its own record (with `error`), so the next cue is not held back."""
    from stackshot.audit import audit_run as _run  # noqa: PLC0415
    if inline:
        try:
            rec = _run.run(now=now, started=now)
        except Exception as e:  # noqa: BLE001 — the run has written its record as finished with the error; the cue log says why
            return 503, f"the audit run failed: {type(e).__name__}: {e}"
        return 202, f"audit run: {rec['items_read']} open items · {len(rec['findings'])} findings · {rec['calls']['made']} model call(s)"
    try:
        _spawn_run(now)
    except Exception as e:  # noqa: BLE001
        try:
            _run._record_path(now).unlink()
        except OSError:
            pass
        return 503, f"the audit run could not be started: {e}"
    return 202, "audit run started"


def cue(reason: str, now: float | None = None, inline: bool = False) -> tuple[int, str]:
    """The one entry point for the timer and the button: start the audit now. `[audit] mode` decides how: "script" runs audit_run.py (in this process when `inline`, else as a detached process);
    "agent" cues the audit agent with one line. -> (HTTP code, text): 202 started or delivered · 409 a run is in progress · 404 the audit is not enabled · 503 it could not start (agent mode: the
    agent is not live). The check and the running record are written under one exclusive lock (`claim`). Every cue is logged to cues.jsonl, whatever its outcome."""
    now = time.time() if now is None else now
    reason = str(reason or "").strip() or "unspecified"
    code, text = claim(now)
    if code == 202:
        code, text = _cue_script(now, inline)
    elif code == 0:
        agent = _cfg.audit_agent()
        line = (f"[stackshot] Audit now ({reason}, {_when(now)}): run the audit as your brief says, write the run record, "
                "report as usual.")
        ok, said = _push(agent, line)
        code, text = (202, f"audit cued to {agent}") if ok else (503, f"the audit agent {agent} is not running: {said}")
    _log(reason, code, text, now)
    return code, text


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) == 2 and argv[0] == "cue":
        code, text = cue(argv[1], inline=True)
        print(text)
        return 0 if code == 202 else 1
    if len(argv) == 3 and argv[0] == "cue" and argv[2] == "--registry":      # a run for one board of the registry (all_boards.py): a run in progress or a board that opted out is no failure
        os.environ[REGISTRY_ENV] = "1"
        code, text = cue(argv[1], inline=True)
        print(text)
        return 0 if code in (202, 404, 409) else 1
    if argv[:1] == ["boards"]:
        from stackshot.audit import all_boards  # noqa: PLC0415 — only the boards verb needs it
        return all_boards.main(argv[1:])
    if argv == ["status"]:
        print(json.dumps(status(), ensure_ascii=False, indent=2))
        return 0
    if argv == ["red-minutes"]:
        from stackshot.audit import red_minutes  # noqa: PLC0415 — only this verb needs it
        print(json.dumps(red_minutes.view(), ensure_ascii=False, indent=2))
        return 0
    if argv[:1] == ["run"]:
        from stackshot.audit import audit_run  # noqa: PLC0415 — only the run verb needs it
        return audit_run.main(argv[1:])
    if argv[:1] == ["scan"]:
        from stackshot.tools import rulebook_scan  # noqa: PLC0415 — only the scan verb needs it
        return rulebook_scan.main(["run", *argv[1:]])
    if argv[:1] == ["refusals"]:
        from stackshot.tools import refusal_report  # noqa: PLC0415 — only the refusals verb needs it
        return refusal_report.main(["run", *argv[1:]])
    if argv[:1] == ["catches"]:
        from stackshot.tools import catch_report  # noqa: PLC0415 — only the catches verb needs it
        return catch_report.main(["run", *argv[1:]])
    if argv[:1] == ["crossings"]:
        from stackshot.tools import crossing_report  # noqa: PLC0415 — only the crossings verb needs it
        return crossing_report.main(["run", *argv[1:]])
    if argv[:1] == ["next-check"]:
        from stackshot.tools import next_report  # noqa: PLC0415 — only the next-check verb needs it
        return next_report.main(argv[1:])
    if argv[:1] == ["board-check"]:
        from stackshot.tools import board_report  # noqa: PLC0415 — only the board-check verb needs it
        return board_report.main(argv[1:])
    if argv[:1] == ["page-agents"]:
        from stackshot.audit import page_agents  # noqa: PLC0415 — only the page-agents verb needs it
        return page_agents.main(argv[1:])
    if argv[:1] == ["registry"]:
        from stackshot.tools import registry_report  # noqa: PLC0415 — only the registry verb needs it
        return registry_report.main(argv[1:])
    if argv[:1] == ["orphans"] and set(argv[1:]) <= {"--apply"}:
        return orphans("--apply" in argv)
    print("usage: audit.py cue <reason> | boards [--after-scans] [--dry-run] | run [--dry-run] | status | red-minutes | scan [--weekly] [--dry-run] | refusals [--dry-run] [--force] [--week DATE] | catches [--dry-run] [--force] [--day DATE] | crossings [--dry-run] [--force] [--day DATE] | next-check [--line|--json] | board-check [--line|--json] | page-agents [--line|--json] | registry [--line|--json] | orphans [--apply]", file=sys.stderr)
    return 2


def orphans(apply: bool) -> int:
    """By hand: the open items whose mover is a session that is gone, and where each would go (a dry run, nothing written), or with --apply the hand-over itself (the daily run makes it too). The server makes the
    check, so this needs the server reached → exit 0, 1 refused or not reached."""
    from stackshot.fleet import client as _client  # noqa: PLC0415 — only this verb needs it
    status, d = _client.orphan_handover(apply)
    if status != 200:
        print(f"audit: orphan hand-over not run [{status}] {str(d.get('error') or d)[:300]}", file=sys.stderr)
        return 1
    if not d.get("checked"):
        print(f"audit: not checked ({d.get('note')})")
        return 0
    verb = "handed over" if d.get("applied") else "would move"
    print(f"audit: {d.get('read')} open items read · {d.get('found')} with a mover that is gone · {len(d.get('moved') or [])} {verb} · {len(d.get('left') or [])} with no live successor" + ("" if d.get("applied") else " (a dry run: nothing written, nobody told)"))
    if not d.get("applied") and d.get("note"):
        print(f"audit: {d['note']}")
    for m in d.get("moved") or []:
        print(f"  {m.get('id')} · {m.get('from') or 'no session'} → {m.get('to')} · {m.get('why')}")
    for m in d.get("left") or []:
        print(f"  {m.get('id')} · {m.get('from') or 'no session'} · no live agent to take it ({m.get('project')}): {m.get('why')}")
    if d.get("over_cap"):
        print(f"  {d['over_cap']} more over the cap of one run, left for the next")
    return 0


if __name__ == "__main__":
    sys.exit(main())
