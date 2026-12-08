"""file_reads.py: the counter of the reads that end on the registry files as their source (stage 5 of the registry on Postgres: when it stays at zero, the file branches can go).
A read is counted when the file exists (a missing file is not counted: nothing depended on it).

    note(reader)        one read of `members.json` or `board-addresses.json` as a source, by the reader named `reader`; never raises (the callers call it only when the file exists)
    counts(since=0.0)   {reader: reads} from the counter file, for the lines at or after `since` (epoch seconds)

Every read is counted in the process. A reader's first read, and then one read in each minute, writes one log line `registry: file read as source (<reader>)` and appends one line to the counter
file `<paths.state>/registry-file-reads.jsonl`: `{"at": <epoch seconds>, "reader": "<reader>", "reads": <the reads since the reader's last line>, "pid": <process id>}`. So a count of zero over
a period is no line in it, and a busy reader costs one small append a minute. A line holds no name, address or path. The folder is never made here: with no state directory, the log line only.
Read it with `stackshot registry file-reads [--hours N]`. The import (`registry/exchange.py`: a loader run by hand) is not a reader of the registry and does not count.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time

log = logging.getLogger("stackshot.registry")

FILE = "registry-file-reads.jsonl"
EVERY = 60.0                      # seconds: a reader writes one line per this
_lock = threading.Lock()
_pending: dict[str, int] = {}     # reader -> reads since its last line
_last: dict[str, float] = {}      # reader -> when its last line was written
_now = time.time


def reset() -> None:
    with _lock:
        _pending.clear(); _last.clear()


def _path() -> str | None:
    from stackshot.core import config as _cfg
    try:
        return str(_cfg.state(FILE))
    except Exception:      # noqa: BLE001  (no state directory configured)
        return None


def note(reader: str) -> None:
    try:
        now = _now()
        with _lock:
            n = _pending.get(reader, 0) + 1
            if reader in _last and 0 <= now - _last[reader] < EVERY:
                _pending[reader] = n
                return
            _pending[reader] = 0
            _last[reader] = now
        log.info("registry: file read as source (%s)", reader)      # info: a CLI run has no logging set up, so its stderr stays clean; the front door service logs at INFO
        p = _path()
        if p is None:
            return
        line = json.dumps({"at": round(now, 3), "reader": reader, "reads": n, "pid": os.getpid()}, separators=(",", ":")) + "\n"
        fd = os.open(p, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_CLOEXEC", 0), 0o600)
        try:
            os.write(fd, line.encode("utf-8"))
        finally:
            os.close(fd)
    except Exception:      # noqa: BLE001  (a counter that cannot write is no reason to fail a read)
        return


def counts(since: float = 0.0) -> dict[str, int]:
    out: dict[str, int] = {}
    p = _path()
    if p is None:
        return out
    try:
        with open(p, encoding="utf-8") as f:
            for raw in f:
                try:
                    d = json.loads(raw)
                    if d["at"] >= since:
                        out[d["reader"]] = out.get(d["reader"], 0) + int(d["reads"])
                except (ValueError, KeyError, TypeError):
                    continue
    except OSError:
        pass
    return out
