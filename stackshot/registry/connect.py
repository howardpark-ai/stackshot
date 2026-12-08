"""connect.py: how a process connects to the registry database, the one way.

    read_password(path)   the password of a private regular file; PasswordError (naming the path and the reason, never the content)
    enabled()             `read_from_database` is true;  write_enabled()  `write_to_database` is true (stage 4: the writers write the database first, `store.py`, `exchange.py`)
    settings()            the `[registry_database]` table as `Settings`, or None when the table is not set up (the password is read by `connect`, not here)
    connect(s, statement_timeout=None)
                          an open psycopg 3 connection (autocommit) as the role `registry`, with a server-side statement_timeout and lock_timeout (default: the connect timeout, in ms); the driver is imported here, so the base install needs none
    connect_seconds(s)    the whole seconds the driver is given to connect: max(1, ceil(timeout))

The password is read from its file at each connection and is handed to the driver as a keyword, never put in a connection string, a message or a log line. A connection that cannot be made
raises what the driver or `read_password` raises: a caller that logs it logs the class and `PasswordError`'s text only.
"""
from __future__ import annotations

import errno
import math
import os
import stat
from dataclasses import dataclass
from typing import Any

from stackshot.core import config as _cfg

TABLE = "registry_database"
MIN_PASSWORD = 16
DEFAULT_TIMEOUT = 2.0        # seconds: a dead database never holds a sign-in longer than this
DEFAULT_CACHE = 5.0          # seconds: the last read of the database stands for this long
FAILURE_WINDOW = 30.0        # seconds: a failed read stands at least this long, so an outage costs a reader one bounded wait per window


class PasswordError(Exception):
    pass


class PasswordFileMissing(PasswordError):
    """The password file does not exist (a box of a shared config that has no copy of it)."""


def read_password(path: str) -> str:
    """The password of a private regular file (one opened descriptor, so what is checked is what is read). PasswordError, naming the path and the reason, never the content."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as e:
        raise (PasswordFileMissing if e.errno == errno.ENOENT else PasswordError)(f"password file {path}: cannot be opened ({e.strerror})") from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise PasswordError(f"password file {path}: not a regular file")
        if st.st_mode & 0o077:
            raise PasswordError(f"password file {path}: mode {st.st_mode & 0o777:04o} lets a group or others read it; chmod 600 it")
        if st.st_uid != os.geteuid():
            raise PasswordError(f"password file {path}: not owned by the user running this")
        raw = os.read(fd, 4097)
    finally:
        os.close(fd)
    if len(raw) > 4096:
        raise PasswordError(f"password file {path}: larger than 4096 bytes")
    try:
        first = raw.decode("utf-8").split("\n", 1)[0].strip()
    except UnicodeError:
        raise PasswordError(f"password file {path}: not UTF-8 text") from None
    if len(first) < MIN_PASSWORD:
        raise PasswordError(f"password file {path}: the first line is shorter than {MIN_PASSWORD} characters")
    if any(ord(c) < 32 or ord(c) == 127 for c in first):
        raise PasswordError(f"password file {path}: the password has a control character")
    return first


@dataclass(frozen=True)
class Settings:
    host: str                 # a socket folder or a host name
    port: int
    dbname: str
    user: str
    password_file: str
    timeout: float
    cache: float


def _number(v: Any, default: float, low: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v < low:
        return default
    return float(v)


def enabled(cfg: dict[str, Any] | None = None) -> bool:
    """`[registry_database] read_from_database`: true only when set to the boolean true. Default off: the registry files are read as before."""
    return _cfg.get(TABLE, "read_from_database", default=False, cfg=cfg) is True


def write_enabled(cfg: dict[str, Any] | None = None) -> bool:
    """`[registry_database] write_to_database`: true only when set to the boolean true. Default off: the registry files are the only thing a write changes. On: the database is written first and
    both files are rewritten from it. The two switches go on and off together (`config_notes` says so when exactly one is on)."""
    return _cfg.get(TABLE, "write_to_database", default=False, cfg=cfg) is True


def settings(cfg: dict[str, Any] | None = None) -> Settings | None:
    """The table's settings, or None when `host` or `password_file` is missing or no text (a half-set table is no database). Never raises. `cfg`: a parsed config (the running one when None)."""
    host, pwf = _cfg.get(TABLE, "host", cfg=cfg), _cfg.get(TABLE, "password_file", cfg=cfg)
    if not isinstance(host, str) or not host.strip() or not isinstance(pwf, str) or not pwf.strip():
        return None
    port = _cfg.get(TABLE, "port", default=5432, cfg=cfg)
    if isinstance(port, bool) or not isinstance(port, int) or not 0 < port < 65536:
        return None
    dbname, user = _cfg.get(TABLE, "dbname", default="registry", cfg=cfg), _cfg.get(TABLE, "user", default="registry", cfg=cfg)
    if not isinstance(dbname, str) or not dbname.strip() or not isinstance(user, str) or not user.strip():
        return None
    return Settings(os.path.expanduser(host.strip()), port, dbname.strip(), user.strip(), os.path.expanduser(pwf.strip()),
                    _number(_cfg.get(TABLE, "connect_timeout_seconds", cfg=cfg), DEFAULT_TIMEOUT, 0.1),
                    _number(_cfg.get(TABLE, "cache_seconds", cfg=cfg), DEFAULT_CACHE, 0.0))


def connect_seconds(s: Settings) -> int:
    return max(1, math.ceil(s.timeout))


def connect(s: Settings, statement_timeout: float | None = None):
    """An open autocommit psycopg connection as the registry role. Raises PasswordError, or the driver's error (ImportError when the `server` extra is not installed).
    The server ends a statement or a wait for a lock after `statement_timeout` seconds (default: the settings' timeout), so a session that holds a lock or a server that stalls cannot hold a reader."""
    import psycopg
    password = read_password(s.password_file)
    ms = max(1, int((s.timeout if statement_timeout is None else statement_timeout) * 1000))
    return psycopg.connect(host=s.host, port=s.port, dbname=s.dbname, user=s.user, password=password, options=f"-c statement_timeout={ms} -c lock_timeout={ms}",
                           connect_timeout=connect_seconds(s), autocommit=True)
