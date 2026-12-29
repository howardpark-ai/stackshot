"""last_counts.py (web): the last known counts of each board for each member, kept across a restart for the all-boards view (web/all_boards.py).

One JSON file in the state folder (<state>/all-boards-counts.json), owner-only (0600), written whole (a temporary file, then os.replace):

  {"members": {"<member key>": {"<board id>": {"at": <epoch seconds>, "new": n, "counts": {"your-move": n, ...}}}}}

It holds counts and a time, never a row's text, an address or a token (the rows are kept apart, web/kept_rows.py). An entry older than MAX_AGE_SECONDS is not served. A file that cannot be read or does not parse holds nothing, and the next good read writes it again;
a write that fails (a read-only standby, a full disk) is logged and the page is served all the same."""
from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from stackshot.core import config as _cfg
from stackshot.web import home_rows as _rows

log = logging.getLogger("stackshot.last_counts")
MAX_AGE_SECONDS = 24 * 3600
REWRITE_SECONDS = 60.0      # unchanged counts are not written again sooner than this
_KEYS = _rows.LISTS + (_rows.CLOSED,)
_lock = threading.Lock()


def path() -> Path:
    return _cfg.state("all-boards-counts.json")


def _whole(n: Any) -> bool:
    return type(n) is int and n >= 0


def _load() -> dict[str, dict[str, dict[str, Any]]]:
    """The file's entries that are well formed and no older than MAX_AGE_SECONDS."""
    try:
        members = json.loads(path().read_text(encoding="utf-8"))["members"]
        oldest = time.time() - MAX_AGE_SECONDS
        return {m: {b: e for b, e in boards.items()
                    if isinstance(e["at"], float) and e["at"] >= oldest and _whole(e["new"]) and all(_whole(e["counts"][k]) for k in _KEYS) and _whole(e["counts"].get(_rows.IDLE, 0))}
                for m, boards in members.items()}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        log.warning("kept counts not read: %s", type(e).__name__)
        return {}


def _save(members: dict[str, dict[str, dict[str, Any]]]) -> None:
    p, tmp = path(), ""
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=f".{p.name}.", suffix=".tmp")      # mkstemp makes it 0600
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"members": {m: b for m, b in members.items() if b}}, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    except OSError as e:
        log.warning("kept counts not written: %s", type(e).__name__)
    finally:
        if tmp and os.path.exists(tmp):
            os.unlink(tmp)


def _picked(counts: dict[str, int]) -> dict[str, int]:
    """The counts that are kept: _KEYS, and Nobody on it where the board sent it."""
    return {k: counts[k] for k in _KEYS + ((_rows.IDLE,) if _rows.IDLE in counts else ())}


def get(member: str, board: str) -> tuple[float, dict[str, Any]] | None:
    """(when the board sent them, {"counts", "new"}) for `member` and `board`, or None."""
    with _lock:
        e = _load().get(member, {}).get(board)
    return None if e is None else (e["at"], {"counts": _picked(e["counts"]), "new": e["new"]})


def put(member: str, board: str, counts: dict[str, int], new: int) -> None:
    """Keep the counts `board` has just sent for `member`."""
    if not member:
        return
    entry = {"at": time.time(), "new": new, "counts": _picked(counts)}
    with _lock:
        members = _load()
        had = members.get(member, {}).get(board)
        if had and had["counts"] == entry["counts"] and had["new"] == new and entry["at"] - had["at"] < REWRITE_SECONDS:
            return
        members.setdefault(member, {})[board] = entry
        _save(members)


def keep_only(member: str, boards: set[str]) -> None:
    """Drop what is kept for `member` of any board not in `boards`."""
    with _lock:
        members = _load()
        gone = set(members.get(member, {})) - boards
        if gone:
            for board in gone:
                del members[member][board]
            _save(members)


def clear() -> None:
    with _lock:
        path().unlink(missing_ok=True)
