"""kept_rows.py (web): the rows of each board's last good answer for each sign-in address, kept across a restart for the all-boards view (web/all_boards.py), so that a late board still shows its rows.

One file per copy under <state>/all-boards-rows/<address>/<board>.<language and kind of rows>.json (the names are digests), folders 0700, files 0600, written whole (a temporary file, then os.replace).
A file's time is when the board sent what it holds: an unchanged answer only moves the time.

A copy is served only to the address it was made for, and only while `rights(address)` still says what it said when the copy was made: the member key, the boards, the sign-in addresses and the admin marks. Any change drops the copy.
The caller asks only for boards the members file lists for the person now. A copy older than last_counts.MAX_AGE_SECONDS is not served. A file that cannot be read or does not parse holds nothing; a write that fails is logged
and the page is served all the same."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

from stackshot.core import behind_door_members as _members
from stackshot.core import config as _cfg
from stackshot.core import members as _core_members
from stackshot.web import home_rows as _rows
from stackshot.web import last_counts as _counts

log = logging.getLogger("stackshot.kept_rows")


def folder() -> Path:
    return _cfg.state("all-boards-rows")


def rights(address: str) -> str:
    """What decides which rows `address` may be shown, as the members say now ("" for an address that is no member's: nothing is kept or served for it)."""
    record = _members.rights_of(address)
    return json.dumps([record, _core_members.is_instance_admin_email(address)]) if record else ""


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def _path(address: str, board: str, kind: str) -> Path:
    return folder() / _digest(address.strip().lower()) / f"{_digest(board)}.{_digest(kind)}.json"


def put(address: str, board: str, kind: str, may: str, data: dict[str, Any]) -> None:
    """Keep `data`, what `board` has just sent for `address` (`kind`: the language and which rows it holds; `may`: rights(address) at this read)."""
    if not may:
        return
    p, tmp = _path(address, board, kind), ""
    try:
        text = json.dumps({"rights": may, "data": data})
        if p.is_file() and p.read_text(encoding="utf-8") == text:
            os.utime(p)
            return
        for d in (folder(), p.parent):
            d.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".", suffix=".tmp")      # mkstemp makes it 0600
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, p)
        _sweep()
    except OSError as e:
        log.warning("kept rows not written: %s", type(e).__name__)
    finally:
        if tmp and os.path.exists(tmp):
            os.unlink(tmp)


def get(address: str, board: str, kind: str, may: str) -> tuple[float, dict[str, Any]] | None:
    """(when the board sent it, the answer) kept for `address`, `board` and `kind`, or None. A copy made under other rights than `may`, or too old, is removed."""
    p = _path(address, board, kind)
    try:
        at = p.stat().st_mtime
        kept = json.loads(p.read_text(encoding="utf-8"))
        if may and kept["rights"] == may and time.time() - at <= _counts.MAX_AGE_SECONDS and kept["data"]["v"] == _rows.VERSION:
            return at, kept["data"]
        p.unlink(missing_ok=True)
    except FileNotFoundError:
        pass
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.warning("kept rows not read: %s", type(e).__name__)
    return None


def drop_board(address: str, board: str) -> None:
    for p in _path(address, board, "").parent.glob(f"{_digest(board)}.*.json"):
        _remove(p)


def keep_only(address: str, boards: set[str]) -> None:
    """Drop what is kept for `address` of any board not in `boards`."""
    keep = {_digest(b) for b in boards}
    for p in _path(address, "", "").parent.glob("*.json"):
        if p.name.split(".", 1)[0] not in keep:
            _remove(p)


def clear() -> None:
    shutil.rmtree(folder(), ignore_errors=True)


def _sweep() -> None:
    """Remove every copy too old to be served: a person taken off every board never asks again."""
    oldest = time.time() - _counts.MAX_AGE_SECONDS
    for p in folder().glob("*/*"):
        try:
            if p.stat().st_mtime < oldest:
                p.unlink()
        except OSError:
            pass


def _remove(p: Path) -> None:
    try:
        p.unlink(missing_ok=True)
    except OSError as e:
        log.warning("kept rows not removed: %s", type(e).__name__)
