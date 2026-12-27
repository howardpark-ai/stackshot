"""kept_rows.py (web): the rows of each board's last good answer for each sign-in address, kept across a restart for the all-boards view (web/all_boards.py), so that a late board still shows its rows.

One file per copy under <state>/tmp/all-boards-rows/<address>/<board>.<language and kind of rows>.json (the names are digests), folders 0700, files 0600, written whole (a temporary file, then os.replace).
Under tmp/ on purpose: the rows are item text, and tmp/ is left out of the standby copy (tools/standby_copy.py, STATE_DIRS_LEFT_OUT) and of a backup of the state folder. A hosted board (its folder holds `board.id`, core/board_create.py)
keeps none: its whole folder lies in the server's settings folder, which a backup takes.
A file's time is when the board sent what it holds: an unchanged answer only moves the time.

A copy is served only to the address it was made for, and only while `rights(address)` still says what it said before the read that made it: the member key, the boards, the sign-in addresses and the admin marks.
It is deleted at sign-out (`forget`), and by `purge` when the rights changed (a removal from a board or from every board included) or when it is older than last_counts.MAX_AGE_SECONDS. `purge` runs on its own thread
every PURGE_SECONDS (`start`), whether or not anyone reads. A file that cannot be read or does not parse holds nothing; a write that fails is logged and the page is served all the same."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from stackshot.core import behind_door_members as _members
from stackshot.core import config as _cfg
from stackshot.core import members as _core_members
from stackshot.web import home_rows as _rows
from stackshot.web import last_counts as _counts

log = logging.getLogger("stackshot.kept_rows")


PURGE_SECONDS = 60.0      # a removal made by editing the members file is acted on within this
_started = threading.Event()


def folder() -> Path:
    return _cfg.state("tmp", "all-boards-rows")


def hosted() -> bool:
    return _cfg.state().parent.joinpath("board.id").is_file()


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
    if not may or hosted():
        return
    p, tmp = _path(address, board, kind), ""
    try:
        text = json.dumps({"address": address, "rights": may, "data": data})
        if p.is_file() and p.read_bytes() == text.encode("utf-8"):      # bytes: a damaged file is no match and is written over
            os.utime(p)
            return
        for d in (folder(), p.parent):
            d.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".", suffix=".tmp")      # mkstemp makes it 0600
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, p)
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
            if data := _rows.checked(kept["data"], board):      # a row from disk is checked like a row from a board
                return at, data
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


def forget(address: str) -> None:
    """Delete every copy made for `address`."""
    shutil.rmtree(_path(address, "", "").parent, ignore_errors=True)


def purge() -> None:
    """Delete every copy that may no longer be served: too old, made under rights the person no longer has, or unreadable. A temporary file a killed write left goes too."""
    oldest = time.time() - _counts.MAX_AGE_SECONDS
    for p in folder().glob("*/*"):
        try:
            at = p.stat().st_mtime
            if p.name.startswith("."):
                if at < time.time() - PURGE_SECONDS:
                    p.unlink()
                continue
            if at >= oldest:
                kept = json.loads(p.read_text(encoding="utf-8"))
                if kept["rights"] and kept["rights"] == rights(kept["address"]):
                    continue
            p.unlink()
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            _remove(p)


def start() -> None:
    """Run `purge` now and every PURGE_SECONDS, on a thread of its own; a second call does nothing."""
    if _started.is_set():
        return
    _started.set()

    def run() -> None:
        while True:
            try:
                purge()
            except Exception as e:      # the thread must outlive one bad pass; no path or content is logged
                log.warning("kept rows not purged: %s", type(e).__name__)
            time.sleep(PURGE_SECONDS)

    threading.Thread(target=run, name="kept-rows-purge", daemon=True).start()


def _remove(p: Path) -> None:
    try:
        p.unlink(missing_ok=True)
    except OSError as e:
        log.warning("kept rows not removed: %s", type(e).__name__)
