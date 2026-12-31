"""slots.py — the builders' test slots on the test hosts, shown in the machines' table on /runners ([runners] test_slots_dir and machine_readings_file; both "" = not used).

A reading comes from one of two places. The test runner that hands out the slots records them on the machine that starts the runs, which need not be the server's: that machine's puller reads
the record there (fleet/testslots.py, which checks each run's pid on that machine) and sends the reading with its poll, and this module keeps the last reading of each machine, in memory.
Or a collector writes a JSON file on the server's own machine, replaced by rename ([runners] machine_readings_file): {"schema": 1, "test_slots": the same shape, ...}. Only its test_slots part
is read, cut down by the same testslots.clean(), and only when the file changed. The server runs nothing. A reading carries the time it was taken: the counts of an old one, or of one that
did not read, are never handed to the page, which tells them as not read, never as no slot in use."""
from __future__ import annotations

import json
import os
import pathlib
import stat
import threading
import time
from typing import Any

from stackshot.core import config as _cfg
from stackshot.fleet import fleet as _fleet
from stackshot.fleet import testslots as _testslots

STALE_S = 180.0              # a puller sends one about every 50 s: the runs of a reading older than this are not handed on
FORGET_S = 24 * 3600.0       # a machine that has sent nothing for this long is dropped
MAX_FILE_BYTES = 1 << 20     # the readings file is never read past this
NO_MACHINE = frozenset({"testrun"})      # host names that are no machine: the one name the test runner gives its test VMs, on whichever machine each runs

_LOCK = threading.Lock()
_READINGS: dict[str, dict[str, Any]] = {}      # machine -> its last reading
_FILE: dict[str, Any] = {"path": "", "key": None, "now": None, "good": None}      # the readings file: its stat at the last read, what it holds now, and the last reading that was good


def clock() -> float:
    return time.time()


def folder() -> str:
    return str(_cfg.get("runners", "test_slots_dir") or "").strip()


def readings_file() -> str:
    return str(_cfg.get("runners", "machine_readings_file") or "").strip()


def enabled() -> bool:
    return bool(folder() or readings_file())


def _parse(data: bytes, now: float) -> dict[str, Any] | None:
    """The file's test_slots as a good reading; None for anything else."""
    if len(data) > MAX_FILE_BYTES:
        return None
    d = json.loads(data.decode("utf-8"))
    if not isinstance(d, dict) or type(d.get("schema")) is not int or d["schema"] != 1:
        return None
    r = _testslots.clean(d.get("test_slots"), now)
    return r if r and r["ok"] else None


def _from_file(path: str, now: float) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """(what the file holds now, the last good reading it held). The first is None when the file is missing, unreadable, too big, broken, of another schema or says it did not read."""
    with _LOCK:
        if _FILE["path"] != path:
            _FILE.update(path=path, key=None, now=None, good=None)
        try:
            fd = os.open(pathlib.Path(path).expanduser(), os.O_RDONLY | os.O_NONBLOCK)      # O_NONBLOCK: a pipe under this name does not hold the page
            try:
                st = os.fstat(fd)
                if not stat.S_ISREG(st.st_mode):
                    raise OSError("not a file")
                key = (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size)
                data = None
                if key != _FILE["key"]:
                    with os.fdopen(fd, "rb", closefd=False) as f:
                        data = f.read(MAX_FILE_BYTES + 1)
            finally:
                os.close(fd)
        except (OSError, RuntimeError):          # RuntimeError: a ~ with no home to expand
            _FILE.update(key=None, now=None)
        else:
            if data is not None:
                _FILE.update(key=key, now=None)      # a file that does not parse stays "nothing now" until it changes
                try:
                    _FILE["now"] = _parse(data, now)
                except (ValueError, RecursionError):
                    pass
        _FILE["good"] = _FILE["now"] or _FILE["good"]
        if _FILE["good"] and now - _FILE["good"]["at"] > FORGET_S:
            _FILE["good"] = None
        return _FILE["now"], _FILE["good"]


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
        _FILE.update(path="", key=None, now=None, good=None)


def _key(host: str, ren: dict[str, str]) -> str:
    return "" if host.lower() in NO_MACHINE else _fleet.current_name(host, ren)      # "": the record names no machine


def latest() -> dict[str, Any] | None:
    """The machines' last readings and the file's as one, for a page: None when the feature is off. A host that a reading older than STALE_S lists is None in `hosts`: its counts are not
    known now, so none of them is handed on. `ok`: a reading that is live read, and names a host. `bad`: the records such readings could not read. `old`: host -> (machine, time) of the
    oldest old reading that lists it. `last`: (machine, time) of the newest reading when none is live, else None.

    With a readings file, a live one is the word on the hosts it lists and no old polled reading counts; one that is not live (missing, broken, old) stands only for the hosts no live polled
    reading lists. The machine in `old` and `last` is then None (the file has no sender, so none is named) and the time is that of the newest good reading."""
    if not enabled():
        return None
    now = clock()
    ren = _fleet.renamed()
    path = readings_file()
    with _LOCK:
        for m in [m for m, r in _READINGS.items() if now - r["at"] > FORGET_S]:
            del _READINGS[m]
        sent = sorted(_READINGS.items(), key=lambda kv: kv[1]["at"])
    newest = {_fleet.current_name(m, ren): r for m, r in sent}      # oldest first, so a renamed machine's reading under its former name is not a second machine's
    readings: list[tuple[str | None, dict[str, Any], bool]] = [(m, r, now - r["at"] <= STALE_S) for m, r in newest.items()]      # (sender, or None for the file; reading; live)
    in_file: set[str] = set()      # hosts the live file lists: polled readings say nothing of them
    polled: set[str] = set()       # hosts a live polled reading lists: a file that is not live says nothing of them
    if path:
        cur, good = _from_file(path, now)
        if cur and now - cur["at"] <= STALE_S:
            readings = [x for x in readings if x[2]] + [(None, cur, True)]
            in_file = {_key(h, ren) for h in cur["hosts"]}
        elif good:
            polled = {_key(h, ren) for _m, r, live in readings if live and r["ok"] for h in r["hosts"]}
            readings.append((None, good, False))
    readings.sort(key=lambda x: x[1]["at"])
    hosts: dict[str, dict[str, Any]] = {}
    old: dict[str, tuple[str | None, float]] = {}
    for machine, r, live in readings:                      # oldest first: a host's total is the newest one's
        if not r["ok"]:
            continue
        for name, h in sorted(r["hosts"].items(), key=lambda kv: _fleet.current_name(kv[0], ren) == kv[0]):      # a total under the current name wins over one left under a former name
            key = _key(name, ren)
            if key in (polled if machine is None else in_file):
                continue
            if not live:
                if path:
                    old[key] = (None, r["at"])
                else:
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
    fresh = [r for _m, r, live in readings if live]
    read = [r for r in fresh if r["ok"]]
    last = None
    if not fresh:
        said = [(None if path else m, r["at"]) for m, r, _live in readings if r["ok"] or not path]
        last = said[-1] if said else None
    return {"ok": any(r["hosts"] for r in read), "hosts": {k: None if k in old else hosts[k] for k in sorted(hosts, key=lambda k: (not k, k))}, "old": old,
            "last": last, "bad": sum(r["bad"] for r in read) + (len(fresh) - len(read) if read else 0)}
