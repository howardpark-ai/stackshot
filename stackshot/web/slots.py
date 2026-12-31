"""slots.py — the builders' test slots on the test hosts, shown in the machines' table on /runners ([runners] test_slots_dir; "" = not used).

The test runner that hands out the slots records them on the machine that starts the runs, which need not be the server's. That machine's puller reads the record there (fleet/testslots.py,
which checks each run's pid on that machine) and sends the reading with its poll; this module keeps the last reading of each machine, in memory, for the page. The server reads no file
and runs nothing. A reading carries the time it was taken: the counts of an old one, or of one that did not read, are never handed to the page, which tells them as not read,
never as no slot in use."""
from __future__ import annotations

import threading
import time
from typing import Any

from stackshot.core import config as _cfg
from stackshot.fleet import fleet as _fleet
from stackshot.fleet import testslots as _testslots

STALE_S = 180.0              # a puller sends one about every 50 s: the runs of a reading older than this are not handed on
FORGET_S = 24 * 3600.0       # a machine that has sent nothing for this long is dropped
NO_MACHINE = frozenset({"testrun"})      # host names that are no machine: the one name the test runner gives its test VMs, on whichever machine each runs

_LOCK = threading.Lock()
_READINGS: dict[str, dict[str, Any]] = {}      # machine -> its last reading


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
        _READINGS[machine] = r


def reset() -> None:
    with _LOCK:
        _READINGS.clear()


def latest() -> dict[str, Any] | None:
    """The machines' last readings as one, for a page: None when the feature is off. A host that a reading older than STALE_S lists is None in `hosts`: its counts are not known
    now, so none of them is handed on. `ok`: a reading that is not old read, and names a host. `bad`: the records such readings could not read. `old`: host -> (machine,
    time) of the oldest old reading that lists it. `last`: (machine, time) of the newest reading when every one is old, else None."""
    if not folder():
        return None
    now = clock()
    ren = _fleet.renamed()
    with _LOCK:
        for m in [m for m, r in _READINGS.items() if now - r["at"] > FORGET_S]:
            del _READINGS[m]
        sent = sorted(_READINGS.items(), key=lambda kv: kv[1]["at"])
    newest = {_fleet.current_name(m, ren): r for m, r in sent}      # oldest first, so a renamed machine's reading under its former name is not a second machine's
    readings = sorted(newest.items(), key=lambda kv: kv[1]["at"])
    fresh = [r for _m, r in readings if now - r["at"] <= STALE_S]
    hosts: dict[str, dict[str, Any]] = {}
    old: dict[str, tuple[str, float]] = {}
    for machine, r in readings:                      # oldest first: a host's total is the newest one's
        if not r["ok"]:
            continue
        for name, h in sorted(r["hosts"].items(), key=lambda kv: _fleet.current_name(kv[0], ren) == kv[0]):      # a total under the current name wins over one left under a former name
            key = "" if name.lower() in NO_MACHINE else _fleet.current_name(name, ren)      # "": the record names no machine
            if now - r["at"] > STALE_S:
                old.setdefault(key, (machine, r["at"]))
            row = hosts.setdefault(key, {"total": 0, "running": [], "waiting": []})
            row["total"] = h["total"] or row["total"]
            row["running"] += h["running"]
            row["waiting"] += h["waiting"]
    for row in hosts.values():
        for k in ("running", "waiting"):
            row[k].sort(key=lambda x: x["since"] or now)
    if len(hosts) > 1 and "" in hosts and not (hosts[""]["running"] or hosts[""]["waiting"]):
        del hosts[""]                                # an idle total of no machine says nothing beside the machines' own
    read = [r for r in fresh if r["ok"]]
    return {"ok": any(r["hosts"] for r in read), "hosts": {k: None if k in old else hosts[k] for k in sorted(hosts, key=lambda k: (not k, k))}, "old": old,
            "last": (readings[-1][0], readings[-1][1]["at"]) if readings and not fresh else None,
            "bad": sum(r["bad"] for r in read) + (len(fresh) - len(read) if read else 0)}
