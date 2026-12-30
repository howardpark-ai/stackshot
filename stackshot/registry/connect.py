"""connect.py: how a process connects to the registry database, the one way.

    read_password(path)   the password of a private regular file; PasswordError (naming the path and the reason, never the content)
    configured()          the config has a `[registry_database]` table, so the database is the registry (without one, members.json and board-addresses.json are the registry)
    switched_off_note()   what to tell of a table that still has an old switch line set false ("" when it has none)
    settings()            the `[registry_database]` table as `Settings`, or None when the table is not set up (the password is read by `connect`, not here)
    connect(s, statement_timeout=None)
                          an open psycopg 3 connection (autocommit) as the role `registry`, with a server-side statement_timeout and lock_timeout (default: the connect timeout, in ms); the driver is imported here, so the base install needs none
    connect_seconds(s)    the whole seconds the driver is given to connect: max(1, ceil(timeout))
    connect_peer(socket_dir, dbname, ...)
                          an open psycopg 3 connection (autocommit) over a local socket, signed in by system user (`peer`): no password file. A board's database
                          (docs/design/010-board-database.md); no `[registry_database]` setting leads here yet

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


def configured(cfg: dict[str, Any] | None = None) -> bool:
    """Whether the config has a `[registry_database]` table, a half-set or empty one included. With one the database is the registry: the readers read it and its last-good copy, never a registry
    file, and the writers write it first and rewrite both files from it. Without one the files are the registry. The table's old `read_from_database` and `write_to_database` keys decide nothing."""
    return isinstance(_cfg.get(TABLE, cfg=cfg), dict)


def switched_off_note(cfg: dict[str, Any] | None = None) -> str:
    """"" unless the table holds one of the old switch lines and it is not true. Such a config asked for the files and is on the database all the same, so the log and `doctor` say it."""
    t = _cfg.get(TABLE, cfg=cfg)
    off = [k for k in ("read_from_database", "write_to_database") if isinstance(t, dict) and k in t and t[k] is not True]
    if not off:
        return ""
    return (f"[{TABLE}] {' and '.join(off)} {'are' if len(off) > 1 else 'is'} not true, and ignored: the table is there, so the database is the registry and the registry files are not "
            "read (a database that is not loaded refuses everyone, an old one still knows removed members). Run `stackshot registry import` (a dry run): when every entry is `same`, set both switch "
            "lines to true. To stay on the files, remove the table; if other configs use the database, its next write overwrites what this one writes to the files")


def settings(cfg: dict[str, Any] | None = None) -> Settings | None:
    """The table's settings, or None when `host` or `password_file` is missing or no text (a half-set table is no database). Never raises. `cfg`: a parsed config (the running one when None)."""
    host, pwf = _cfg.REGISTRY_DB_HOST.raw(cfg), _cfg.REGISTRY_DB_PASSWORD_FILE.raw(cfg)
    if not isinstance(host, str) or not host.strip() or not isinstance(pwf, str) or not pwf.strip():
        return None
    def set_or_default(s: Any) -> Any:
        return _cfg.get(TABLE, s.key, default=s.default, cfg=cfg)

    port = set_or_default(_cfg.REGISTRY_DB_PORT)
    if isinstance(port, bool) or not isinstance(port, int) or not 0 < port < 65536:
        return None
    dbname, user = set_or_default(_cfg.REGISTRY_DB_NAME), set_or_default(_cfg.REGISTRY_DB_USER)
    if not isinstance(dbname, str) or not dbname.strip() or not isinstance(user, str) or not user.strip():
        return None
    return Settings(os.path.expanduser(host.strip()), port, dbname.strip(), user.strip(), os.path.expanduser(pwf.strip()),
                    _number(_cfg.REGISTRY_DB_CONNECT_TIMEOUT.raw(cfg), DEFAULT_TIMEOUT, 0.1),
                    _number(_cfg.REGISTRY_DB_CACHE.raw(cfg), DEFAULT_CACHE, 0.0))


def connect_seconds(s: Settings) -> int:
    return max(1, math.ceil(s.timeout))


def connect(s: Settings, statement_timeout: float | None = None):
    """An open autocommit psycopg connection as the registry role. Raises PasswordError, or the driver's error (ImportError when the `server` extra is not installed).
    The server ends a statement or a wait for a lock after `statement_timeout` seconds (default: the settings' timeout), so a session that holds a lock or a server that stalls cannot hold a reader."""
    password = read_password(s.password_file)      # before the driver: a box that only asks the server has neither, and the reader is quiet about the missing file
    import psycopg
    ms = max(1, int((s.timeout if statement_timeout is None else statement_timeout) * 1000))
    return psycopg.connect(host=s.host, port=s.port, dbname=s.dbname, user=s.user, password=password, options=f"-c statement_timeout={ms} -c lock_timeout={ms}",
                           connect_timeout=connect_seconds(s), autocommit=True)


def connect_peer(socket_dir: str, dbname: str, port: int = 5432, user: str | None = None, statement_timeout: float | None = None):
    """An open autocommit psycopg connection over the local socket in `socket_dir`, signed in by system user (`peer`): no password is read or sent. `user` None: the system user's own name.
    `statement_timeout` (seconds) ends a statement or a wait for a lock. ValueError for a `socket_dir` that is not an absolute path: peer sign-in exists on a local socket only."""
    if not socket_dir.startswith("/"):
        raise ValueError("peer sign-in needs the folder of a local socket")
    import psycopg
    extra: dict[str, Any] = {"user": user} if user else {}
    if statement_timeout is not None:
        ms = max(1, int(statement_timeout * 1000))
        extra["options"] = f"-c statement_timeout={ms} -c lock_timeout={ms}"
    return psycopg.connect(host=socket_dir, port=port, dbname=dbname, connect_timeout=5, autocommit=True, **extra)
