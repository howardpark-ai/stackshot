"""home_inputs.py: one value that changes when something the board home is drawn from changes, so a kept copy is current for as long as it stays the same, however old (routes/board_pages.py).

What it reads: the item files and the other files of the store (names, times, sizes); the server's state files a draw reads; the page registry as the draw lays it (the file, the project record, the
registry database); each session's name, link, machine and whether it runs (not when it was last heard from); each machine's facts; anchor-hub's status without its check times; the boxes behind
this checkout; the release units and logs; the config and the members; and the clock in quarter hours (which holds the date), for what a draw works out from the time alone.
Words, the board's name, translations and admin links are compared beside it (board_pages._home_sig)."""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from typing import Any, Callable

from stackshot.core import config as _cfg, members as _members, store as _store
from stackshot.fleet import clients as _clients, fleet as _fleet
from stackshot.projects import projects as _prj
from stackshot.web.ui import releasing as _releasing

QUARTER_S = 900      # a change the clock alone makes (an age turning stale, a date passing) is on the page within this
_STATE_FILES = (("roles.json",), ("projects.json",), ("roles-own.json",), ("roster.json",), ("ledger.json",), ("ui-prefs.json",), ("site", "versions.json"), ("puller-updates.json",))
_STATE_DIRS = (("releases",), ("releases", "running"))
_CHECK_TIMES = frozenset({"checked", "checked_at"})      # anchor-hub writes when it last looked, at every look; the page's script keeps those current


def _files(folder: Any) -> list[tuple[str, int, int]]:
    try:
        with os.scandir(folder) as found:
            return sorted((e.name, (s := e.stat()).st_mtime_ns, s.st_size) for e in found if e.is_file())
    except FileNotFoundError:
        return []


def _timeless(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: _timeless(x) for k, x in v.items() if k not in _CHECK_TIMES}
    return [_timeless(x) for x in v] if isinstance(v, list) else v


def _json(path: Any) -> Any:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _items() -> Any:
    root = _store.STORE
    letters = sorted(e.name for e in os.scandir(root) if e.is_dir() and len(e.name) == 1) if os.path.isdir(root) else []
    return [_files(root), [(x, _files(os.path.join(root, x))) for x in letters]]


def _state() -> Any:
    out = []
    for parts in _STATE_FILES:
        try:
            s = os.stat(_cfg.state(*parts))
            out.append((s.st_mtime_ns, s.st_size))
        except OSError:
            out.append(None)
    return [out, [_files(_cfg.state(*parts)) for parts in _STATE_DIRS]]


def _registry() -> Any:
    pages = (_json(os.path.join(_store.STORE, "projects.json")) or {}).get("pages", {})
    return _prj.with_pending(_prj.with_record(pages))


def _sessions() -> Any:
    out = []
    for letter in _fleet.letters():
        for key, v in sorted(_fleet.read(letter, "sessions").items()):
            out.append((letter, key, v.get("name"), v.get("url"), v.get("machine"), _fleet.running(v)) if isinstance(v, dict) else (letter, key, v))
    return out


def _machines() -> Any:
    status = _json(_cfg.state("anchor-hub", "status.json"))
    return [[(x, _fleet.read(x, "machine")) for x in _fleet.letters()], _timeless(status)]      # the machine views are rewritten only when a fact changes


def _behind() -> Any:
    state = _clients.load()
    now = time.time()
    online = {name: _clients.online(m, now) for name, m in _clients.reporting(state).items()}
    return [(h, online.get(h, False)) for h, _, _ in _clients.puller_lag(state)]


def _releases() -> Any:
    units, starts = _releasing._units_now()
    return [sorted(units), sorted(starts.items()), sorted(_releasing._told.running())]


def _config() -> Any:
    return [repr(_cfg.CFG), repr(_members.members())]


_PARTS: tuple[Callable[[], Any], ...] = (_items, _state, _registry, _sessions, _machines, _behind, _releases, _config)


def signature() -> str:
    """The value now. A part that cannot be read counts as changed each minute, so a copy is never taken for current on the strength of a part nobody looked at."""
    got: list[Any] = [int(time.time() // QUARTER_S)]
    for part in _PARTS:
        try:
            got.append(part())
        except Exception as e:  # noqa: BLE001
            print(f"home inputs: {part.__name__} not read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
            got.append((part.__name__, int(time.time() // 60)))
    return hashlib.sha256(repr(got).encode("utf-8", "replace")).hexdigest()
