"""vouches.py: what sala vouched for, a front agent's relay of the owner's typed words, kept for a short life.

sala reads the front agent's transcript, which the server cannot (or cannot trust a client's copy of). When a quote the agent relays is in a human-typed message of that agent's own transcript, sala
tells the server so over its own key's pass (service/said_vouch.py is the call and the check); the server keeps the vouch here: {id, agent, quote (the text of his message, whitespace squeezed), ts (the
message's clock), at (when sala vouched)}. A `said` sent as plain text by that agent whose quote lies in a live vouch's text is stored as checked (gates.gate_said).

A vouch lives `LIFE` seconds from the moment it was made. sala never sends an accepted one again, so the live ones are also written to `<state>/FILE` and read back after a restart. The file holds text a
person typed: it is mode 0600, written whole (a temporary file renamed over it), rewritten without a vouch when that vouch's life ends, removed when none is left, and never logged. A file that cannot be
read is dropped with one line naming the error's type, and the server goes on. With no state dir configured, and on a read-only standby copy, nothing is written.
At most `MAX` live vouches are held (the oldest goes first). Imports from core only: every layer may import it."""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any

from stackshot.core import config as _cfg
from stackshot.core import readonly as _ro
from stackshot.core.text import one_line

LIFE = 900.0            # seconds a vouch stays live after sala made it
MAX = 200               # live vouches held at once
TEXT_MAX = 4000         # characters of one vouched message
FILE = "said_vouches.json"          # under the state dir, so each board's server keeps its own
FILE_MAX = 8_000_000    # bytes read back: MAX rows of TEXT_MAX characters, each escaped, fit under it

_LOCK = threading.Lock()
_ROWS: list[dict[str, Any]] = []
_LOADED = False                             # has this process read the file?
_TIMER: threading.Timer | None = None       # rewrites the file when the oldest vouch's life ends


MIN_QUOTE = 8           # non-space characters of a quote a vouch may cover (a shorter piece of a message proves nothing)


def squeeze(text: Any) -> str:
    """The text on one line, whitespace runs as one space (the way a quote is compared with a message)."""
    return one_line(text)


def put(agent: str, text: str, ts: float | None, now: float | None = None) -> dict[str, Any]:
    """Keep a vouch of `agent` (the key the project page lists it under) for the message `text` of clock `ts` (None: the message has no clock of its own) → the row.
    Its `id` names the MESSAGE, not the vouch: a hash of the agent, the message's clock (when it has one) and the squeezed text, never the time of the vouch. So a second vouch of the same message is the same id: the row is
    kept once, its life renewed (`at` = now) and its first clock kept; what a stored entry names as its message (`vouch:<id>`) is then the same string every time, and the one-use check on the item sees a message it already holds."""
    now = time.time() if now is None else now
    t = squeeze(text)
    ident = f"{agent}\0{t}" if ts is None else f"{agent}\0{float(ts)!r}\0{t}"
    vid = hashlib.sha256(ident.encode()).hexdigest()[:12]
    with _LOCK:
        _load(now)
        _prune(now)
        old = next((r for r in _ROWS if r["id"] == vid), None)
        row = {"id": vid, "agent": agent, "text": t, "ts": old["ts"] if old else float(now if ts is None else min(ts, now)), "at": float(now)}
        if old:
            _ROWS.remove(old)
        _ROWS.append(row)
        del _ROWS[:-MAX]
        _keep(now)
    return dict(row)


def _prune(now: float) -> bool:
    """Drop the vouches past their life → whether any went (the caller holds _LOCK)."""
    held = len(_ROWS)
    _ROWS[:] = [r for r in _ROWS if now - r["at"] <= LIFE]
    return len(_ROWS) != held


def covering(agent: str, quote: str, now: float | None = None) -> dict[str, Any] | None:
    """The newest live vouch of `agent` whose text holds `quote` (whitespace aside), else None."""
    now = time.time() if now is None else now
    q = squeeze(quote)
    if not q:
        return None
    with _LOCK:
        _load(now)
        if _prune(now):
            _keep(now)
        return next((dict(r) for r in reversed(_ROWS) if r["agent"] == agent and q in r["text"]), None)


def load() -> None:
    """The server's start: read what the last process kept and drop what has expired, before anyone asks."""
    with _LOCK:
        _load(time.time())


def reset() -> None:
    """Forget every vouch, the stored ones too: a suite's reset."""
    global _LOADED
    with _LOCK:
        _ROWS.clear()
        _keep(time.time())
        _LOADED = False


def _path() -> Path | None:
    try:
        return _cfg.state(FILE)
    except Exception:  # noqa: BLE001  — no config, or none that names a state dir: the vouches stay in memory
        return None


def _row(r: Any) -> dict[str, Any] | None:
    """One stored row, when it has the shape `put` writes."""
    if not isinstance(r, dict):
        return None
    words = {k: r.get(k) for k in ("id", "agent", "text")}
    clocks = {k: r.get(k) for k in ("ts", "at")}
    if not all(isinstance(v, str) and v for v in words.values()) or len(words["text"]) > TEXT_MAX:
        return None
    if not all(type(v) in (int, float) and math.isfinite(v) for v in clocks.values()):
        return None
    return {**words, **clocks}


def _load(now: float) -> None:
    """Once per process: the rows of the file that are still live (the caller holds _LOCK). The file is then written again without the others."""
    global _LOADED
    if _LOADED:
        return
    _LOADED = True
    path = _path()
    if path is None:
        return
    try:
        with open(path, "rb") as f:
            raw = f.read(FILE_MAX + 1)
        if len(raw) > FILE_MAX:
            raise ValueError
        rows = [row for row in map(_row, json.loads(raw)) if row and row["at"] <= now + 60]
        _ROWS[:0] = rows[-MAX:]
    except FileNotFoundError:
        pass
    except Exception as e:  # noqa: BLE001  — a damaged file costs the vouches in it, never the server
        print(f"said vouches: the stored file cannot be read, dropped: {type(e).__name__}", file=sys.stderr, flush=True)
    _prune(now)
    _keep(now)


def _keep(now: float) -> None:
    """Make the file hold the rows in memory, and set the timer for the next expiry (the caller holds _LOCK). A write that fails leaves the vouches in memory."""
    global _TIMER
    if _TIMER is not None:
        _TIMER.cancel()
        _TIMER = None
    path = _path()
    if path is None or _ro.is_read_only():
        return
    tmp = path.with_name(f".{path.name}.tmp")
    try:
        tmp.unlink(missing_ok=True)      # one a killed process left holds typed text too
        if not _ROWS:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="ascii") as f:
            json.dump(_ROWS, f)
        os.replace(tmp, path)
    except Exception as e:  # noqa: BLE001
        print(f"said vouches: not written: {type(e).__name__}", file=sys.stderr, flush=True)
    if _ROWS:
        _TIMER = threading.Timer(max(1.0, min(r["at"] for r in _ROWS) + LIFE - now + 1.0), _expire)
        _TIMER.daemon = True
        _TIMER.start()


def _expire() -> None:
    """The timer's call: a vouch past its life leaves the file though nobody asked for it."""
    with _LOCK:
        now = time.time()
        _prune(now)
        _keep(now)
