"""registry_snapshot.py: the last good copy of the board registry, kept so a registry that goes missing or unreadable does not take sign-in down, and what the log says when it is not the source.

    serving()                this process serves: only such a process writes snapshots (a tool that only reads the registry never writes into the state directory); is_serving() asks
    keep(kind, path, text)   remember `text` as the last good content of the registry at `path`; never raises
    last_good(kind, path)    (text, age in seconds) of the snapshot, or None when there is none, it is unreadable or it is older than the maximum age
    max_age()                the maximum age in seconds (`[registry_snapshot] max_age_seconds`, default three days; 0 turns the snapshots off)
    database_answered(kind, path, text)       the registry database answered: keep its content as the copy
    stand_in(kind, path, state, parse, quiet) the database did not: its copy, or None when the read is refused; either is logged when it starts
    say_once(level, message) log `message` the first time only

There are two sources of a copy, never mixed: with a `[registry_database]` table the copy of the database (kinds "members-db", "addresses-db"), without one the copy of the files
(kinds "members", "addresses").
A snapshot is one JSON file `{"saved_at": <epoch seconds>, "text": <the content>}` under `<paths.state>/registry-last-good/`, named by the kind and a hash of the registry file's real path (two
registries on one machine never share one), written mode 0600 as one atomic rename. It holds the same addresses the registry holds, so it is as private as the registry files are, or more.
`saved_at` is the time of the last good read, so the age says how long the source has been unusable. In a process that serves (`serving()`), a good read rewrites the snapshot when the content changed and re-stamps it at most
once a minute otherwise. The tolerant readers (`frontdoor_files.read_member_records` and `read_members`, `board_addresses.stored`) fall back to `last_good`; the writers' reader
(`board_addresses.read_strict`) never does. No snapshot is ever written or read when the state directory is not configured or `max_age_seconds` is 0.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import time
from typing import Any, Callable

from stackshot.core import config as _cfg

log = logging.getLogger("stackshot.registry")

DIR = "registry-last-good"
DEFAULT_MAX_AGE = 3 * 86400.0    # three days
RESTAMP_SECONDS = 60.0           # an unchanged good read re-stamps the snapshot at most this often
_LABEL = {"members": "members", "addresses": "board addresses"}
_now = time.time
_SERVING = False      # set by serving(): only a process that serves writes snapshots; a tool that reads the registry (doctor, a dry run) never writes into the state directory
_last: dict[str, tuple[str, float]] = {}      # snapshot path -> (digest of the text last written, the time it was stamped)
_standing: dict[tuple[str, str], str] = {}    # (kind, path) -> "copy" or "refused" while the database is not the source of that read, so each is logged when it starts and not at every read
_once: set[str] = set()


def serving() -> None:
    """This process serves (the sign-in service, the front door, the board server): from now on its good reads are kept."""
    global _SERVING
    _SERVING = True


def is_serving() -> bool:
    return _SERVING


def say_once(level: int, message: str) -> None:
    if message not in _once:
        _once.add(message)
        log.log(level, message)


def database_answered(kind: str, path: str, text: str | None) -> None:
    """The registry database answered the read of `kind` ("members" or "addresses"): `text`, its content, is kept as the database's copy (None: this read is not one to keep)."""
    if _standing.pop((kind, path), None) is not None:
        log.warning("registry: the %s are read from the database again", _LABEL[kind])
    if text is not None:
        keep(f"{kind}-db", path, text)


def stand_in(kind: str, path: str, state: str, parse: Callable[[str], Any], quiet: bool = False) -> tuple[Any, float] | None:
    """The registry database cannot be the source of the read of `kind` (`state`: "down" or "not-loaded"): (what `parse` makes of the database's last good copy, the copy's age in seconds),
    or None when there is no usable copy, so the read is refused. Either is logged when it starts: below the warning level when `quiet` and this process does not serve."""
    got = last_good(f"{kind}-db", path)
    out = None
    if got is not None:
        try:
            out = (parse(got[0]), got[1])
        except Exception:      # noqa: BLE001  (a copy that cannot be parsed is no copy)
            out = None
    now = "refused" if out is None else "copy"
    if _standing.get((kind, path)) != now:
        _standing[(kind, path)] = now
        why = "is not loaded" if state == "not-loaded" else "cannot be read"
        hushed = quiet and not _SERVING
        if out is None:
            log.log(logging.INFO if hushed else logging.ERROR, "registry: the database %s and there is no usable last-good copy of the %s: refused", why, _LABEL[kind])
        else:
            log.log(logging.INFO if hushed else logging.WARNING, "registry: the database %s, so the %s come from its last-good copy (%d s old, used up to %d s)", why, _LABEL[kind], int(out[1]), int(max_age()))
    return out


def max_age() -> float:
    v = _cfg.get("registry_snapshot", "max_age_seconds", default=DEFAULT_MAX_AGE)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v < 0:
        return DEFAULT_MAX_AGE
    return float(v)


def _file(kind: str, path: str) -> str | None:
    try:
        d = _cfg.state(DIR)
    except Exception:      # noqa: BLE001  (no state directory configured: no snapshot)
        return None
    real = os.path.realpath(os.path.expanduser(path))
    return os.path.join(str(d), f"{kind}-{hashlib.sha256(real.encode('utf-8', 'surrogateescape')).hexdigest()[:20]}.json")


def keep(kind: str, path: str, text: str) -> None:
    """Remember `text` as the last good content of `path`. Never raises: a snapshot that cannot be written is no worse than none."""
    try:
        if not _SERVING or max_age() <= 0:
            return
        snap = _file(kind, path)
        if snap is None:
            return
        digest = hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest()
        now = _now()
        seen = _last.get(snap)
        if seen is not None and seen[0] == digest and 0 <= now - seen[1] < RESTAMP_SECONDS and os.path.exists(snap):
            return
        os.makedirs(os.path.dirname(snap), mode=0o700, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=os.path.dirname(snap))
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"saved_at": now, "text": text}, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, snap)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        _last[snap] = (digest, now)
    except Exception:      # noqa: BLE001
        return


def last_good(kind: str, path: str) -> tuple[str, float] | None:
    """(the last good content of `path`, its age in seconds), or None: no snapshot, one that cannot be read, or one older than `max_age()`."""
    try:
        limit = max_age()
        snap = _file(kind, path)
        if limit <= 0 or snap is None:
            return None
        with open(snap, "rb") as f:
            doc: Any = json.loads(f.read(4 * 1024 * 1024))
        saved, text = doc["saved_at"], doc["text"]
        if isinstance(saved, bool) or not isinstance(saved, (int, float)) or not isinstance(text, str):
            return None
        age = max(0.0, _now() - float(saved))
        return (text, age) if age <= limit else None
    except Exception:      # noqa: BLE001
        return None
