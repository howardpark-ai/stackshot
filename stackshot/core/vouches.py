"""vouches.py: what sala vouched for, a front agent's relay of the owner's typed words, kept in memory for a short life.

sala reads the front agent's transcript, which the server cannot (or cannot trust a client's copy of). When a quote the agent relays is in a human-typed message of that agent's own transcript, sala
tells the server so over its own key's pass (service/said_vouch.py is the call and the check); the server keeps the vouch here: {id, agent, quote (the text of his message, whitespace squeezed), ts (the
message's clock), at (when sala vouched)}. A `said` sent as plain text by that agent whose quote lies in a live vouch's text is stored as checked (gates.gate_said).

A vouch lives `LIFE` seconds from the moment it was made and is kept only in memory: a restart drops them all and sala vouches again. At most `MAX` live vouches are held (the oldest goes first).
Standard library only: every layer may import it."""
from __future__ import annotations

import hashlib
import threading
import time
from typing import Any

LIFE = 900.0            # seconds a vouch stays live after sala made it
MAX = 200               # live vouches held at once
TEXT_MAX = 4000         # characters of one vouched message

_LOCK = threading.Lock()
_ROWS: list[dict[str, Any]] = []


MIN_QUOTE = 8           # non-space characters of a quote a vouch may cover (a shorter piece of a message proves nothing)


def squeeze(text: Any) -> str:
    """The text on one line, whitespace runs as one space (the way a quote is compared with a message)."""
    return " ".join(str(text or "").split())


def put(agent: str, text: str, ts: float | None, now: float | None = None) -> dict[str, Any]:
    """Keep a vouch of `agent` (the key the project page lists it under) for the message `text` of clock `ts` (None: the message has no clock of its own) → the row.
    Its `id` names the MESSAGE, not the vouch: a hash of the agent, the message's clock (when it has one) and the squeezed text, never the time of the vouch. So a second vouch of the same message is the same id: the row is
    kept once, its life renewed (`at` = now) and its first clock kept; what a stored entry names as its message (`vouch:<id>`) is then the same string every time, and the one-use check on the item sees a message it already holds."""
    now = time.time() if now is None else now
    t = squeeze(text)
    ident = f"{agent}\0{t}" if ts is None else f"{agent}\0{float(ts)!r}\0{t}"
    vid = hashlib.sha256(ident.encode()).hexdigest()[:12]
    with _LOCK:
        _prune(now)
        old = next((r for r in _ROWS if r["id"] == vid), None)
        row = {"id": vid, "agent": agent, "text": t, "ts": old["ts"] if old else float(now if ts is None else ts), "at": float(now)}
        if old:
            _ROWS.remove(old)
        _ROWS.append(row)
        del _ROWS[:-MAX]
    return dict(row)


def _prune(now: float) -> None:
    """Drop the vouches past their life (the caller holds _LOCK)."""
    _ROWS[:] = [r for r in _ROWS if now - r["at"] <= LIFE]


def covering(agent: str, quote: str, now: float | None = None) -> dict[str, Any] | None:
    """The newest live vouch of `agent` whose text holds `quote` (whitespace aside), else None."""
    now = time.time() if now is None else now
    q = squeeze(quote)
    if not q:
        return None
    with _LOCK:
        _prune(now)
        return next((dict(r) for r in reversed(_ROWS) if r["agent"] == agent and q in r["text"]), None)


def reset() -> None:
    """Forget every vouch: a suite's reset."""
    with _LOCK:
        _ROWS.clear()
