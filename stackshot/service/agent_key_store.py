"""agent_key_store.py: the per-agent key store of a board. One key per agent name, kept only as a hash, issued and revoked by the launcher through `stackshot/tools/agent_keys.py`.

Nothing on a request path reads this module yet: the shadow check (service/agent_keys.py) judges the sender a call claims, and a later stage will call `agent_for_key` to learn the sender a key proves.

File `<paths.state>/agent-keys.json`, mode 0600, written whole to a temporary file beside it and renamed over it (never half of one). One entry per agent, keyed by the case-folded name:

    {"schema": 1, "keys": {"<name>": {"agent": "<name>", "board": "<board>", "created": <epoch seconds>, "machine": "<host>", "sha256": "<hex of sha256(key)>"}}}

A key is `PREFIX` plus `secrets.token_urlsafe(32)` (256 random bits), so a plain sha256 is enough and the prefix lets a scan find a leaked key. The key text exists in the caller of `issue` and nowhere else: not in this
file, not in a log, not in an error text. A second `issue` for the same agent replaces the first (the old key stops working at once); `revoke` removes the entry. Keys never expire by time.

A file that cannot be read or parsed is never overwritten: `issue` and `revoke` raise `StoreError` (its text holds no key) and `agent_for_key` answers None, so a damaged store refuses and never loses the other agents' keys.
Stdlib plus the config."""
from __future__ import annotations

import fcntl
import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import threading
import time
from pathlib import Path
from typing import Any

from stackshot.core import config as _cfg

FILE = "agent-keys.json"      # in <paths.state>
SCHEMA = 1
PREFIX = "ssk_"               # a key starts with this: a leaked one is found by a scan for it
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,60}")     # the shape of a session name (an agent's written name)
_LOCK = threading.Lock()


class StoreError(Exception):
    """The store cannot be read, parsed or written, or a name is not an agent name. The text never holds a key."""


def path() -> Path:
    return _cfg.state(FILE)


def board_name() -> str:
    """The name of the board this config serves: `[behind_frontdoor] board_name`, else the name of the folder that holds the state folder."""
    v = _cfg.get("behind_frontdoor", "board_name", default="")
    if isinstance(v, str) and v.strip():
        return v.strip()
    return path().parent.name


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _load() -> dict[str, dict[str, Any]]:
    """The entries by case-folded name; {} when no file exists. Raises StoreError for a file that cannot be read or is not the store's shape."""
    p = path()
    try:
        raw = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError as e:
        raise StoreError(f"the key store cannot be read ({e.__class__.__name__})") from None
    try:
        doc = json.loads(raw)
        keys = doc["keys"]
        if doc.get("schema") != SCHEMA or not isinstance(keys, dict):
            raise ValueError
        for k, e in keys.items():
            if not (isinstance(e, dict) and isinstance(e.get("sha256"), str) and isinstance(e.get("agent"), str) and isinstance(k, str)):
                raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError):
        raise StoreError("the key store is not in the expected form; it is left as it is") from None
    return keys


def _write(keys: dict[str, dict[str, Any]]) -> None:
    """The store whole to a temporary file beside it (mode 0600, created new, never through a link), then renamed over it; the temporary file is removed on a failure."""
    p = path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f".{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.unlink(missing_ok=True)
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                os.fchmod(f.fileno(), 0o600)      # whatever the umask says
                f.write(json.dumps({"schema": SCHEMA, "keys": keys}, ensure_ascii=False, indent=1, sort_keys=True))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, p)
        finally:
            tmp.unlink(missing_ok=True)
    except OSError as e:
        raise StoreError(f"the key store cannot be written ({e.__class__.__name__})") from None


class _Locked:
    """One writer at a time across threads and processes (the launcher's tool and the server): a lock file beside the store."""
    def __enter__(self) -> None:
        _LOCK.acquire()
        try:
            p = path()
            p.parent.mkdir(parents=True, exist_ok=True)
            self.fd = os.open(p.with_name(p.name + ".lock"), os.O_RDWR | os.O_CREAT | getattr(os, "O_CLOEXEC", 0), 0o600)
            fcntl.flock(self.fd, fcntl.LOCK_EX)
        except OSError as e:
            _LOCK.release()
            raise StoreError(f"the key store cannot be locked ({e.__class__.__name__})") from None

    def __exit__(self, *_: object) -> None:
        try:
            os.close(self.fd)      # closing drops the flock
        finally:
            _LOCK.release()


def _check_name(agent: Any) -> str:
    if not isinstance(agent, str) or not NAME.fullmatch(agent.strip()):
        raise StoreError("the agent name must be letters, digits and hyphens, starting with a letter or digit")
    return agent.strip()


def issue(agent: str, *, board: str | None = None, machine: str | None = None) -> str:
    """A new key for `agent`, returned once; only its hash is stored. Any earlier key of the agent stops working. Raises StoreError."""
    name = _check_name(agent)
    key = PREFIX + secrets.token_urlsafe(32)
    entry = {"agent": name, "board": board or board_name(), "created": round(time.time(), 3), "machine": machine or socket.gethostname(), "sha256": hash_key(key)}
    with _Locked():
        keys = _load()
        keys[name.casefold()] = entry
        _write(keys)
    return key


def revoke(agent: str) -> bool:
    """Remove the agent's key. True when there was one, False when not (revoking twice is fine). Raises StoreError."""
    name = _check_name(agent)
    with _Locked():
        keys = _load()
        if keys.pop(name.casefold(), None) is None:
            return False
        _write(keys)
    return True


def agent_for_key(key: Any) -> str | None:
    """The agent a key belongs to, or None (no such key, a text that is no key, a store that cannot be read). Compares against every stored hash in constant time, with no early exit."""
    if not isinstance(key, str) or not key:
        return None
    try:
        keys = _load()
    except StoreError:
        return None
    probe = hash_key(key)
    found: str | None = None
    for e in keys.values():
        if hmac.compare_digest(probe, e["sha256"]):
            found = e["agent"]
    return found


def listing() -> list[dict[str, Any]]:
    """The agents that hold a key (name, board, created, machine), by name. Never a hash or a key. Raises StoreError."""
    return [{k: e.get(k) for k in ("agent", "board", "created", "machine")} for _, e in sorted(_load().items())]
