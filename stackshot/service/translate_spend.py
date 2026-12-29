"""translate_spend.py: what the item translator has spent, and whether it may make one more call (docs/item-translation.md). The shape of core/brain_spend.py, kept apart from it.

One line a call in `<state>/translate-spend.log`:

    {"t": 1795000000.0, "kind": "daily", "usd": "0.0000612"}

`daily` is the server's translator: its cap is `[translate] daily_cap_usd`, summed over the calendar day in KST, and part of it is kept for the open decisions on the owner's move (translate.RESERVE). `batch` is `stackshot translate --backfill`: its cap is the run's `--cap-usd`, summed over every
batch line there is, so a second run does not start the money again. Calls of one kind are made one at a time (`turn`), so two runs cannot both spend the last of a cap. A cap that is no number above zero, or a log that cannot be read or written, means no call. A log that is not there yet is made, empty."""
from __future__ import annotations

import contextlib
import errno
import fcntl
import json
import math
import os
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Iterator

from stackshot.core import flock as _flock

KST = timezone(timedelta(hours=9), "KST")
DAILY, BATCH = "daily", "batch"
LOG_NAME = "translate-spend.log"
ROOM = 256                      # more bytes than any line of the log
# USD per 1M tokens (input, output), Anthropic's list price on the global endpoint. A model not listed here is charged at the dearest rate, so the cap errs on the side of stopping.
USD_PER_MTOK = {"claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50")), "claude-sonnet-5-5": (Decimal("2"), Decimal("10")), "claude-sonnet-5-6": (Decimal("2"), Decimal("10")), "claude-opus-5-5": (Decimal("4"), Decimal("20"))}
DEAREST = (Decimal("10"), Decimal("50"))
REGIONAL = Decimal("1.1")       # a regional endpoint costs a tenth more than the global one


def price(model: str, input_tokens: int, output_tokens: int) -> Decimal:
    """The dollars of one call."""
    per_in, per_out = next((v for name, v in USD_PER_MTOK.items() if name in model), DEAREST)
    usd = (input_tokens * per_in + output_tokens * per_out) / 1_000_000
    return usd if model.startswith("global.") else usd * REGIONAL


def cap_of(value: object) -> Decimal | None:
    """The cap in dollars, or None (off) for no value, a string, a boolean, zero, a negative, NaN or infinity."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    d = Decimal(str(value))
    return d if d > 0 else None


def _try_append(fd: int) -> None:
    """OSError unless the log can grow by a line now: a full disk lets it open and fails only the write. Writes empty lines, which count for nothing, and takes them off again."""
    room = b"\n" * ROOM
    fcntl.flock(fd, fcntl.LOCK_EX)           # `record` takes the same lock, so no line of its is cut off
    try:
        size = os.fstat(fd).st_size
        try:
            if os.write(fd, room) != len(room):
                raise OSError(errno.ENOSPC, "no room for another line")
        finally:
            os.ftruncate(fd, size)
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)


def spent(log: str | Path, kind: str, now: float | None = None) -> Decimal:
    """The dollars of `kind`: today's for `daily`, all of them for `batch`. OSError or ValueError when the log cannot be read, is not writable or holds a line this cannot parse."""
    day = datetime.fromtimestamp(time.time() if now is None else now, KST).date()
    total = Decimal(0)
    Path(log).parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a+", encoding="utf-8") as f:      # "a+": a log that could not take the next line is found before the call, not after it
        _try_append(f.fileno())
        f.seek(0)
        for n, raw in enumerate(f, 1):
            if not raw.strip():
                continue
            try:
                ev = json.loads(raw)
                k, usd, t = ev["kind"], Decimal(str(ev["usd"])), float(ev["t"])
                if k not in (DAILY, BATCH) or not usd.is_finite() or usd < 0:
                    raise ValueError
                on = datetime.fromtimestamp(t, KST).date()
            except (ValueError, KeyError, TypeError, InvalidOperation, OverflowError):
                raise ValueError(f"line {n} of the spend log cannot be read") from None
            if k == kind and (kind == BATCH or on == day):
                total += usd
    return total


def reason(log: str | Path, kind: str, cap: Decimal | None, keep: Decimal = Decimal(0)) -> str:
    """"" when one more call may be made, else the reason it may not. `keep` is the part of the cap this call may not spend: the daily translator leaves it for the open decisions on the owner's move."""
    if cap is None:
        return "no spend cap is set, and no cap means no call"
    try:
        total = spent(log, kind)
    except (OSError, ValueError) as e:
        return f"the spend log {log} cannot be read or written, so the spend is unknown ({e.__class__.__name__}: {e})"
    if total >= cap:
        return f"the {kind} cap of ${cap} is reached (${total:.4f} spent)"
    if total >= cap - keep:
        return f"the {kind} cap of ${cap} is reached but for the ${keep} kept for open decisions (${total:.4f} spent)"
    return ""


@contextlib.contextmanager
def turn(log: str | Path, kind: str) -> Iterator[None]:
    """One call of `kind` at a time, in every process: hold it from `reason` to `record`, or two runs both pass the check before either has recorded. OSError when the lock file cannot be opened."""
    with _flock.held(f"{log}.{kind}.lock", mode="a"):
        yield


def record(log: str | Path, kind: str, usd: Decimal, now: float | None = None) -> None:
    """Append one call's dollars."""
    line = json.dumps({"t": time.time() if now is None else now, "kind": kind, "usd": str(usd)}) + "\n"
    fd = os.open(log, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.write(fd, line.encode())
    finally:
        os.close(fd)
