"""board_titles.py: the display name of each board, the words after `stackshot: ` in the board's header and in its browser tab, kept beside the members file.

The backend id and the address (`core/board_addresses.py`) are names in a path, so they are lower-case slugs. The display name is text a person reads (`Acme Team`), so it has its own file, the
small JSON file `board-titles.json` beside the members file, `{"<board id>": "<display name>"}`, written by `set_title` (the owner's `stackshot board-title`). A board shows, in this order: its display name
here, then the `title` of its `[[frontdoor.backends]]` table, then its address, then its id (`core/behind_door_members.py: site_title`).

    set_title(...)      set or clear the display name of one board, under a lock, as one rename of the file
    stored(file)        {board id: display name}, read again only when the file's stamp changed (one stat per call); {} when it cannot be read, never a guess
    problem(text)       why `text` cannot be a display name, or None

A display name is one line of at most MAX_TITLE characters with no control character. The file is read by a page at each draw, so a name set shows on the next draw with no restart. Nothing here runs at
start-up: the file is made by the first `set_title`.
"""
from __future__ import annotations

import contextlib
import json
import os
import tempfile
import time
from typing import Any, Iterator

from stackshot.core import readonly as _ro

FILE = "board-titles.json"
MAX_TITLE = 80                  # as `[[frontdoor.backends]] title` (core/frontdoor_config.py: TITLE_MAX)
MAX_BYTES = 256 * 1024
LOCK_SECONDS = 2.0


class TitleError(Exception):
    """The display name cannot be set or the file cannot be read: the message is what the person is told."""


def path_for(members_file: str) -> str:
    """The display names' file: beside the members file."""
    return os.path.join(os.path.dirname(os.path.realpath(os.path.expanduser(members_file))), FILE)


def problem(text: object) -> str | None:
    """The reason `text` cannot be a display name, or None."""
    if not isinstance(text, str) or not text.strip():
        return "a display name is some text, not empty"
    if len(text.strip()) > MAX_TITLE:
        return f"a display name is at most {MAX_TITLE} characters"
    if any(ord(c) < 32 or ord(c) == 127 for c in text):
        return "a display name is one line of text, with no control character"
    return None


def _parse(text: str, where: str) -> dict[str, str]:
    try:
        doc = json.loads(text)
    except ValueError:
        raise TitleError(f"{where} is not valid JSON: fix or remove it") from None
    if not isinstance(doc, dict):
        raise TitleError(f"{where} is not a JSON object of board -> display name: fix or remove it")
    out: dict[str, str] = {}
    for k, v in doc.items():
        if problem(v):
            raise TitleError(f"{where}: the display name of {str(k)[:40]!r} is not usable ({problem(v)}): fix or remove it")
        out[str(k)] = " ".join(v.split())
    return out


def read_strict(members_file: str) -> dict[str, str]:
    """`{board id: display name}` from the file; {} when there is none. TitleError when it is there and wrong (a write never goes over a file it cannot read)."""
    p = path_for(members_file)
    try:
        with open(p, "rb") as f:
            raw = f.read(MAX_BYTES + 1)
    except FileNotFoundError:
        return {}
    except OSError as e:
        raise TitleError(f"{p} cannot be read: {e.strerror or type(e).__name__}") from None
    if len(raw) > MAX_BYTES:
        raise TitleError(f"{p} is larger than {MAX_BYTES} bytes: fix or remove it")
    try:
        text = raw.decode("utf-8")
    except UnicodeError:
        raise TitleError(f"{p} is not UTF-8 text: fix or remove it") from None
    return _parse(text, p)


_cache: dict[str, tuple[tuple[int, ...], dict[str, str]]] = {}


def stored(members_file: str) -> dict[str, str]:
    """What `read_strict` gives, read again only when the file's stamp changed (one stat per call); a file that cannot be read gives {}, so the boards show their addresses, never a guess."""
    p = path_for(members_file)
    try:
        st = os.stat(p)
    except OSError:
        _cache.pop(p, None)
        return {}
    sig = (st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino)
    have = _cache.get(p)
    if have is not None and have[0] == sig:
        return have[1]
    try:
        data = read_strict(members_file)
    except TitleError:
        return {}
    _cache[p] = (sig, data)
    return data


@contextlib.contextmanager
def _locked(real: str) -> Iterator[None]:
    import fcntl      # at the call: a machine with no fcntl still loads the readers
    fd = os.open(real + ".lock", os.O_RDWR | os.O_CREAT | getattr(os, "O_CLOEXEC", 0), 0o600)
    try:
        until = time.monotonic() + LOCK_SECONDS
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= until:
                    raise TitleError("the display names file is being changed by someone else: try again in a moment") from None
                time.sleep(0.02)
        yield
    finally:
        os.close(fd)


def _write(real: str, data: dict[str, str]) -> None:
    """`data` in the place of the file, as one rename; the old file stays whole when anything fails before it."""
    text = (json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    if len(text) > MAX_BYTES:
        raise TitleError(f"the display names file would grow past {MAX_BYTES} bytes, so it is not changed")
    fd, part = tempfile.mkstemp(dir=os.path.dirname(real), prefix=".board-titles-", suffix=".part")
    try:
        with os.fdopen(fd, "wb") as f:
            os.fchmod(f.fileno(), 0o644)
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(part, real)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(part)


def set_title(members_file: str, board: str, title: str, *, boards: tuple[str, ...]) -> str:
    """Make `title` (white space collapsed) the display name of `board`, one of `boards`; an empty `title` clears it. Returns the name now kept ("" when cleared). TitleError with the reason otherwise."""
    if _ro.is_read_only():
        raise TitleError(_ro.REFUSAL)
    if board not in boards:
        raise TitleError(f"no board {board!r}")
    new = " ".join((title or "").split())
    if new and (why := problem(new)):
        raise TitleError(why)
    real = path_for(members_file)
    try:
        with _locked(real):
            cur: dict[str, Any] = dict(read_strict(members_file))
            if new:
                cur[board] = new
            else:
                cur.pop(board, None)
            if cur != read_strict(members_file):
                _write(real, cur)
    except OSError as e:
        raise TitleError(f"{real} cannot be changed: {e.strerror or type(e).__name__}") from None
    return new
