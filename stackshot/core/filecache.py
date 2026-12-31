"""filecache.py: a file that is read often is read and parsed again only when it changed.

See docs/core-modules.md, "filecache.py": the stamp, the fresh window and each reader.

The object `read_json` returns is shared: copy it before changing it.
"""
from __future__ import annotations

import glob
import json
import marshal
import os
import threading
import time
from typing import Any, Callable, Hashable, Iterable

FRESH_NS = 200_000_000          # a file written less than this long ago is not kept (see the text above)
MAX_FILES = 2048                # the most files kept; past it the oldest keep goes
_LOCK = threading.Lock()
_KEPT: dict[str, tuple[tuple[int, int, int], Any]] = {}
_DERIVED: dict[Hashable, tuple[Hashable, tuple, Any]] = {}     # name -> (token, the files' stamps, the value built under them)
_DIRS: dict[str, dict[str, tuple[tuple[int, int, int, int], bytes, Any]]] = {}     # folder -> file -> (its stamp, its parse as marshal bytes, its top-level "status")
_GEN = [0]                                                     # counts the drops: a value built while one happened is not kept


_FAILED = threading.local()


def note_failure(e: BaseException) -> None:
    """A reader that answers without a file it could not read says so here, so that what was worked out from that answer is not kept. A file or folder that is not there is an answer, not a failure."""
    if isinstance(e, OSError) and not isinstance(e, (FileNotFoundError, NotADirectoryError)):
        _FAILED.n = failures() + 1


def failures() -> int:
    """How many reads `note_failure` was told of in this thread: read it before and after a piece of work."""
    return getattr(_FAILED, "n", 0)


def stamp(path: "str | os.PathLike[str]") -> "tuple[int, int, int] | None":
    """(mtime_ns, size, inode) of a file; None when it cannot be looked at (absent, no right to it)."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size, st.st_ino)


def read_json(path: "str | os.PathLike[str]") -> Any:
    """The parsed JSON of the file, as `json.load` gives it (its errors too). Shared and not to be changed by the caller (see the module text)."""
    key = os.fspath(path)
    now = stamp(key)
    if now is not None:
        with _LOCK:
            hit = _KEPT.get(key)
        if hit is not None and hit[0] == now:
            return hit[1]
    with open(key, encoding="utf-8") as f:
        val = json.load(f)
    if now is not None and stamp(key) == now and time.time_ns() - now[0] > FRESH_NS:        # not written while it was read, and old enough that a later write must move its time
        with _LOCK:
            if len(_KEPT) >= MAX_FILES and key not in _KEPT:
                _KEPT.pop(next(iter(_KEPT)), None)
            _KEPT[key] = (now, val)
    return val


def read_json_dir(folder: "str | os.PathLike[str]", skip_status: str = "", failed: "list[str] | None" = None, cached: bool = True) -> "list[tuple[str, Any]]":
    """(path, parsed JSON) of each `*.json` file of a folder, hidden files left out, in the order of the sorted paths; a file that cannot be read or parsed is left out. Each value is the caller's own (see the
    module text). A file written since the last call, by any process, is parsed again. `skip_status`: a file whose top-level "status" is this word is left out too, and a kept one is not even unpacked (it is
    still looked at, so a change of its status is seen). `failed`: a list the paths of the files that could not be read or parsed are appended to. `cached` False: every file is read and parsed, and nothing
    that is kept is used or changed."""
    key = os.fspath(folder)
    with _LOCK:
        kept = _DIRS.get(key, {}) if cached else {}
    keep: dict[str, tuple[tuple[int, int, int, int], bytes, Any]] = {}
    out: "list[tuple[str, Any]]" = []
    for p in sorted(glob.glob(os.path.join(glob.escape(key), "*.json"))):
        try:
            st = os.stat(p)
            now = (st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino)
            hit = kept.get(p)
            if hit is not None and hit[0] == now:
                keep[p] = hit
                if not (skip_status and hit[2] == skip_status):
                    out.append((p, marshal.loads(hit[1])))
                continue
            with open(p, encoding="utf-8") as f:
                val = json.load(f)
            status = val.get("status") if isinstance(val, dict) else None
            st = os.stat(p)
            if cached and (st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino) == now and time.time_ns() - max(now[0], now[1]) > FRESH_NS:      # the rule of `read_json`
                keep[p] = (now, marshal.dumps(val), status)
        except Exception:  # noqa: BLE001  — as a page always read the folder: a file that fails is not on it
            if failed is not None:
                failed.append(p)
            continue
        if not (skip_status and status == skip_status):
            out.append((p, val))
    if cached:
        with _LOCK:
            _DIRS[key] = keep
    return out


def read_json_copy(path: "str | os.PathLike[str]") -> Any:
    """The parsed JSON of one file, the caller's own to change. What is kept and when it is used are as in `read_json_dir` of the file's folder (the two share it). Raises as `open` and `json.load` do."""
    p = os.fspath(path)
    folder = os.path.dirname(p)
    st = os.stat(p)
    now = (st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino)
    with _LOCK:
        hit = _DIRS.get(folder, {}).get(p)
    if hit is not None and hit[0] == now:
        return marshal.loads(hit[1])
    with open(p, encoding="utf-8") as f:
        val = json.load(f)
    st = os.stat(p)
    if (st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino) == now and time.time_ns() - max(now[0], now[1]) > FRESH_NS:
        with _LOCK:
            _DIRS.setdefault(folder, {})[p] = (now, marshal.dumps(val), val.get("status") if isinstance(val, dict) else None)
    return val


def derived(name: Hashable, files: "Iterable[str | os.PathLike[str]]", token: Hashable, build: Callable[[], Any]) -> Any:
    """What `build()` gives, kept under `name` while `token` (what else it reads: a path, a setting) and the stamps of `files` (an absent file has the stamp None) are as they were when it was built. A
    stamp is taken before the build and again after it, and a value is kept only when the two agree, no file is younger than FRESH_NS (the rule of `read_json`: its one assumption about the clock) and no
    `drop` came in between. `build` that raises keeps nothing. The value is shared by every caller: a caller that changes it takes a copy first."""
    paths = [os.fspath(f) for f in files]
    before = tuple(stamp(p) for p in paths)
    with _LOCK:
        hit = _DERIVED.get(name)
        gen = _GEN[0]
    if hit is not None and hit[0] == token and hit[1] == before:
        return hit[2]
    val = build()
    now = time.time_ns()
    if tuple(stamp(p) for p in paths) == before and all(s is None or now - s[0] > FRESH_NS for s in before):
        with _LOCK:
            if _GEN[0] == gen:
                _DERIVED[name] = (token, before, val)
    return val


def drop(name: Hashable = None) -> None:
    """Forget what `derived` kept under `name` (all of it with no name): a writer of one of its files calls it at once, so this process never waits on a stamp to see its own write."""
    with _LOCK:
        _GEN[0] += 1
        if name is None:
            _DERIVED.clear()
        else:
            _DERIVED.pop(name, None)


def forget() -> None:
    """Drop everything kept (a test's reset)."""
    with _LOCK:
        _KEPT.clear()
        _DERIVED.clear()
        _DIRS.clear()
        _GEN[0] += 1
