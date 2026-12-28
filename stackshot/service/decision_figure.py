"""decision_figure.py: the decision-to-live figure the server keeps: the CI runners page draws it (web/ui/runners.py) and the weekly release report reads it (`GET /client/decision-time`).

Nothing is computed here. tools/decision_time_report.py --all-boards prints the record, and this module runs it in a process of its own, on a thread of its own, once per EVERY_S: it reads the store's git
History for every finished item, so a page draw never does. The last record is kept in <paths.state>/decision-time.json, so a restart draws it at once; a run that fails keeps it."""
from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path
from typing import Any

from stackshot import paths as _paths
from stackshot.core import config as _cfg
from stackshot.core import interp as _interp
from stackshot.core import members as _members
from stackshot.service import decision_time as _decision_time
from stackshot.service import jobs as _jobs_svc
from stackshot.core import atomic as _atomic
from stackshot.core import proc as _proc

log = logging.getLogger("stackshot.decision_figure")

EVERY_S = 3600
TIMEOUT_S = 1800
TOOL = _paths.ROOT / "tools" / "decision_time_report.py"
ACTIVE = False      # the server's schedule runs (web/server.py): until the first record the page says it is counting
DATA: dict[str, Any] | None = None
FAILED = False      # the last count failed, so the record shown is an older one
SHOWN = ("generated", "days", "repos", "unrecorded", "open", "unread", "left_out")      # what a reader is given; the boards' own rows stay on the server


def path() -> Path:
    return _cfg.state("decision-time.json")


def _valid(d: Any) -> bool:
    return isinstance(d, dict) and all(isinstance(d.get(k), list) for k in ("repos", "unrecorded", "open", "unread", "boards", "unreadable")) and isinstance(d.get("merged"), dict) and isinstance(d.get("generated"), (int, float))


def read() -> dict[str, Any] | None:
    """The last record, or None when there is none yet."""
    global DATA
    if DATA is None:
        try:
            kept = json.loads(path().read_text(encoding="utf-8"))
            DATA = kept if _valid(kept) else None
        except (OSError, ValueError):
            pass
    return DATA


def refresh() -> bool:
    """One run of the tool; True when its record replaced the last one."""
    global DATA, FAILED
    try:
        r = _proc.run(_interp.resilient([sys.executable, str(TOOL), "--all-boards"]), text=True, timeout=TIMEOUT_S, cwd=str(_paths.ROOT))
        got = json.loads(r.stdout) if r.returncode == 0 else None
        if not _valid(got):
            raise RuntimeError(((r.stderr.strip().splitlines() or r.stdout.strip().splitlines() or [""])[-1] or f"exit {r.returncode}")[:200])
        p = path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        _atomic.write_text(p, json.dumps(got), tmp=tmp)
    except Exception as e:  # noqa: BLE001  (the page keeps the last record)
        log.warning("decision-to-live figure not counted: %r", e)
        FAILED = True
        return False
    DATA, FAILED = got, False
    return True


def stale(record: dict[str, Any], now: float) -> bool:
    return FAILED or now - record["generated"] > 2 * EVERY_S


def _member_of(config: str, viewer: str) -> bool:
    """Whether the person signed in as `viewer` is a member of the board of this config file ("" the board this server serves). "" as the viewer is the one member of a one-member board
    whose sign-in is left to the edge, and nobody on a board of several. A config that cannot be read has no members."""
    try:
        people = _members.build(_cfg.load(Path(config))) if config else _members.members()
    except Exception as e:  # noqa: BLE001  (not readable: nobody's)
        log.warning("decision-to-live: members of %s not read: %r", config, e)
        return False
    if viewer:
        return any(viewer in p.emails for p in people)
    own = _members.members()
    if len(own) != 1:
        return False
    return not config or any(set(own[0].emails) & set(p.emails) or p.name == own[0].name for p in people)


def seen_by(record: dict[str, Any], viewer: str) -> dict[str, Any] | None:
    """What the CI runners page draws: the record's last PAGE_HOURS before its count, over the boards `viewer` is a member of, added up from those alone; None when they are on none of them."""
    boards = [b for b in record["boards"] if _member_of(b["config"], viewer)]
    unreadable = [u for u in record["unreadable"] if _member_of(u["config"], viewer)]
    if not boards and not unreadable:
        return None
    merged = record.get("daily_merged")      # none in a record kept by an earlier version
    return {"generated": record["generated"], **_decision_time.recent(boards, unreadable, record["merged"], record["generated"] - _decision_time.PAGE_HOURS * 3600),
            "series": _decision_time.daily(boards, record["generated"]),
            "pace": None if merged is None else _decision_time.pace(boards, unreadable, merged, record["generated"])}


def _site_admins() -> list[_members.Person]:
    """The admins of the site: on a board of an instance that is not the main one, the instance's, never this board's alone."""
    main = getattr(_cfg.CFG, "instance", None)
    if main is None:
        return _members.admins()
    people = _members.build(main)
    return [p for p in people if p.admin] or people[:1]


def loop() -> None:
    """The server's schedule. A record younger than EVERY_S (one a restart finds) is left to its age."""
    while True:
        kept = read()
        wait = EVERY_S - (time.time() - kept["generated"]) if kept and "daily_merged" in kept else 0      # a record with no daily counts is from an earlier version: counted again at once
        if wait > 0:
            time.sleep(min(wait, EVERY_S))
        if not refresh():
            time.sleep(EVERY_S)


def client_read(machine: str) -> tuple[int, str, str]:
    """`GET /client/decision-time` → (status, content type, body). The answer covers every board of the machine, so only a site admin's token or an operations token reads it."""
    member, operations = _jobs_svc._rights(machine)
    if not (operations or any(p.name == member for p in _site_admins())):
        return 403, "text/plain", "only a site admin's token or an operations token reads this"
    got = read()
    if got is None:
        return 503, "text/plain", "not counted yet"
    return 200, "application/json", json.dumps({k: got[k] for k in SHOWN if k in got}, ensure_ascii=False)
