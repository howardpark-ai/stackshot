"""decision_figure.py: the decision-to-live figure the server keeps: the CI runners page draws it (web/ui/runners.py) and the weekly release report reads it (`GET /client/decision-time`).

Nothing is computed here. tools/decision_time_report.py --all-boards prints the record, and this module runs it in a process of its own, on a thread of its own, once per EVERY_S: it reads the store's git
History for every finished item, so a page draw never does. The last record is kept in <paths.state>/decision-time.json, so a restart draws it at once; a run that fails keeps it."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from stackshot import paths as _paths
from stackshot.core import config as _cfg
from stackshot.core import interp as _interp
from stackshot.core import members as _members
from stackshot.service import jobs as _jobs_svc

log = logging.getLogger("stackshot.decision_figure")

EVERY_S = 3600
TIMEOUT_S = 1800
TOOL = _paths.ROOT / "tools" / "decision_time_report.py"
ACTIVE = False      # the server's schedule runs (web/server.py): until the first record the page says it is counting
DATA: dict[str, Any] | None = None


def path() -> Path:
    return _cfg.state("decision-time.json")


def _valid(d: Any) -> bool:
    return isinstance(d, dict) and all(isinstance(d.get(k), list) for k in ("repos", "unrecorded", "open", "unread")) and isinstance(d.get("generated"), (int, float))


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
    global DATA
    try:
        r = subprocess.run(_interp.resilient([sys.executable, str(TOOL), "--all-boards"]), capture_output=True, text=True, timeout=TIMEOUT_S, cwd=str(_paths.ROOT))
        got = json.loads(r.stdout) if r.returncode == 0 else None
        if not _valid(got):
            raise RuntimeError(((r.stderr.strip().splitlines() or r.stdout.strip().splitlines() or [""])[-1] or f"exit {r.returncode}")[:200])
        p = path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(got), encoding="utf-8")
        os.replace(tmp, p)
    except Exception as e:  # noqa: BLE001  (the page keeps the last record)
        log.warning("decision-to-live figure not counted: %r", e)
        return False
    DATA = got
    return True


def loop() -> None:
    """The server's schedule. A record younger than EVERY_S (one a restart finds) is left to its age."""
    while True:
        kept = read()
        wait = EVERY_S - (time.time() - kept["generated"]) if kept else 0
        if wait > 0:
            time.sleep(min(wait, EVERY_S))
        if not refresh():
            time.sleep(EVERY_S)


def client_read(machine: str) -> tuple[int, str, str]:
    """`GET /client/decision-time` → (status, content type, body). The record covers every board of the machine, as the admin's /runners page shows it, so a token reads it only when its member is an
    admin or it holds the operations mark."""
    member, operations = _jobs_svc._rights(machine)
    if not (operations or any(p.name == member for p in _members.admins())):
        return 403, "text/plain", "only an admin's token or an operations token reads this"
    got = read()
    if got is None:
        return 503, "text/plain", "not counted yet"
    return 200, "application/json", json.dumps(got, ensure_ascii=False)
