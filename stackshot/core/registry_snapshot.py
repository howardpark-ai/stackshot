"""registry_snapshot.py: the last good copy of the board registry files (the members file and the board-addresses file), kept so a registry file that goes missing or unreadable does not take sign-in down.

    serving()                this process serves: only such a process writes snapshots (a tool that only reads the registry never writes into the state directory)
    keep(kind, path, text)   remember `text` as the last good content of the registry file `path` (kind: "members" or "addresses"); never raises
    last_good(kind, path)    (text, age in seconds) of the snapshot, or None when there is none, it is unreadable or it is older than the maximum age
    max_age()                the maximum age in seconds (`[registry_snapshot] max_age_seconds`, default one day; 0 turns the snapshots off)

A snapshot is one JSON file `{"saved_at": <epoch seconds>, "text": <the file's content>}` under `<paths.state>/registry-last-good/`, named by the kind and a hash of the file's real path (two
registries on one machine never share one), written mode 0600 as one atomic rename. It holds the same addresses the registry file holds, so it is as private as that file is, or more.
`saved_at` is the time of the last good read, so the age says how long the files have been unusable. In a process that serves (`serving()`), a good read rewrites the snapshot when the content changed and re-stamps it at most
once a minute otherwise. The tolerant readers (`frontdoor_files.read_member_records` and `read_members`, `board_addresses.stored`) fall back to `last_good`; the writers' reader
(`board_addresses.read_strict`) never does. No snapshot is ever written or read when the state directory is not configured or `max_age_seconds` is 0.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from typing import Any

from stackshot.core import config as _cfg

DIR = "registry-last-good"
DEFAULT_MAX_AGE = 86400.0        # one day
RESTAMP_SECONDS = 60.0           # an unchanged good read re-stamps the snapshot at most this often
_now = time.time
_SERVING = False      # set by serving(): only a process that serves writes snapshots; a tool that reads the registry (doctor, a dry run) never writes into the state directory
_last: dict[str, tuple[str, float]] = {}      # snapshot path -> (digest of the text last written, the time it was stamped)


def serving() -> None:
    """This process serves (the sign-in service, the front door, the board server): from now on its good reads are kept."""
    global _SERVING
    _SERVING = True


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
