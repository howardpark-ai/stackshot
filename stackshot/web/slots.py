"""slots.py — the builders' test slots on the test hosts, shown under the CI runners on /runners ([runners] test_slots_dir; "" = not used).

The test runner that hands out the slots records them on the machine that starts the runs, which need not be the server's. That machine's puller reads the record there (fleet/testslots.py,
which checks each run's pid on that machine) and sends the reading with its poll; this module keeps the last reading of each machine, in memory, for the page. The server reads no file
and runs nothing. A reading carries the time it was taken: an old one is shown as old, and with none the slots are told as not readable, never as no slot in use."""
from __future__ import annotations

import threading
import time
from typing import Any

from stackshot.core import config as _cfg
from stackshot.fleet import testslots as _testslots

STALE_S = 180.0              # a puller sends one about every 50 s: a reading older than this is told as old
FORGET_S = 24 * 3600.0       # a machine that has sent nothing for this long is dropped

_LOCK = threading.Lock()
_READINGS: dict[str, dict[str, Any]] = {}      # machine -> its last reading, with "good": when it last read its record


def clock() -> float:
    return time.time()


def folder() -> str:
    return str(_cfg.get("runners", "test_slots_dir") or "").strip()


def receive(machine: str, payload: Any) -> None:
    """A poll of `machine` carried facts.test_slots."""
    r = _testslots.clean(payload, clock())
    if r is None:
        return
    with _LOCK:
        r["good"] = r["at"] if r["ok"] else (_READINGS.get(machine) or {}).get("good", 0.0)
        _READINGS[machine] = r


def reset() -> None:
    with _LOCK:
        _READINGS.clear()


def latest() -> dict[str, Any] | None:
    """The machines' last readings as one, for a page: None when the feature is off; `at` 0 with none. `at` is the oldest of the readings shown, so one old machine is said."""
    if not folder():
        return None
    now = clock()
    with _LOCK:
        for m in [m for m, r in _READINGS.items() if now - r["at"] > FORGET_S]:
            del _READINGS[m]
        readings = sorted(_READINGS.values(), key=lambda r: r["at"])
    read = [r for r in readings if r["ok"]]
    hosts: dict[str, dict[str, Any]] = {}
    for r in read:                                   # oldest first: a host's total is the newest one's
        for name, h in r["hosts"].items():
            row = hosts.setdefault(name, {"total": 0, "running": [], "waiting": []})
            row["total"] = h["total"] or row["total"]
            row.update({k: h[k] for k in ("kind", "on") if k in h})
            row["running"] += h["running"]
            row["waiting"] += h["waiting"]
    for row in hosts.values():
        for k in ("running", "waiting"):
            row[k].sort(key=lambda x: x["since"] or now)
    at = (read or readings)[0 if read else -1]["at"] if readings else 0.0
    return {"at": at, "good": max((r["good"] for r in readings), default=0.0), "ok": bool(read), "hosts": dict(sorted(hosts.items())),
            "bad": sum(r["bad"] for r in read) + (len(readings) - len(read) if read else 0)}
