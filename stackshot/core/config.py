"""config.py — the instance config of this stackshot: every path, identity, rule and label that belongs to the setup rather
than to the code). The instance's file lives outside the code: it is found, in
order, at $STACKSHOT_CONFIG, ~/.config/stackshot/stackshot.toml, a stackshot.toml next to this file, and last the shipped
stackshot.example.toml next to this file — the defaults, enough for a client box that only needs [client] and the secrets
dir, and for the tests, which patch what they need. Stdlib only (tomllib), so the pane gate on every box reads it.

A file may start with `include = "<path>"` (before any table): the base, a file of the settings that must be the same on every board. The base is read first and the file's
own tables are laid over it key by key (the file wins; a list or an array of tables is replaced whole, never joined). One level only: a base with an include line of its own is
refused, and so is a base that is missing or not TOML (IncludeError, never a silent skip). A relative path is taken from the folder of the including file. signature() and the
reload unit cover the base too, so an edit of the base alone reloads. Secrets stay in the file's own tables.

The tables of INSTANCE_TABLES and the single keys of INSTANCE_KEYS are settings of the server, not of one board: they are written once, in the instance config
(INSTANCE_CONFIG, the main board's file), and every other board of the instance reads them from there; a copy in its own file is not read, and board-create writes none.
The tables of BOARD_FILE_ONLY hand out access, so they count in the board's own file alone: one in an included base is dropped, and notes() says so.
The keys of INSTANCE_DEFAULTS are different: a board may set one for itself and keeps what it wrote (an empty value included); a board that does not set one takes the instance config's.
One exception: the instance config may give a board a machine of its own, `[agents_box.boards.<board_name>]`; on that board the entry is the whole [agents_box] (nothing of the
instance's table is inherited) and `own_box` names the board (core/agentbox.py).
A board is one of the instance's when it reads its members from the same front door members file as the instance config. signature() covers the instance config for a
board behind a front door.

    from stackshot.core.config import CFG, get, path, state, secrets
    get("instance", "title")            → "stackshot"
    path("paths", "store")              → Path, ~ expanded
    state("site", "robots.txt")         → <paths.state>/site/robots.txt
    secrets("oauth.env")                → <paths.secrets>/oauth.env

CLI (for shell scripts; `bin/stackshot config ...`, or `python3 <checkout>/stackshot/core/config.py ...` where there is no uv):
                          stackshot config get instance.owner | path paths.store | state anchor-hub | secrets oauth.env
                          stackshot config file   → the config file in use (one line, a path)
                          stackshot config files  → the config file in use, then the base it includes (a second line) when it has one
                          stackshot config check  → exit 0 when the file names no removed mode; otherwise the refusal line(s), exit 1
                                                     (importing this module does the same: see REMOVED)

Live reload: a long-running process calls reload(). The server does on SIGHUP, which systemd sends on
`systemctl --user reload` when stackshot-reload.path sees the file change; the client box's puller (fleet/puller.py) has no signal
and no unit: once per poll cycle it stats the file (a link followed, so a stackshot.toml that links into another repository counts)
and calls reload() when signature() differs from SIG, the file's signature as of the last read of it (set here, at import and in reload(), so a puller re-run in the same process, which keeps this module, still sees a change made since the config was loaded). A valid file replaces CFG at once and every reader
sees it at its next get(); a broken one is logged and the running config kept. The keys of RESTART_ONLY keep their running
value until the next restart. So a reader must never copy a setting into a module constant: read it where it is used.
"""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import contextlib
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import threading
import time
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Generic, TypeVar
from stackshot import paths as _paths

HERE = _paths.ROOT      # the checkout: stackshot.example.toml and a stackshot.toml sit at its root
EXAMPLE = HERE / "stackshot.example.toml"


def _find() -> Path:
    env = os.environ.get("STACKSHOT_CONFIG") or os.environ.get("BOARD_MCP_CONFIG")
    if env:
        return Path(os.path.expanduser(env))
    for p in (Path(os.path.expanduser("~/.config/stackshot/stackshot.toml")), HERE / "stackshot.toml", EXAMPLE):
        if p.is_file():
            return p
    return EXAMPLE


PATH = _find()


class IncludeError(ValueError):
    """The `include` line of a config file cannot be followed: a missing or unreadable base, a value that is no path, or an include inside the base."""


_BASES: dict[tuple, Path | None] = {}      # (the file's signature, as _stat() gives it) -> the base it includes: a poll looks at the file's stat only and parses it when it changed


def _stat(p: Path) -> tuple | None:
    try:
        st = os.stat(p)
        return (os.path.realpath(p), st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
    except OSError:
        return None


INSTANCE_CONFIG = "~/.config/stackshot/stackshot.toml"      # the instance config: the main board's own file
INSTANCE_TABLES = (                                        # read from the instance config on every board of the instance, never from another board's file
    "sessions_proxy", "sala_app", "user_vms",
    "agents_box",            # the box this server's agents run on
    "hosts",                 # how a `host:<role>` word is looked up, which the values here may be written as
    "registry_database",     # the one database that holds the members and the board addresses
    "said",                  # where transcripts are, and how the fleet tool marks the text it types
    "consent",               # the days from which the consent rules apply
    "session_state",         # the boards whose agents VM may report its sessions' state (service/session_state.py)
)
BOARD_FILE_ONLY = ("vm_github", "slack_post", "review_verdicts", "release_state", "vm_jobs")   # read from the board's own file alone, never from an included base (service/vm_github.py, service/slack_post.py, core/review_verdicts.py)
INSTANCE_KEYS = (("ui", "locale_dir"), ("router", "command"))      # the same rule for one key of a table whose other keys are the board's own: the language files, the signed-in model call
INSTANCE_DEFAULTS = (                                      # (table, ..., key): a key a board may set for itself; unset in its file, the instance config's holds
    ("released", "repos"),
    ("keywords", "dates", "hour_suffix"), ("keywords", "dates", "weekday_suffix"),
    ("client", "mockup_hosts"),
    ("ui", "drive_scheme"),
    ("front", "turn_senders"), ("front", "request_item_senders"), ("front", "to_background_senders"),
)      # [fleet] retired_letters is not one: each board has its own names table and assigns its own letters

class Loaded(dict):
    """A parsed config. On a board of the instance that is not the main one, `instance` is the instance config as read with it (None on the main board and on a board of
    its own) and `ignored` names what the board's own file held of INSTANCE_TABLES (`table`) and INSTANCE_KEYS (`table.key`), which was not read.
    `base_ignored` names the BOARD_FILE_ONLY tables that the included base held and that were not read.
    `own_box` is the board's name when the instance config has an [agents_box.boards.<name>] entry for it, else ""."""
    own_box: str = ""
    instance: dict | None = None
    ignored: tuple[str, ...] = ()
    base_ignored: tuple[str, ...] = ()


def _members_file(cfg: dict[str, Any]) -> str | None:
    """The real path of the front door members file `cfg` reads its members from, else None."""
    t = cfg.get("behind_frontdoor")
    v = t.get("members_file") if isinstance(t, dict) else None
    return os.path.realpath(os.path.expanduser(v.strip())) if isinstance(v, str) and v.strip() else None


def _other_instance_file(p: Path) -> Path | None:
    """The instance config's path when something is there and `p` leads to another file, else None. A link whose target is missing counts as there, so that reading it
    fails (the running config is kept) instead of the board falling back to its own tables while a save replaces the target."""
    ip = Path(os.path.expanduser(INSTANCE_CONFIG))
    return ip if os.path.lexists(ip) and os.path.realpath(ip) != os.path.realpath(p) else None


_PARSED_FRESH_NS = 200_000_000      # a file written less than this long ago is not kept: a second write inside one tick of the file system's clock could leave every stat field as it was
_PARSED: dict[str, tuple[tuple[int, ...], dict[str, Any]]] = {}      # path -> (the stat it was parsed under, the parse); never handed out, see _parse
_PARSED_LOCK = threading.Lock()


def _parse_key(p: Path) -> tuple[int, ...] | None:
    """What must be unchanged for a kept parse of `p` to stand; None when `p` cannot be stat'ed. The ctime is there for a replacement that carries the old mtime over."""
    try:
        st = os.stat(p)
    except OSError:
        return None
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def _copy_toml(v: Any) -> Any:
    """A copy of a parsed TOML value: its tables and arrays are new, every other value cannot be changed."""
    if isinstance(v, dict):
        return {k: _copy_toml(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_copy_toml(x) for x in v]
    return v


def _parse(p: Path) -> dict[str, Any]:
    """tomllib.load of the file `p`, parsed again only when its stat changed; the result is the caller's own. A file that cannot be read or parsed raises as tomllib.load(open(p)) does and is not kept."""
    name, key = os.fspath(p), _parse_key(p)
    if key is not None:
        with _PARSED_LOCK:
            hit = _PARSED.get(name)
        if hit is not None and hit[0] == key:
            return _copy_toml(hit[1])
    with open(p, "rb") as f:
        doc = tomllib.load(f)
    if key is None or _parse_key(p) != key or time.time_ns() - max(key[3], key[4]) <= _PARSED_FRESH_NS:      # written while it was read, or just now
        return doc
    with _PARSED_LOCK:
        _PARSED[name] = (key, doc)
        while len(_PARSED) > 64:
            _PARSED.pop(next(iter(_PARSED)))
    return _copy_toml(doc)


def base_of(p: Path | None = None) -> Path | None:
    """The base file `p` includes (its top-level `include = "<path>"`; a relative path is taken from the folder of `p`, ~ is expanded), else None. Never raises: a file
    that cannot be read or parsed has no base here (load() says why). The answer is kept per signature of `p`, so asking at every poll costs one stat."""
    p = PATH if p is None else p
    sig = _stat(p)
    if sig is None:
        return None
    if sig not in _BASES:
        try:
            inc = _parse(p).get("include")
            _BASES[sig] = _include_path(p, inc) if isinstance(inc, str) and inc.strip() else None
        except (OSError, ValueError):
            _BASES[sig] = None
        while len(_BASES) > 64:
            _BASES.pop(next(iter(_BASES)))
    return _BASES[sig]


def _include_path(p: Path, inc: str) -> Path:
    q = Path(os.path.expanduser(inc.strip()))
    return q if q.is_absolute() else Path(os.path.dirname(os.path.abspath(p))) / q


def _read_file(p: Path) -> dict[str, Any]:
    """The file `p` with its include: its own tables laid over the base (see read)."""
    own = _parse(p)
    if "include" not in own:
        return own
    inc = own.pop("include")
    if not isinstance(inc, str) or not inc.strip():
        raise IncludeError(f'{p}: include must be a path, e.g. include = "/path/to/base.toml" (got {inc!r})')
    bp = _include_path(p, inc)
    try:
        base = _parse(bp)
    except OSError as e:
        raise IncludeError(f"{p}: include {bp} cannot be read ({e.strerror or e})") from None
    except tomllib.TOMLDecodeError as e:
        raise IncludeError(f"{p}: include {bp} is not valid TOML ({e})") from None
    if "include" in base:
        raise IncludeError(f"{p}: include {bp} itself has an include line; only one level is read, so move its keys into the base or the board file")
    dropped = [t for t in BOARD_FILE_ONLY if base.pop(t, None)]
    out = Loaded(_merge(base, own))
    out.base_ignored = tuple(dropped)
    return out


def read(p: Path = PATH) -> Loaded:
    """The file `p` as the instance reads it before the defaults of board_defaults: its own tables laid over the base named by its top-level `include = "<path>"`
    (the board file wins key by key; a list or an array of tables is replaced whole; a relative path is taken from the folder of `p`). One level only. Raises IncludeError
    (a ValueError) for a base that is missing, unreadable or no TOML, a value that is no non-empty string, or an `include` inside the base; the key itself is not in the result.
    When `p` is a board of the instance other than the main one, the INSTANCE_TABLES and INSTANCE_KEYS of the result are the instance config's (see Loaded); a board behind a front door
    whose instance config cannot be read raises IncludeError."""
    raw = _read_file(p)
    out = Loaded(raw)
    out.base_ignored = getattr(raw, "base_ignored", ())
    door, ip = _members_file(out), _other_instance_file(p)
    if door is None or ip is None:
        return out
    try:
        main = _read_file(ip)
    except (OSError, ValueError) as e:
        raise IncludeError(f"{p}: the instance config {ip} cannot be read ({e})") from None
    if _members_file(main) != door:
        return out
    out.instance = main
    own = [t for t in INSTANCE_TABLES if out.get(t) not in (None, {})]
    own += [f"{t}.{k}" for t, k in INSTANCE_KEYS if isinstance(out.get(t), dict) and k in out[t]]
    out.ignored = tuple(own)
    for t in INSTANCE_TABLES:
        out.pop(t, None)
        if t in main:
            out[t] = main[t]
    box = main.get("agents_box")
    if isinstance(box, dict) and "boards" in box:      # a board's own machine stands for the whole table; no other board's entry is kept in this board's config
        entries, name = box["boards"], str((out.get("behind_frontdoor") or {}).get("board_name") or "").strip()
        if not isinstance(entries, dict) or name in entries:      # `boards` written as something else: who has a machine cannot be told, so this board is closed
            entry = entries.get(name) if isinstance(entries, dict) else None
            out["agents_box"] = dict(entry) if isinstance(entry, dict) else {}
            out.own_box = name or "?"
        else:
            out["agents_box"] = {k: v for k, v in box.items() if k != "boards"}
    for t, k in INSTANCE_KEYS:
        mine, theirs = out.get(t, {}), main.get(t, {})
        if not isinstance(mine, dict) or not isinstance(theirs, dict):
            continue
        mine.pop(k, None)
        if k in theirs:
            out.setdefault(t, {})[k] = theirs[k]
    for *tables, k in INSTANCE_DEFAULTS:
        theirs = main
        for t in tables:
            theirs = theirs.get(t) if isinstance(theirs, dict) else None
        if not isinstance(theirs, dict) or k not in theirs:
            continue
        mine = out
        for t in tables:
            mine = mine.setdefault(t, {}) if isinstance(mine, dict) else None
        if isinstance(mine, dict):      # a board's table written as something else stays as written
            mine.setdefault(k, theirs[k])
    return out

def signature(p: Path | None = None) -> tuple | None:
    """What identifies the config's content on disk: the resolved path and the device, inode, size and mtime of the file the path leads to (os.stat follows a link,
    so a stackshot.toml that links into another repository is watched at its target; a link pointed at another file changes the resolved path). A file that includes a
    base (see load) carries the base's own such tuple as a sixth item (None while the base is missing), so an edit of the base alone changes the signature; a board behind
    a front door that is not the instance config carries the instance config's tuple as the last item, for the same reason. None when
    the file itself cannot be stat'ed (it vanished for a moment)."""
    p = PATH if p is None else p
    sig = _stat(p)
    if sig is None:
        return None
    base = base_of(p)
    if base is not None:
        sig += (_stat(base),)
    ip = _other_instance_file(p)
    if ip is not None and _behind_front_door(p, sig):
        sig += (_stat(ip),)
    return sig


_BEHIND: dict[tuple, bool] = {}      # (the signature of a file and its base) -> whether it reads its members from a front door, so a poll costs stats only


def _behind_front_door(p: Path, sig: tuple) -> bool:
    if sig not in _BEHIND:
        try:
            _BEHIND[sig] = _members_file(_read_file(p)) is not None
        except (OSError, ValueError):
            _BEHIND[sig] = False
        while len(_BEHIND) > 64:
            _BEHIND.pop(next(iter(_BEHIND)))
    return _BEHIND[sig]


def _loopback(url: str) -> bool:
    """True for an address that only this machine reaches (127.0.0.0/8, localhost, ::1, 0.0.0.0)."""
    from urllib.parse import urlsplit
    try:
        host = (urlsplit(str(url or "").strip()).hostname or "").lower()
    except ValueError:
        return False
    if host in ("localhost", "::1", "0.0.0.0"):
        return True
    import socket
    try:
        return socket.inet_aton(host)[0] == 127      # 127.0.0.0/8 only when the host is an address (127.1 too), never a name that starts with 127.
    except (OSError, ValueError):
        return False


def _host(url: str) -> str:
    from urllib.parse import urlsplit
    try:
        return urlsplit(str(url or "").strip()).hostname or ""
    except ValueError:
        return ""


def board_defaults(cfg: dict[str, Any]) -> dict[str, Any]:
    """What a board made by `stackshot board-create` leaves unsaid, filled in as the file is read (the file itself is never rewritten):
    * [instance] board_url that is a local address (the one board-create writes when it was given no --base-url) reads as the [auth] base_url when that one is public, so a link a tool reply writes
      opens for the person it is sent to;
    * [github] issues_letter, unset or the example's g, on a board behind the front door with no GitHub mirror and no store dir of the letter g, reads as the [ids] letter, so the board writes its items
      <board name>#N (the stored ids stay s<n>; s<n>, #N, N and <board name>#N all read the one item). A board that sets issues_letter, mirrors to GitHub or holds g items is as it was."""
    inst, auth, gh = cfg.get("instance"), cfg.get("auth"), cfg.get("github")
    if isinstance(inst, dict) and isinstance(auth, dict):
        bu, base = str(inst.get("board_url") or ""), str(auth.get("base_url") or "").strip()
        if bu and _loopback(bu) and base.startswith(("http://", "https://")) and _host(base) and not _loopback(base):
            inst["board_url"] = base.rstrip("/")
    behind = cfg.get("behind_frontdoor")
    if isinstance(behind, dict) and str(behind.get("board_name") or "").strip() and not (isinstance(gh, dict) and (str(gh.get("issues_letter") or "g").strip().lower() != "g" or any(str(gh.get(k)).strip().lower() in ("true", "1", "yes") for k in ("sync", "issue_ids")))):
        ids = cfg.get("ids")
        letter = str((ids.get("letter") if isinstance(ids, dict) else "") or "s").strip().lower()
        paths = cfg.get("paths")
        store = str((paths.get("store") if isinstance(paths, dict) else "") or "").strip()
        if len(letter) == 1 and letter.isalpha() and letter != "g" and store:
            g = Path(store).expanduser() / "g"
            try:
                held = g.is_dir() and any(not f.name.startswith(".") for f in g.glob("*.json"))
            except OSError:
                held = True
            if not held:
                cfg["github"] = {**(gh if isinstance(gh, dict) else {}), "issues_letter": letter}
    return cfg


def _merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    """`over` laid on `base`, key by key: a table in both merges (at every depth), anything else (a scalar, a list, an array of tables) is `over`'s value whole."""
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load(p: Path = PATH) -> dict[str, Any]:
    return board_defaults(read(p))


# The file is read at import from here on, after every function the read reaches (tests/board_start_scenario.py): a call above this line could meet a name not yet defined.
SIG: tuple | None = signature()      # the file's signature as of the last read of it (taken just BEFORE the read, so a change during it is seen at the next look); load() below at import, reload() after
CFG: dict[str, Any] = load()


def iso_day(value: Any):
    """The date a config value names, as the string "YYYY-MM-DD" or an unquoted TOML date; None for any other value (a date with a time included)."""
    import datetime
    if type(value) is datetime.date:
        return value
    if not isinstance(value, str) or len(value.strip()) != 10:
        return None
    try:
        return datetime.date.fromisoformat(value.strip())
    except ValueError:
        return None


def tz():
    """The instance's timezone (instance.timezone, default UTC as in the example): every time the board, the hub or a notice prints."""
    import zoneinfo
    return zoneinfo.ZoneInfo(str(get("instance", "timezone") or "UTC"))


def tz_abbr(when: Any = None) -> str:
    """The instance timezone's abbreviation (strftime %Z) at `when` (a datetime; a naive one is read in the instance zone), or
    now: the zone's abbreviation ("UTC" for UTC, "CET" for a zone that has one), the zone's own offset label where it has no abbreviation."""
    import datetime
    z = tz()
    when = datetime.datetime.now(z) if when is None else when.replace(tzinfo=z) if when.tzinfo is None else when.astimezone(z)
    return when.strftime("%Z") or str(z)


def tz_labels() -> list[str]:
    """Every abbreviation (strftime %Z) the instance timezone shows over a year (["CET", "CEST"]; ["UTC"]; ["+04"] for a zone with no abbreviation), for a text
    that may name the zone after a clock time ("at 03:00 CET")."""
    import datetime
    z = tz()
    out: list[str] = []
    for month in (1, 7):
        lab = datetime.datetime(2026, month, 1, 12, tzinfo=z).strftime("%Z") or str(z)
        if lab not in out:
            out.append(lab)
    return out


def get(*keys: str, default: Any = None, cfg: dict[str, Any] | None = None) -> Any:
    d: Any = CFG if cfg is None else cfg     # CFG read once: a reload in between never mixes two files in one answer
    for k in keys:
        if not isinstance(d, dict) or k not in d:
            return default
        d = d[k]
    return _hosts_leaf(d)      # a `host:<role>` word at the leaf (a string, or an item of a list) is the host it names now; see "host words" below


# ---------------------------------------------------------------- host words
# A setting that names a machine can name a ROLE instead: the string `host:<role>` (the role: letters, digits, `-`, `_`, `.`; a real host name never holds a colon, so
# nothing written before collides). The instance says how a role is looked up, so a machine that moves between boxes changes one record, not the config:
#     [hosts]
#     lookup = "/usr/local/bin/where-is {role}"   # a command, run WITHOUT a shell (shlex words, each `~`-expanded, {role} replaced inside the word); it prints the host on its first line
#     timeout = 5                                  # seconds one lookup may take
#     cache_seconds = 30                           # an answer is trusted this long
#     cache_inputs = ["/etc/where.toml"]           # optional: every file the lookup reads, so an answer is also kept on disk for the next process (_host_disk)
#     cache_skip_env = ["WHERE_*"]                 # optional: with such a variable set, nothing is read from or kept on disk
# `get()` resolves a word at the leaf it returns (a string, or each string of a list); `host(value)` resolves one value for a reader that took a whole section first.
# The lookup settings are read from the raw CFG, never through get(): resolving them cannot recurse. Nothing here raises. A role with no good answer (no lookup set, or the
# first lookup failed) leaves the word itself in place, never "" and never a guess: an unresolved word must fail where it is used (ssh to it fails, a machine list never
# matches it) rather than read as "this box" or "no host". After a good answer a later failed lookup keeps the last good value standing, and is tried again after 5 seconds.
HOST_RETRY_SECONDS = 5.0          # a failed lookup of a role is not tried again for this long (the last good value, if any, answers meanwhile)
_HOST_WORD = re.compile(r"host:([A-Za-z0-9_.][A-Za-z0-9._-]*)")       # the whole value; the role does not start with "-" (it becomes a word of the lookup's argv)
_HOST_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._@-]*")      # what a lookup may print: one word of letters, digits and . _ @ - (a name, an alias, user@host), never starting with "-" (an ssh option); it reaches ssh and tool text
_HOST_MAX_OUT = 4096              # the most of a lookup's output that is read; more is a failure
_host_clock = time.monotonic      # tests patch this
_HOST_LOCK = threading.Lock()     # guards the three tables below, never held across a lookup
_HOST_GOOD: dict[tuple[str, str], tuple[str, float]] = {}      # (lookup, role) -> (host, when it was got)
_HOST_FAILED: dict[tuple[str, str], float] = {}                # (lookup, role) -> when its last lookup failed (a failure streak, until one succeeds)
_HOST_ROLE_LOCKS: dict[str, threading.Lock] = {}               # role -> the lock one lookup of that role runs under


def _host_role(value: Any) -> str | None:
    """The role of a host word (`host:<role>`, surrounding whitespace ignored), or None for any other value."""
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s.startswith("host:"):
        return None
    m = _HOST_WORD.fullmatch(s)
    return m.group(1) if m else None


def _hosts_leaf(d: Any) -> Any:
    """`d` with its host words resolved: a string, or the strings of a list; any other value (a table too) as it is."""
    if isinstance(d, str):
        return host(d)
    if isinstance(d, list) and any(_host_role(x) is not None for x in d):
        return [host(x) for x in d]
    return d


def _hosts_number(sec: dict[str, Any], key: str, default: float, zero: bool) -> float:
    v = sec.get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf")) or v < 0 or (v == 0 and not zero):
        return default
    return float(v)


def _host_lookup(tpl: str, role: str, timeout: float) -> tuple[str | None, str]:
    """Run the lookup once: (the host, "") or (None, why it failed). No shell: the command's words are split here, `~` expanded, and `{role}` is replaced inside the
    word, so the role (made of safe characters only) never reaches a shell. Bounded in time and in size: a lookup that outlasts `timeout` is killed with its process group,
    and at most _HOST_MAX_OUT bytes of its output are read (more is a failure)."""
    p = None
    reader = None
    try:
        words = shlex.split(tpl)
        if not any("{role}" in w for w in words):
            return None, "the lookup has no {role} in it"
        argv = [os.path.expanduser(w).replace("{role}", role) for w in words]
        p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
        got: list[bytes] = []
        stdout = p.stdout
        assert stdout is not None
        reader = threading.Thread(target=lambda: got.append(stdout.read(_HOST_MAX_OUT + 1)), daemon=True)
        t0 = time.monotonic()
        reader.start()
        reader.join(timeout)
        if reader.is_alive():                   # no end of output in time (a child may hold the pipe open too)
            return None, f"no answer in {timeout:g} s"
        out = got[0] if got else b""
        if len(out) > _HOST_MAX_OUT:
            return None, f"more than {_HOST_MAX_OUT} bytes of output"
        try:
            p.wait(timeout=max(0.05, timeout - (time.monotonic() - t0)))
        except subprocess.TimeoutExpired:
            return None, f"no answer in {timeout:g} s"
        if p.returncode != 0:
            return None, f"exit {p.returncode}"
        lines = out.decode("utf-8", "replace").splitlines()
        name = lines[0].strip() if lines else ""
        if not name or _HOST_NAME.fullmatch(name) is None:
            return None, "the first line is not one host name"
        return name, ""
    except Exception as e:                  # a command not found, an unreadable template, anything else: a failure, never an exception
        return None, type(e).__name__
    finally:
        if p is not None:
            _host_end(p, reader)


def _host_end(p: "subprocess.Popen[bytes]", reader: "threading.Thread | None") -> None:
    """End the lookup we started, whatever came of it: its own process group (it was made with start_new_session), so a child it left behind goes too; never a process found by name.
    Only a lookup still running, or one whose output a child still holds open, is ended: a finished and reaped one has no group to signal (its pid may be another process's by now).
    Then the reader is joined and the pipe closed."""
    if p.poll() is None or (reader is not None and reader.is_alive()):
        try:
            if hasattr(os, "killpg"):
                os.killpg(p.pid, signal.SIGKILL)
            else:
                p.kill()
        except OSError:
            pass
    try:
        p.wait(timeout=2)
    except Exception:
        pass
    if reader is not None:
        reader.join(2)
    for f in (p.stdout, p.stdin, p.stderr):
        try:
            if f: f.close()
        except Exception:
            pass


def _host_disk(sec: dict[str, Any], tpl: str, role: str) -> tuple[Path, list] | None:
    """(the file that keeps this answer between processes, what it must be for), or None for no disk cache. Opt-in: `cache_inputs` lists, as absolute paths, every file
    the lookup reads; each one's stamp is in the key, taken here, BEFORE the lookup runs, so a change during the lookup makes the next call miss. No time limit: a
    changed input is the only thing that changes the answer. A variable named by `cache_skip_env` (a pattern) redirects the lookup to files the list does not name, and a
    missing input cannot be stamped: both mean no disk cache."""
    inputs, skip = sec.get("cache_inputs"), sec.get("cache_skip_env", [])
    if not isinstance(inputs, list) or not inputs or not isinstance(skip, list):
        return None
    import fnmatch
    import hashlib
    import json
    if any(fnmatch.fnmatchcase(name, str(pat)) for pat in skip for name in os.environ):
        return None
    stamps = []
    for raw in inputs:
        p = os.path.expanduser(raw) if isinstance(raw, str) else ""
        st = _stat(Path(p)) if os.path.isabs(p) else None
        if st is None:
            return None
        stamps.append([p, list(st)])
    paths_sec = CFG.get("paths")
    folder = paths_sec.get("state") if isinstance(paths_sec, dict) else None
    if not isinstance(folder, str) or not folder:
        return None
    name = hashlib.sha256(json.dumps([tpl, role]).encode()).hexdigest()[:16]
    return Path(os.path.expanduser(folder)) / f"host-lookup-{name}.json", [tpl, role, stamps]


def _host_disk_read(disk: tuple[Path, list]) -> str | None:
    """The host kept for exactly these inputs, or None (no file, another stamp, or anything unreadable)."""
    import json
    try:
        kept = json.loads(disk[0].read_text(encoding="utf-8"))
        name = kept["host"] if kept["key"] == disk[1] else None
        return name if isinstance(name, str) and _HOST_NAME.fullmatch(name) else None
    except Exception:
        return None


def _host_disk_write(disk: tuple[Path, list], name: str) -> None:
    """Keep a good answer, replacing the file in one step (mode 0600, as mkstemp makes it). A folder that cannot be written keeps nothing."""
    import json
    import tempfile
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=disk[0].parent, prefix=".host-lookup.")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"key": disk[1], "host": name}, f)
        os.replace(tmp, disk[0])
    except OSError:
        pass
    finally:
        if tmp is not None and os.path.exists(tmp):
            os.unlink(tmp)


def _host_resolve(role: str) -> str | None:
    """The host a role names now, or None when there is no good answer: no lookup set, or no lookup of it has worked yet. Cached per role for `cache_seconds`; a failed
    lookup keeps the last good value and is not repeated for HOST_RETRY_SECONDS; one lookup of a role at a time, and no lock is held across it but that role's."""
    sec = CFG.get("hosts") if isinstance(CFG, dict) else None
    sec = sec if isinstance(sec, dict) else {}
    tpl = sec.get("lookup")
    if not isinstance(tpl, str) or not tpl.strip():
        return None
    key = (tpl, role)
    ttl = _hosts_number(sec, "cache_seconds", 30.0, True)

    def peek() -> tuple[bool, str | None]:
        """(settled, the answer): settled = no lookup is due, the answer is the cached value, or the last good one while a failed lookup rests."""
        now = _host_clock()
        with _HOST_LOCK:
            good, failed = _HOST_GOOD.get(key), _HOST_FAILED.get(key)
        if good is not None and 0 <= now - good[1] < ttl:
            return True, good[0]
        if failed is not None and 0 <= now - failed < HOST_RETRY_SECONDS:
            return True, good[0] if good else None
        return False, good[0] if good else None

    done, val = peek()
    if done:
        return val
    with _HOST_LOCK:
        lock = _HOST_ROLE_LOCKS.setdefault(role, threading.Lock())
    timing = sys.modules.get("stackshot.core.timing")      # loaded only where pages are timed; never imported here: a partial checkout of this file does without it
    with timing.phase("hostlookup") if timing else contextlib.nullcontext(), lock:
        done, val = peek()              # another thread may have asked while this one waited
        if done:
            return val
        disk = _host_disk(sec, tpl, role)
        got, why = (_host_disk_read(disk) if disk else None), ""
        if got is None:
            got, why = _host_lookup(tpl, role, _hosts_number(sec, "timeout", 5.0, False))
            if got is not None and disk:
                _host_disk_write(disk, got)
        with _HOST_LOCK:
            if got is not None:
                _HOST_GOOD[key] = (got, _host_clock())
                _HOST_FAILED.pop(key, None)
                return got
            first = key not in _HOST_FAILED
            _HOST_FAILED[key] = _host_clock()
        if first:                       # one line a failure streak, the role and the reason, never the lookup's output
            print(f"config hosts: the lookup of role {role!r} failed ({why}); " + ("the last good host stays" if val else "the word stays as written"), file=sys.stderr, flush=True)
        return val


def _host_reset() -> None:
    """A reload: every cached answer is due again (a lookup runs at the next read), and the failure marks go; the last good hosts stay, so a lookup that fails after a reload still has one
    to answer with. The cache key holds the lookup command, so a changed command never reuses another command's answer."""
    with _HOST_LOCK:
        for k, (v, _) in list(_HOST_GOOD.items()):
            _HOST_GOOD[k] = (v, float("-inf"))
        _HOST_FAILED.clear()


def host(value: Any) -> Any:
    """`value` as the host it names: a `host:<role>` word is looked up per [hosts] (cached); any other value, and a word with no good answer, comes back unchanged. Never raises."""
    role = _host_role(value)
    if role is None:
        return value
    try:
        got = _host_resolve(role)
    except Exception:
        got = None
    return got if got else value


def path(*keys: str, default: str | None = None) -> Path:
    v = get(*keys, default=default)
    if v is None:
        raise KeyError(".".join(keys))
    return Path(os.path.expanduser(str(v)))


def paths(*keys: str) -> list[Path]:
    """A config key holding a list of paths (a bare string counts as a one-item list), each `~`-expanded; absent or empty = []."""
    v = get(*keys)
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, (list, tuple)):
        return []
    return [Path(os.path.expanduser(x)) for x in v if isinstance(x, str) and x.strip()]


def state(*parts: str) -> Path:
    return path("paths", "state").joinpath(*parts)


def secrets(*parts: str) -> Path:
    return path("paths", "secrets").joinpath(*parts)


def page_dirs() -> list[str]:
    """[pages] dirs: the sub-directories of the pages checkout (paths.brain) that hold project pages, in order; a bare slug
    names a page in the FIRST one. Default ["projects"]; an instance with more lists them (the example file)."""
    v = PAGES_DIRS.raw()
    if isinstance(v, str):
        v = [v]
    out = [str(d).strip().strip("/") for d in (v or []) if str(d).strip().strip("/")]
    return out or ["projects"]


def page_dirs_re() -> str:
    """The page dirs as one non-capturing regex alternation, e.g. (?:projects|infra)."""
    import re
    return "(?:" + "|".join(re.escape(d) for d in page_dirs()) + ")"


def gbrain_bin() -> str:
    """[gbrain] bin: the gbrain command line (rename_page.py, page_debt.GbrainIO, the router's timeline notes). "gbrain" (a name found on PATH)
    by default; a path may start with ~. Read at import by rename_page.py: a change takes a restart. Only a "gbrain" flavor of pages uses it."""
    v = str(get("gbrain", "bin") or "").strip()
    return os.path.expanduser(v) if v else "gbrain"


def pages_mirror() -> tuple[str, str, str]:
    """[pages] mirror_source, mirror_checkout, mirror_branch (stackshot/projects/pages_mirror.py): the folder whose files are mirrored, the git checkout they are copied into (its push remote already set),
    and the branch that is pushed. A path may start with ~. The source or the checkout empty (the default) = the mirror is off; the branch is "main" unless set."""
    def one(setting: Setting[Any]) -> str:
        v = setting.raw()
        return os.path.expanduser(v.strip()) if isinstance(v, str) else ""
    branch = PAGES_MIRROR_BRANCH.raw()
    return one(PAGES_MIRROR_SOURCE), one(PAGES_MIRROR_CHECKOUT), branch.strip() if isinstance(branch, str) and branch.strip() else "main"


def copy_project_lines() -> bool:
    """[pages] copy_project_lines: whether stackshot copies a project's record (name, status, agents) onto its page's `display-name:`, `status:` and `agents:`
    lines after a project verb. True unless the key is the boolean false: the one switch that retires the copy on every brain (a shared brain's pages never get
    it, whatever this says: brains.shared_refusal). It stops the copied lines only: a new project's page is still made (`make_page`) on a brain that is not marked shared."""
    return PAGES_COPY_PROJECT_LINES.value()


def page_flavor() -> str:
    """[pages] flavor: how a session is told to update its page. "gbrain" = through gbrain's tools (add_timeline_entry,
    get_page/edit_page/put_page); "plain" (default) = edit the markdown file in the pages checkout, commit and push."""
    v = str(PAGES_FLAVOR.raw() or "plain").strip().lower()
    return v if v in ("plain", "gbrain") else "plain"


def ask_leaves_on() -> bool:
    """[ask] leaves: true (the default) lets the server take an ask off the owner's move when its author's write is, whole, one plain sentence saying it is wrong (ask_leaves.py); a dropped dependency only reminds its author. false = never removes: the
    reminder and the ask-time check on the owner's notes still show, nothing is taken off his move."""
    return ASK_LEAVES.value()


def ask_refuse_after() -> str:
    """[ask] refuse_after: the date (YYYY-MM-DD in the instance timezone) from which a needs=decision item without an ask
    line is refused rather than nagged. "" (the default) = never refuse, nag only. A value
    that is not a date reads as "" (nag)."""
    return ASK_REFUSE_AFTER.value()


def _day_text(v: Any) -> str:
    import datetime
    if not v:
        return ""
    try:
        return datetime.date.fromisoformat(str(v).strip()).isoformat()
    except ValueError:
        return ""


def ask_refuse_link_prefixes() -> tuple[str, ...]:
    """[ask] refuse_link_prefixes: URL prefixes whose pages are too long to decide from. A write that sets an ask (or an option) holding a link that starts with one is refused (model/decision_gates.py
    `_gate_ask_links`). A list, or one string; an entry that is not an http(s) URL is ignored, so is anything else. Empty (the default) = nothing refused. Read at each use: a reload is live."""
    return ASK_REFUSE_LINK_PREFIXES.value()


def _url_prefixes(v: Any) -> tuple[str, ...]:
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, (list, tuple)):
        return ()
    return tuple(t for t in (x.strip() for x in v if isinstance(x, str)) if re.match(r"(?i)https?://[^\s/]+", t) and not re.search(r"\s", t))


def board_check_mode() -> str:
    """[board_check] mode: the end-of-turn board check (pages.py check). "block" = a turn that
    did real work while its session owns open items it did not touch is asked once, at its Stop, to update or confirm them or
    to say `Board: no change, <reason>`; "note" = the same question kept for the next prompt instead of holding the turn (the later phase); "off" (the default) = never. Any other value reads as "off"."""
    return BOARD_CHECK_MODE.value()


def _board_check_of(v: str) -> str:
    return v if v in ("off", "block", "note") else "off"


# The temporary-directory prefix of the router's own `claude -p` call (router.run_call; the page-debt call shares it). The
# puller (puller.sessions) skips a registry record that lives in such a directory, so the call is never a client session.
ROUTER_CWD_PREFIX = "stackshot-router-"

from stackshot.core import config_audit as _config_audit  # noqa: E402
from stackshot.core.config_audit import AUDIT_BUILDER, agent_state_shared_path, AUDIT_SENDER, audit_agent, audit_at, audit_hourly, audit_registry_on, audit_times, audit_balance, audit_balance_minutes, audit_builder, audit_busy_tell, audit_busy_tell_hours, audit_enabled, audit_front_step_move_hours, audit_hand_idle, audit_hourly_line, audit_lane, audit_main, audit_max_calls, audit_max_minutes, audit_mode, audit_model, audit_mover_tell, audit_orphan_handover, audit_pattern_review, audit_project, audit_remind_hours, audit_stale_feed_project, audit_summary_to, audit_threshold, audit_wait_end, audit_wait_end_settle_minutes, is_audit_sender  # noqa: E402,F401
from stackshot.core.config_health import HEALTH_JUDGES, HEALTH_MAX_CALLS, HEALTH_MAX_CALLS_PER_DAY, HEALTH_MAX_MINUTES, HEALTH_MAX_RAISES_PER_DAY, HEALTH_MODES, HEALTH_PROGRESS_MINUTES, HEALTH_RAISE_AFTER_MINUTES, HEALTH_UNANSWERED_MINUTES, HEALTH_SENDER, health_judge, health_lane, health_max_calls, health_max_calls_per_day, health_max_minutes, health_max_raises_per_day, health_mode, health_model, health_progress_minutes, health_raise_after_minutes, health_skip_test_items, health_unanswered_minutes  # noqa: E402,F401


def background_agent_enabled() -> bool:
    """[background_agent] enabled: off by default (an instance whose fleet tool creates no agents leaves it off); read at each use. The one reading: the want for a background agent (service/background_want.enabled)
    and the router's call to it ask it first, so a switch that is off costs no lookup."""
    return BACKGROUND_AGENT_ENABLED.value()


REPORT_TO = "projects/example"        # the stand-in page the audit's summary and a release's report go to until an instance names its own


def model_busy_hold_guard() -> bool:
    """[model] busy_hold_guard (default true): the refusal of a hold an item's mover sets while one of its own running subagents, or a running release of a pull request tied to the item, is tied to that item (gates.gate_busy_hold). false = the check never runs. Read live, as `wait_guard_on` is."""
    v = get("model", "busy_hold_guard")
    return True if v is None else (v not in (False, 0) and str(v).strip().lower() not in ("false", "no", "off", "0"))


def model_brief_required() -> bool:
    """[model] brief_required (default true): a session's create or update that puts a decision or a step to the owner with no brief, or with no timeline sentence (happened=), is refused (gates.gate_brief_owed). false = neither check runs, nor the hint on a done mark or a close. Read live."""
    v = get("model", "brief_required")
    return True if v is None else (v not in (False, 0) and str(v).strip().lower() not in ("false", "no", "off", "0"))


def model_queued_behind() -> bool:
    """[model] queued_behind: a mover busy on another item reads waiting, queued behind that item, not on agent (model/queued.py). Default false; only a TOML true switches it on, read at use."""
    return get("model", "queued_behind", default=False) is True


def registry_audit_send() -> bool:
    """[registry_audit] send: whether the daily run sends the project registry check's findings (tools/registry_report.py) to the agents they are for, one message per agent a day. False (the default, and the
    reading of any value that is not the boolean true): the findings are on the run record and `audit.py registry` prints them, nobody is messaged."""
    return REGISTRY_AUDIT_SEND.value()


def registry_keeper_debts() -> bool:
    """[registry_audit] keeper_debts: whether the project registry check also reports the keeper-mark debts (keeper-not-listed, keeper-two-marks, keeper-retired, keeper-not-derived, keeper-page-ignored for a sub-page mark:
    tools/registry_report.py). False (the default, and the reading of any value that is not the boolean true): the check reports none of them, so nobody who edits a page is told of a mark's problem
    before the mark is put on projects on purpose (the stage that sets marks turns it on)."""
    return REGISTRY_KEEPER_DEBTS.value()


_REPORT_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)*")


def _report_slug(section: str, key: str) -> str:
    """The page key (or session name) set at [section] key, or REPORT_TO when the key is absent, empty or not shaped like one (letters, digits, dots, hyphens and underscores, "/" between the parts)."""
    v = get(section, key)
    v = v.strip() if isinstance(v, str) else ""
    return v if _REPORT_SLUG.fullmatch(v) else REPORT_TO


def publish_host_refusal(argv: list[str], address: Callable[[], str] | None = None, cfg: dict[str, Any] | None = None) -> str:
    """The refusal line of the publisher on a box that is not the server host, or "" when it may publish here: on the server host, on an install whose config names no server host (a one-box or a fresh
    install), and when the check itself cannot run. The publisher renders the board from this box's own copy of the store and its own state, commits it and pushes it, so a copy on another box would go
    out over the live board. The decision is `server_host_refusal`'s (an unresolved host word refuses: it is never read as this box). `argv`: the publisher's words, said back as the command to run on
    the server (`record_host_where`); `address`: asked only on a refusal that has no host name to give, for the address the server answers at ("" = none known)."""
    try:
        why, h = _server_host_decision(cfg)
    except Exception:  # noqa: BLE001
        return ""
    if not why:
        return ""
    command = "~/stackshot/bin/stackshot publish"
    where = record_host_where(command, argv, cfg)
    how = f"run it there: `{where}`" if where.startswith("ssh ") else f"run it on the server host: `{command} {shlex.join(argv)}`"
    if why == "other":
        says = f"[release] deploy_ssh says the server runs on {h} (if that is another name for this box, set deploy_ssh to this box's hostname)"
    elif why == "unresolved":
        says = f"[release] deploy_ssh is the host word {h} and its [hosts] lookup did not resolve, so it names no box this one can be (fix the lookup, or name the host)"
    else:
        says = "[server] box = false says the server runs on another box"
    at = address() if address and why != "other" else ""
    return (f"publish: refused on {socket.gethostname()}, which is not the server host: {says}{f'; the server answers at {at}' if at else ''}. "
            f"Nothing was fetched, written, committed or pushed; {how}")


def release_report_to() -> str:
    """[release] report_to: the page key (or session name) release.sh sends its report of each release to (green or red, the PR, the commit, what was restarted), and names in the line it prints when
    a release starts. Default "projects/example", the stand-in; a value that is not a page key or session name reads as the default (notes() says so)."""
    return _report_slug("release", "report_to")


def release_codex_review() -> bool:
    """[release] codex_review (default true): whether release.sh starts `salamander codex-review <repo> <pr>`, a read-only review of the PR by another model that is posted on the PR as a comment, for each single-PR release
    (started in a user unit of its own, never waited for, never able to fail or delay a release). false, "false", "no", "off" or "0" = not started. SALA_CODEX_REVIEW (the same words, any case, surrounding whitespace ignored) in the environment of a direct
    `release.sh --run` call turns it off as well. Read by release.sh at each release."""
    v = get("release", "codex_review")
    return True if v is None else (v not in (False, 0) and str(v).strip().lower() not in ("false", "no", "off", "0"))


def release_review_verdicts() -> bool:
    """[release] review_verdicts (default false), in the config of the box that runs release.sh: whether a release asks the server for its review verdicts too (tools/review_gate.py --server). Any value but
    false, "false", "no", "off" or "0" turns it on. Read by release.sh at each release."""
    v = get("release", "review_verdicts")
    return v is not None and v not in (False, 0) and str(v).strip().lower() not in ("false", "no", "off", "0")


def release_deploy_request() -> bool:
    """[release] deploy_request (default false): release.sh asks the stackshot-deploy.service on the deploy_ssh box for each deploy and rollback, through the deploy request ref, instead of running deploy.sh over
    ssh itself (docs/deploy-unit.md). Only true or "true" turns it on, and it does nothing without deploy_ssh. Read by release.sh at each release."""
    v = get("release", "deploy_request")
    return v is True or str(v).strip().lower() == "true"


def release_deploy_units() -> tuple[str, str]:
    """[release] deploy_request_unit and deploy_checkout_unit (both default ""): system units on the deploy_ssh box that release.sh starts with `systemctl --no-ask-password start`, the first to ask for a deploy or a
    rollback (instead of the login's own stackshot-deploy.service), the second after a deploy that succeeded. Read only with deploy_request on. A value that is not a plain *.service name raises ValueError."""
    out = []
    for key in ("deploy_request_unit", "deploy_checkout_unit"):
        v = get("release", key)
        v = "" if v is None else v
        if v != "" and not (isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_.@:][A-Za-z0-9_.@:-]*\.service", v)):
            raise ValueError(f"[release] {key} = {v!r} is not a unit name: a plain name ending in .service, with no leading '-', space or slash")
        out.append(v)
    return out[0], out[1]


def release_suitemap_warm() -> list[str]:
    """[release] suitemap_warm_cmd: the command, as words, that release.sh starts (detached, never waited for) after it deploys a merge: run in a checkout of the merge commit, it builds the
    suite picker's index of that commit where picks are made (see tests/suitemap.py warm), so the first pick after the merge loads it. "" (the default) = nothing is started. Never able to fail or delay a release."""
    import shlex
    try:
        return shlex.split(str(get("release", "suitemap_warm_cmd") or ""))
    except ValueError:
        return []


def release_running_from() -> str:
    """[release] running_from: an absolute folder path where this instance reads the running releases (the pr-<n> entries release_running.py writes), instead of <state>/releases/running. For a board that runs
    beside the main one with no deploy_ssh of its own: release.sh tells only the main instance, so this board points at the folder that one writes. "" (the default) = <state>/releases/running. Only the reader follows it."""
    v = get("release", "running_from")
    return v.strip() if isinstance(v, str) else ""


def release_deploy_ssh() -> str:
    """[release] deploy_ssh: the ssh host (an alias of ~/.ssh/config, or [user@]host) release.sh runs deploy.sh on, over `ssh -o BatchMode=yes <host>`, in the checkout `~/stackshot` there, for the box that runs release.sh
    while the server runs on another box. After a deploy there release.sh moves its own checkout to the same commit (a fast-forward, or a reset for a rollback) and restarts only the puller; a checkout that cannot follow (local changes) pauses the release queue and reports the release red. "" (the default) = the deploy runs
    here, as on a one-box install. A value that names this box (its own name, short name or a loopback name or address; a host word that resolves to it) reads as "" too: the box that runs release.sh is the one
    the deploy runs on already, unless the value has a user@ part that is not the user running release.sh (then the deploy goes over ssh as that user). `~/.ssh/config` is not read for this: this box's name wins over an ssh alias spelled the same. A value that cannot be checked (the
    agentbox check fails to import or run) is kept: the deploy goes over ssh rather than locally. release.sh checks the value is a host name and refuses the deploy otherwise."""
    try:
        why, h = _server_host_decision()
    except Exception:
        h = get("release", "deploy_ssh")
        return h.strip() if isinstance(h, str) and h.strip() else ""
    if why:
        return h
    if h and "@" in h:
        import getpass
        try:
            me = getpass.getuser()
        except Exception:
            return h
        if h.rsplit("@", 1)[0] != me:
            return h
    return ""


def _server_host_decision(cfg: dict[str, Any] | None = None) -> tuple[str, str]:
    """Whether this box is the server host, as (reason, deploy_ssh): reason "" when it is (or when the config names no server host at all), "unresolved" (deploy_ssh is a host word whose [hosts] lookup
    did not resolve), "other" (deploy_ssh names another box) or "box_false" (`[server] box = false` and no host named). The rules are `server_host_refusal`'s; the callers build their own wording from the reason."""
    from stackshot.core import agentbox
    h = get("release", "deploy_ssh", cfg=cfg)
    h = h.strip() if isinstance(h, str) else ""
    if h and _host_role(h) is not None:
        return "unresolved", h
    if h and not agentbox.is_this_box(h):
        return "other", h
    if not h and server_box(cfg) is False:
        return "box_false", h
    return "", h


def server_elsewhere(cfg: dict[str, Any] | None = None) -> bool:
    """[release] deploy_ssh names another machine than this one. No host named, or a host word with no answer now, is not another machine."""
    return _server_host_decision(cfg)[0] == "other"


def server_host_refusal(cfg: dict[str, Any] | None = None) -> str:
    """Why this box is not the instance's server host, as one line, or "" when it is (or when the config names no server host at all, so a fresh install is not refused). install.sh `units`
    asks it once, before it touches a unit. The config names the server host in two places: `[release] deploy_ssh` (the host the server runs on, for a box that only runs release.sh; a host
    word resolves to the host it names now) and `[server] box = false` (this box was told it is not the server box, as INSTALL.md's "Moving the server to another box" sets on a box that
    only runs sessions). A host that names this box (its own name or short name, a loopback name or address) is the server host; any other is not, an alias of ~/.ssh/config or an address of this box
    included (the check makes no lookup of its own). A host word whose lookup does not resolve stays a word, so it names no box this one can be: refused, and the line says the lookup did not resolve.
    `deploy_ssh` naming another box wins over `[server] box = true`. `[server] box = true` and no host named both leave the box alone. The caller treats a check that cannot run at all (a config that cannot be read)
    as no refusal."""
    why, h = _server_host_decision(cfg)
    me = socket.gethostname()
    if why == "unresolved":
        return f"this box ({me}) is not the server host: [release] deploy_ssh is the host word {h} and its [hosts] lookup did not resolve, so it names no box this one can be (fix the lookup, or name the host)"
    if why == "other":
        return f"this box ({me}) is not the server host: [release] deploy_ssh names {h}, so the server's units belong there (an alias or an address of this box is not recognized: name this box by its hostname)"
    if why == "box_false":
        return f"this box ({me}) is not the server host: [server] box = false says the server runs on another box"
    return ""


def record_host_where(command: str, argv: list[str], cfg: dict[str, Any] | None = None) -> str:
    """Where a tool that reads or writes the project record must run when this box may not run it, or "" when it may run here (the server host, an install whose config names no server host, or a check
    that cannot run: a config that cannot be read). The ssh form `ssh <host> '<command> <argv>'`, the host being [release] deploy_ssh when that is a plain host word, else "on the server box".
    `command` is the program as the record host runs it (`python3 ~/stackshot/stackshot/tools/project.py`, `~/stackshot/bin/stackshot projects rename`)."""
    try:
        why, h = _server_host_decision(cfg)
    except Exception:  # noqa: BLE001
        return ""
    if not why:
        return ""
    ok = bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._@-]*", h)) and _host_role(h) is None
    return f"ssh {h} " + shlex.quote(f"{command} {shlex.join(argv)}".strip()) if ok else "on the server box"


def record_host_refusal(command: str, argv: list[str], cfg: dict[str, Any] | None = None) -> str:
    """The refusal line of a tool that reads or writes the project record, off the server box, or "" when it may run here. The record lives on the server box; a copy on another box (a client's
    checkout of the store) can be hundreds of commits behind, so a dry run there plans from old state and an --apply writes the old copy over the live record. The line names where to run it
    (`record_host_where`). The decision is `server_host_refusal`'s, the wording is not: install.sh `units` words it for the server's units, this for the record. The caller skips this check when it was
    pointed at a copy on purpose (--store DIR, a rehearsal)."""
    try:
        why, h = _server_host_decision(cfg)
    except Exception:  # noqa: BLE001
        return ""
    if not why:
        return ""
    me = socket.gethostname()
    if why == "other":
        head = f"this box ({me}) is not the server host: [release] deploy_ssh names {h}, where the project record lives (if {h} is another name for this box, set deploy_ssh to this box's hostname)"
    else:
        head = server_host_refusal(cfg)
    return (f"{head}; its copy of the project record may be behind the live one, so nothing is read or written here (a dry run would plan from old state, an --apply would write it over the live record). "
            f"Run it where the record is: {record_host_where(command, argv, cfg)}")


def report_notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """Lines for a [audit] summary_to or [release] report_to that is set and cannot be used (see _report_slug): the default stands in its place, so the reports would go to the stand-in page."""
    out: list[str] = []
    for section, key in (("audit", "summary_to"), ("release", "report_to")):
        v = get(section, key, cfg=cfg)
        if v is None or (isinstance(v, str) and not v.strip()):
            continue
        if not isinstance(v, str) or not _REPORT_SLUG.fullmatch(v.strip()):
            out.append(f"[{section}] {key} = {v!r} is not a page key or session name (letters, digits, \".\", \"-\" and \"_\", with \"/\" between the parts), so {REPORT_TO} is used: set a page key such as \"projects/example-reports\"")
    return out


# ---------------------------------------------------------------- typed settings
# One declaration per setting: its table, key, default and how the value a file holds is read. The accessors below read through these, and notes() names a key of a
# declared table that no declaration holds (config_notes.unknown_key_notes). A table is declared whole: every key this version reads from it.
_V = TypeVar("_V")


@dataclass(frozen=True)
class Setting(Generic[_V]):
    table: str
    key: str
    default: _V
    read: Callable[[Any, _V], _V]      # (the value as written, None when unset; the default) -> the value

    def raw(self, cfg: dict[str, Any] | None = None) -> Any:
        return get(self.table, self.key, cfg=cfg)

    def value(self) -> _V:
        return self.read(self.raw(), self.default)

    def of(self, table: dict[str, Any]) -> _V:      # for a reader that took the whole table first: the value as written, so a host word stays a word
        return self.read(table.get(self.key), self.default)


def _text(v: Any, default: str) -> str:
    return str(v or "").strip() or default


def _switch(v: Any, default: bool) -> bool:
    return default if v is None else (v not in (False, 0) and str(v).strip().lower() not in ("false", "no", "off", "0"))


def _count(v: Any, default: int) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return default
    return n if isinstance(v, (int, str)) and not isinstance(v, bool) and n >= 0 else default


def _seconds(v: Any, default: float) -> float:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return default
    return n if n >= 1 else default


def _days(v: Any, default: float) -> float:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return default
    return n if n > 0 else default


def _true(v: Any, default: bool) -> bool:
    return default if v is None else v is True


def _want_count(v: Any, default: int) -> int:     # unlike _count: a float is cut to a whole number and true is 1
    try:
        n = int(v)
    except (TypeError, ValueError):
        return default
    return n if n >= 0 else default


def _cap_switch(v: Any, default: bool) -> bool:      # unlike _switch: only a text is read for its word, any other value by its truth ([] is off)
    if isinstance(v, str):
        return v.strip().lower() not in ("false", "no", "0", "off")
    return default if v is None else bool(v)


def _weekday(v: Any, default: int) -> int:
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        return default
    return n if -1 <= n <= 6 else default


def _whole_from_one(v: Any, default: int) -> int:     # unlike _count: a float is cut to a whole number; unlike _want_count: 0 and true are no number
    if isinstance(v, bool):
        return default
    try:
        n = int(v)
    except (TypeError, ValueError):
        return default
    return n if n >= 1 else default


def _whole_floored(v: Any, default: int) -> int:     # a negative number reads as 0, not as the default
    if isinstance(v, bool):
        return default
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return default


def _from_zero(v: Any, default: float) -> float:     # a negative number reads as 0; "" is unset
    try:
        return max(0.0, default if v is None or v == "" else float(v))
    except (TypeError, ValueError):
        return default


def _texts(v: Any, default: tuple[str, ...]) -> tuple[str, ...]:     # one text or a list of them
    if v is None:
        return default
    if isinstance(v, str):
        v = [v]
    return tuple(str(x) for x in v if str(x or "")) if isinstance(v, list) else default


def _as_table(v: Any, default: dict[str, Any]) -> dict[str, Any]:
    return v if isinstance(v, dict) else default


def _as_is(v: Any, default: Any) -> Any:     # only unset takes the default
    return default if v is None else v


def _park_days(v: Any, default: int) -> int:
    try:
        return max(1, int(default if v is None or v == "" else v))
    except (TypeError, ValueError):
        return default


def _age_seconds(v: Any, default: float) -> float:     # 0 is a value here (no copy is used); NaN and a text are not
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v < 0:
        return default
    return float(v)


def _int_from_zero(v: Any, default: int) -> int:     # unlike _count: a text is no number
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else default


def _plain_text(v: Any, _: str) -> str:     # as written: spaces stay
    return str(v or "")


def _reason_max(v: Any, default: int) -> int:     # 0 and "" are no limit; a text that is no number raises
    return int((default if v is None else v) or 0)


def _one_up(v: Any, default: int) -> int:     # unlike _count: 0 is no number; a float is none either, so it is never converted
    if isinstance(v, bool) or not isinstance(v, (int, str)):
        return default
    try:
        n = int(v)
    except ValueError:
        return default
    return n if n >= 1 else default


def _one_of(words: tuple[str, ...]) -> Callable[[Any, str], str]:     # one of the words in any case, else the default
    return lambda v, default: w if (w := _text(v, default).lower()) in words else default


def _yes(v: Any, default: bool) -> bool:      # unlike _switch: only true and the words "true", "1" and "yes" switch it on
    return default if v is None else v is True or str(v).strip().lower() in ("true", "1", "yes")


RUNNER_PROCESSES = ("inline", "unit")


def _positive(v: Any, default: float) -> float:
    n = _days(v, default)
    return default if isinstance(v, bool) else n


def _process(v: Any, default: str) -> str:
    s = _text(v, default).lower()
    return s if s in RUNNER_PROCESSES else "inline"


RUNNER_PROCESS = Setting("runner", "process", "unit", _process)
WAIT_GUARD_ENABLED = Setting("wait_guard", "enabled", True, _switch)
WAIT_GUARD_MAX_CALLS = Setting("wait_guard", "max_calls", 30, _count)                # model calls per rolling hour
WAIT_GUARD_TIMEOUT = Setting("wait_guard", "timeout_seconds", 30.0, _seconds)        # one call, before the write goes through unjudged
WAIT_GUARD_MODEL = Setting("wait_guard", "model", "", _text)
FRESHNESS = tuple(Setting("freshness", k, days, _days) for k, days in (("call_days", 1.0), ("agent_days", 1.0), ("external_days", 3.0)))
STEPS_OWNER_SHELL = Setting("steps", "owner_shell", "", lambda v, _: _shell_mode_of(v))
STEPS_BASH_HOST = Setting("steps", "bash_host", "", _text)
STEPS_SHELL_NAME = Setting("steps", "shell_name", "", _text)
STEPS_SHELL_URL = Setting("steps", "shell_url", "", lambda v, _: _shell_url_of(v))
REGISTRY_AUDIT_SEND = Setting("registry_audit", "send", False, _true)
REGISTRY_KEEPER_DEBTS = Setting("registry_audit", "keeper_debts", False, _true)
BOARD_CHECK_MODE = Setting("board_check", "mode", "off", lambda v, default: _board_check_of(_text(v, default).lower()))
ITEMS_API_OWNER_MOVER_KIND = Setting("items_api", "owner_mover_kind", "legacy", lambda v, default: _text(v, default).lower())
LADDER_ENABLED = Setting("ladder", "enabled", False, _true)
LADDER_LOOK_MINUTES = Setting("ladder", "look_minutes", 30.0, _days)
ANSWER_TIMELINE_ENABLED = Setting("answer_timeline", "enabled", False, _true)
ANSWER_TIMELINE_SECOND_BRAIN = Setting("answer_timeline", "second_brain", False, _true)
PRESENCE_MINUTES = Setting("presence", "minutes", 30.0, _positive)
LOCKS_CROSS_PROCESS = Setting("locks", "cross_process", True, lambda v, _: v is not False)
ASK_LEAVES = Setting("ask", "leaves", True, lambda v, _: v is not False)
ASK_REFUSE_AFTER = Setting("ask", "refuse_after", "", lambda v, _: _day_text(v))
ASK_REFUSE_LINK_PREFIXES = Setting("ask", "refuse_link_prefixes", (), lambda v, _: _url_prefixes(v))
BACKGROUND_AGENT_ENABLED = Setting("background_agent", "enabled", False, lambda v, _: v is True or str(v).strip().lower() in ("true", "1", "yes", "on"))
BACKGROUND_AGENT_MAX_OPEN = Setting("background_agent", "max_open", 3, _want_count)                     # wants open at once
BACKGROUND_AGENT_COOLDOWN_MINUTES = Setting("background_agent", "cooldown_minutes", 60, _want_count)    # before a project whose want was served wants again
GREEN_PR_REPOS = Setting("green_pr", "repos", (), lambda v, _: tuple(str(x) for x in v) if isinstance(v, (list, tuple)) else ())
GREEN_PR_MINUTES = Setting("green_pr", "minutes", 30.0, _days)                                          # a positive number, else the default
WAITING_CAP_DAYS = Setting("waiting", "cap_days", 7.0, _days)
WAITING_CAP_NEEDS_OWNER = Setting("waiting", "cap_needs_owner", True, _cap_switch)
WAITING_BASIS_WEEKDAY = Setting("waiting", "basis_weekday", 0, _weekday)
WAITING_DATED_MIN_HOURS = Setting("waiting", "dated_wait_min_hours", 1.0, _days)
AUTOSPAWN_ENABLED = Setting("autospawn", "enabled", False, _true)
AUTOSPAWN_IDLE_MINUTES = Setting("autospawn", "idle_minutes", 60.0, _days)       # no real progress for this long
AUTOSPAWN_BUSY_OVER = Setting("autospawn", "busy_over", 6, _whole_floored)       # the lead holds more than this many STARTED items
AUTOSPAWN_PER_PROJECT = Setting("autospawn", "per_project", 3, _whole_from_one)  # scoped engineers at once on one project's items (beyond the lead)
AUTOSPAWN_TOTAL = Setting("autospawn", "total", 9, _whole_from_one)              # scoped engineers at once; three projects can each reach per_project
AUTOSPAWN_PER_PASS = Setting("autospawn", "per_pass", 2, _whole_from_one)        # requests to sala one pass (one minute) may raise; the rest wait for the next pass
AUTOSPAWN_SALA = Setting("autospawn", "sala", "", _text)
AUTOSPAWN_ESCALATE_PROJECT = Setting("autospawn", "escalate_project", "", _text)
AUTOSPAWN_SALA_TIMEOUT = Setting("autospawn", "sala_timeout", 30.0, _days)       # seconds one `sala op spawn` may take (a longer call is a stuck one)
JOB_ALERT_PROJECTS: Setting[dict[str, Any]] = Setting("job_alert", "projects", {}, _as_table)
JOB_ALERT_INTERVALS: Setting[dict[str, Any]] = Setting("job_alert", "intervals", {}, _as_table)
JOB_ALERT_FALLBACK_PROJECT = Setting("job_alert", "fallback_project", "", _text)
JOB_ALERT_GRACE_MINUTES = Setting("job_alert", "grace_minutes", 10.0, _from_zero)
SAID_TRANSCRIPTS = Setting("said", "transcripts", ("~/.claude/projects",), _texts)   # where Claude Code keeps the transcripts on the box
SAID_INJECTED_MARKER = Setting("said", "injected_marker", "", lambda v, _: str(v or ""))
SAID_INJECTED_PREFIXES: Setting[tuple[str, ...]] = Setting("said", "injected_prefixes", (), _texts)
SAID_INJECTED_PHRASES: Setting[tuple[str, ...]] = Setting("said", "injected_phrases", (), _texts)
TERMINAL_FALLBACK_PROJECT = Setting("terminal", "fallback_project", "", _text)
CANVAS_IMPORT = Setting("canvas", "import", False, _true)
CANVAS_WRITE = Setting("canvas", "write", False, _true)
FOR_YOU_SLACK_COMMAND = Setting("for_you", "slack_command", "", _text)
SLACK_POST_AGENT = Setting("slack_post", "agent", "", _text)
SLACK_POST_CHANNELS: Setting[Any] = Setting("slack_post", "channels", {}, _as_is)      # judged by service/slack_post.py
SLACK_POST_TOKEN_FILE = Setting("slack_post", "token_file", "", _text)
STEP_PROOF_LIVE: Setting[bool | None] = Setting("step_proof", "live", None, lambda v, _: None if v is None else bool(v))   # None: the first pass is dry, the next ones act
CHECK_GITHUB_MINUTES = Setting("check", "github_minutes", 5.0, _from_zero)
STALE_WAITS_MODE = Setting("stale_waits", "mode", "report", lambda v, default: _text(v, default).lower())
STALE_WAITS_KEEPER = Setting("stale_waits", "keeper", "", _text)
STALE_WAITS_NEVER_CLOSE: Setting[list[Any]] = Setting("stale_waits", "never_close", [], lambda v, default: v if isinstance(v, list) else default)
STALE_WAITS_MAX_CALLS = Setting("stale_waits", "max_calls", 10, _int_from_zero)      # model calls one run makes at most
STALE_WAITS_MODEL = Setting("stale_waits", "model", "", _text)
ANCHORS_OFFERS = Setting("anchors", "offers", True, lambda v, default: v if isinstance(v, bool) else default)
CALLER_KEYS_ITEM_PROJECT = Setting("caller_keys", "item_project", "", _text)
GLOSSARY_TERMS = Setting("glossary", "terms", "", lambda v, _: str(v or ""))
IDLE_PARK_DAYS = Setting("idle", "park_days", 3, _park_days)
REGISTRY_SNAPSHOT_MAX_AGE = Setting("registry_snapshot", "max_age_seconds", 3 * 86400.0, _age_seconds)
MACHINES_PANEL_LATEST_LOOKUPS = Setting("machines_panel", "latest_lookups", True, _as_is)
MACHINES_PANEL_PACKAGES: Setting[Any] = Setting("machines_panel", "packages", [], lambda v, default: v or default)
PORTAL_ACCOUNT_ID = Setting("portal", "account_id", "", _plain_text)
PORTAL_SERVER_ID = Setting("portal", "server_id", "", _plain_text)
PORTAL_TOKEN_FILE: Setting[Any] = Setting("portal", "token_file", None, _as_is)
PORTAL_CATALOG_FILE: Setting[Any] = Setting("portal", "catalog_file", "", _as_is)
PORTAL_CATALOG_COMMIT = Setting("portal", "catalog_commit", False, lambda v, _: bool(v))
CLOSE_REASON_MAX = Setting("close", "reason_max", 120, _reason_max)      # a close's reason is one short line
INVITES_ADMINS: Setting[Any] = Setting("invites", "admins", None, _as_is)      # judged by core/invites.py, as mcp_url is
INVITES_MCP_URL: Setting[Any] = Setting("invites", "mcp_url", None, _as_is)
ANDROID_PACKAGE_NAME: Setting[Any] = Setting("android_app_links", "package_name", None, _as_is)      # both judged by web/routes/app_links.py
ANDROID_FINGERPRINTS: Setting[Any] = Setting("android_app_links", "sha256_cert_fingerprints", None, _as_is)
HEALTH_MODE = Setting("health", "mode", "on", _one_of(HEALTH_MODES))
HEALTH_JUDGE = Setting("health", "judge", "model", _one_of(HEALTH_JUDGES))
HEALTH_PROGRESS = Setting("health", "progress_minutes", HEALTH_PROGRESS_MINUTES, _one_up)
HEALTH_UNANSWERED = Setting("health", "unanswered_minutes", HEALTH_UNANSWERED_MINUTES, _one_up)
HEALTH_RAISE_AFTER = Setting("health", "raise_after_minutes", HEALTH_RAISE_AFTER_MINUTES, _one_up)
HEALTH_CALLS = Setting("health", "max_calls", HEALTH_MAX_CALLS, _one_up)
HEALTH_MINUTES = Setting("health", "max_minutes", HEALTH_MAX_MINUTES, _one_up)
HEALTH_CALLS_PER_DAY = Setting("health", "max_calls_per_day", HEALTH_MAX_CALLS_PER_DAY, _one_up)
HEALTH_RAISES_PER_DAY = Setting("health", "max_raises_per_day", HEALTH_MAX_RAISES_PER_DAY, _one_up)
HEALTH_LANE = Setting("health", "lane", "", lambda v, default: w if re.fullmatch(r"[a-z][a-z0-9-]*", w := _text(v, default)) else default)
HEALTH_MODEL = Setting("health", "model", "", _text)
HEALTH_SKIP_TEST_ITEMS = Setting("health", "skip_test_items", True, lambda v, _: v is not False)
AGENT_STATE_SHARED_PATH = Setting("agent_state", "shared_path", "", lambda v, default: v.strip() if isinstance(v, str) else default)
UI_LOCALE_DIR: Setting[Any] = Setting("ui", "locale_dir", None, _as_is)
UI_DRIVE_SCHEME: Setting[Any] = Setting("ui", "drive_scheme", "", _as_is)      # judged by core/drive_open.py
JOB_GAP_REPOS: Setting[dict[str, Any]] = Setting("job_gap", "repos", {}, _as_table)
def _vm_machines(v: Any, _: Any) -> tuple[str, ...]:      # one machine token's name, or a list of them
    return tuple(dict.fromkeys(n for x in (v if isinstance(v, list) else [v]) if (n := str(x or "").strip())))


VM_GITHUB_MACHINE: Setting[Any] = Setting("vm_github", "machine", (), _vm_machines)      # as written: service/vm_github.py reads it from the whole table, so a host word stays a word
VM_GITHUB_APP_DIR: Setting[Any] = Setting("vm_github", "app_dir", "", _as_is)      # these three judged by service/vm_github.py; write and read, and app_dir outside a group, give nobody a token
VM_GITHUB_WRITE: Setting[Any] = Setting("vm_github", "write", [], _as_is)
VM_GITHUB_READ: Setting[Any] = Setting("vm_github", "read", [], _as_is)
VM_GITHUB_SESSIONS: Setting[Any] = Setting("vm_github", "sessions", [], _as_is)      # judged by service/member_scope.py
VM_GITHUB_TOKEN_MACHINES: Setting[Any] = Setting("vm_github", "token_machines", (), _vm_machines)      # of `machine`, those given a token; these two judged by service/vm_github.py
VM_GITHUB_GROUP: Setting[Any] = Setting("vm_github", "group", {}, _as_is)
VM_GITHUB_DELIVERY: Setting[Any] = Setting("vm_github", "delivery", {}, _as_is)      # { <VM> = "<its delivery key's client name>" }, the one token given GitHub tokens
VM_JOBS_MODEL = Setting("vm_jobs", "model", False, _yes)      # these three read by core/vm_jobs.py: the model calls go to the VM `machine`, calling from one of `addresses`
VM_JOBS_SALA = Setting("vm_jobs", "sala", False, _yes)      # the fleet tool's calls go to that VM too
VM_JOBS_MACHINE = Setting("vm_jobs", "machine", "", _text)
VM_JOBS_ADDRESSES: Setting[tuple[str, ...]] = Setting("vm_jobs", "addresses", (), lambda v, _: tuple(str(a) for a in v) if isinstance(v, list) else ())
VM_DELIVERY_SUFFIX = "-deliver"      # a client name that ends so is a delivery key, held to its own route (web/delivery_gate.py)
REVIEW_VERDICTS_KEY: Setting[Any] = Setting("review_verdicts", "key", "", _as_is)      # the reviewer's client name; these three judged by core/review_verdicts.py
REVIEW_VERDICTS_REPOS: Setting[Any] = Setting("review_verdicts", "repos", [], _as_is)      # the repositories where only the server's verdicts count
REVIEW_VERDICTS_ALERT_TO: Setting[Any] = Setting("review_verdicts", "alert_to", "", _as_is)
REVIEW_KEY_SUFFIX = "-verdict"      # a client name that ends so is a reviewer's key, held to its own route (web/delivery_gate.py)
RELEASE_STATE_KEY: Setting[Any] = Setting("release_state", "key", "", _as_is)      # the deployer's client name; judged by service/release_state.py
DEPLOYER_KEY_SUFFIX = "-deployer"      # a client name that ends so is a deployer's key, held to its own route (web/delivery_gate.py)
CROSSING_REPORT_ENABLED = Setting("crossing_report", "enabled", True, _yes)
CROSSING_REPORT_TO = Setting("crossing_report", "to", "", _text)              # "" = [audit] summary_to
CROSSING_REPORT_SENDER = Setting("crossing_report", "sender", "", _text)      # "" = the report's own name, here and in the two below
REFUSAL_REPORT_ENABLED = Setting("refusal_report", "enabled", False, _yes)
REFUSAL_REPORT_TO = Setting("refusal_report", "to", "", _text)
REFUSAL_REPORT_TOP = Setting("refusal_report", "top", 6, lambda v, default: v if isinstance(v, int) and 1 <= v <= 20 else default)
REFUSAL_REPORT_SENDER = Setting("refusal_report", "sender", "", _text)
RULEBOOK_ENABLED = Setting("rulebook_scan", "enabled", False, _yes)
RULEBOOK_FILES: Setting[Any] = Setting("rulebook_scan", "files", (), _as_is)      # judged by tools/rulebook_scan.py
RULEBOOK_KEEPER = Setting("rulebook_scan", "keeper", "", _text)
RULEBOOK_TERMS = Setting("rulebook_scan", "terms", "tests/retired_terms.toml", _text)
RULEBOOK_SERVER = Setting("rulebook_scan", "server", "stackshot/web/server.py", _text)
RULEBOOK_SALA = Setting("rulebook_scan", "sala", "sala", _text)
RULEBOOK_HELP_VERBS: Setting[list[str]] = Setting("rulebook_scan", "help_verbs", ["op"], lambda v, default: [str(x) for x in v] if isinstance(v, list) else default)
RULEBOOK_SENDER = Setting("rulebook_scan", "sender", "", _text)
RULEBOOK_SALA_LIB = Setting("rulebook_scan", "sala_lib", "", _text)
RULEBOOK_SALA_KEEPER = Setting("rulebook_scan", "sala_keeper", "", _text)
STANDBY_EXTRA_DIRS: Setting[Any] = Setting("standby_copy", "extra_dirs", [], _as_is)      # read by tools/standby_copy.py as paths
STANDBY_PUSH_TO = Setting("standby_copy", "push_to", "", _text)
STANDBY_PUSH_KEY = Setting("standby_copy", "push_key", "", _text)
STANDBY_PUSH_KNOWN_HOSTS = Setting("standby_copy", "push_known_hosts", "", _text)
STANDBY_PUSH_TIMEOUT: Setting[Any] = Setting("standby_copy", "push_timeout", 300.0, _as_is)      # judged by tools/standby_push.py
PAGE_RULE_GRACE_MINUTES = Setting("page_rule", "grace_minutes", 30, lambda v, default: int(default if v is None else v))
PAGE_RULE_SLACK_SECONDS = Setting("page_rule", "slack_seconds", 300, lambda v, default: int(v or default))
PAGE_GATE_KEEPER_CURRENCY: Setting[Any] = Setting("page_gate", "keeper_currency", None, _as_is)      # judged by projects/pages.py
SCOPE_ORDER: Setting[Any] = Setting("project_scopes", "order", None, _as_is)      # these six keep their defaults in projects/projects.py
SCOPE_DEFAULT: Setting[Any] = Setting("project_scopes", "default", None, _as_is)
SCOPE_ORGS: Setting[Any] = Setting("project_scopes", "orgs", None, _as_is)
SCOPE_RETIRED_STATUSES: Setting[Any] = Setting("project_scopes", "retired_statuses", None, _as_is)
SCOPE_BY_PREFIX: Setting[Any] = Setting("project_scopes", "by_prefix", None, _as_is)
SCOPE_BY_TAG: Setting[Any] = Setting("project_scopes", "by_tag", None, _as_is)
# [audit]: the readers are the audit_* functions of core/config_audit.py, which hold each value's judging.
AUDIT_ENABLED_SETTING = Setting("audit", "enabled", False, _yes)
AUDIT_AGENT_SETTING = Setting("audit", "agent", "", _text)
AUDIT_PROJECT_SETTING = Setting("audit", "project", _config_audit.AUDIT_PROJECT, _text)
AUDIT_AT_SETTING: Setting[Any] = Setting("audit", "at", _config_audit.AUDIT_AT, _as_is)
AUDIT_MODE_SETTING: Setting[Any] = Setting("audit", "mode", "script", _as_is)
AUDIT_MAX_CALLS_SETTING: Setting[Any] = Setting("audit", "max_calls", _config_audit.AUDIT_MAX_CALLS, _as_is)
AUDIT_MAX_MINUTES_SETTING: Setting[Any] = Setting("audit", "max_minutes", _config_audit.AUDIT_MAX_MINUTES, _as_is)
AUDIT_THRESHOLD_SETTING: Setting[Any] = Setting("audit", "threshold", _config_audit.AUDIT_THRESHOLD, _as_is)
AUDIT_FRONT_STEP_MOVE_HOURS_SETTING: Setting[Any] = Setting("audit", "front_step_move_hours", _config_audit.AUDIT_FRONT_STEP_MOVE_HOURS, _as_is)
AUDIT_REMIND_HOURS_SETTING: Setting[Any] = Setting("audit", "remind_hours", _config_audit.AUDIT_REMIND_HOURS, _as_is)
AUDIT_WAIT_END_SETTING: Setting[Any] = Setting("audit", "wait_end", "fix", _as_is)
AUDIT_WAIT_END_SETTLE_MINUTES_SETTING: Setting[Any] = Setting("audit", "wait_end_settle_minutes", _config_audit.AUDIT_WAIT_END_SETTLE_MINUTES, _as_is)
AUDIT_HOURLY_LINE_SETTING = Setting("audit", "hourly_line", True, _true)
AUDIT_HAND_IDLE_SETTING = Setting("audit", "hand_idle", True, _true)
AUDIT_MOVER_TELL_SETTING = Setting("audit", "mover_tell", True, _true)
AUDIT_BUSY_TELL_SETTING = Setting("audit", "busy_tell", True, _true)
AUDIT_BUSY_TELL_HOURS_SETTING: Setting[Any] = Setting("audit", "busy_tell_hours", _config_audit.AUDIT_BUSY_TELL_HOURS, _as_is)
AUDIT_BALANCE_SETTING = Setting("audit", "balance", True, _true)
AUDIT_BALANCE_MINUTES_SETTING: Setting[Any] = Setting("audit", "balance_minutes", _config_audit.AUDIT_BALANCE_MINUTES, _as_is)
AUDIT_ORPHAN_HANDOVER_SETTING: Setting[Any] = Setting("audit", "orphan_handover", "report", _as_is)
AUDIT_BUILDER_SETTING = Setting("audit", "builder", "", _text)
AUDIT_STALE_FEED_PROJECT_SETTING = Setting("audit", "stale_feed_project", "", _text)
AUDIT_MAIN_SETTING = Setting("audit", "main", "", _text)
AUDIT_SUMMARY_TO_SETTING: Setting[Any] = Setting("audit", "summary_to", REPORT_TO, _as_is)
AUDIT_MODEL_SETTING = Setting("audit", "model", "", _text)
AUDIT_LANE_SETTING = Setting("audit", "lane", "", _text)
AUDIT_PATTERN_REVIEW_SETTING: Setting[Any] = Setting("audit", "pattern_review", "off", _as_is)
CATCH_REPORT_ENABLED = Setting("catch_report", "enabled", False, _yes)
CATCH_REPORT_TO = Setting("catch_report", "to", "", _text)
CATCH_REPORT_TOP = Setting("catch_report", "top", 5, lambda v, default: v if isinstance(v, int) and 1 <= v <= 20 else default)
CATCH_REPORT_SENDER = Setting("catch_report", "sender", "", _text)
REGISTRY_DB_HOST: Setting[Any] = Setting("registry_database", "host", None, _as_is)      # these seven are judged by registry/connect.py
REGISTRY_DB_PASSWORD_FILE: Setting[Any] = Setting("registry_database", "password_file", None, _as_is)
REGISTRY_DB_PORT: Setting[Any] = Setting("registry_database", "port", 5432, _as_is)
REGISTRY_DB_NAME: Setting[Any] = Setting("registry_database", "dbname", "registry", _as_is)
REGISTRY_DB_USER: Setting[Any] = Setting("registry_database", "user", "registry", _as_is)
REGISTRY_DB_CONNECT_TIMEOUT: Setting[Any] = Setting("registry_database", "connect_timeout_seconds", None, _as_is)
REGISTRY_DB_CACHE: Setting[Any] = Setting("registry_database", "cache_seconds", None, _as_is)


def _not_false(v: Any, _: bool) -> bool:     # only the boolean false turns it off
    return v is not False


# [released], [front], [web] and [pages]. A key read with _as_is is judged by the code that reads it.
RELEASED_REPOS: Setting[Any] = Setting("released", "repos", None, _as_is)
RELEASED_LAST_GOOD: Setting[Any] = Setting("released", "last_good", "", _as_is)
FRONT_AGENT: Setting[Any] = Setting("front", "agent", "", _as_is)
FRONT_RESULT_TURN_AGENTS: Setting[Any] = Setting("front", "result_turn_agents", [], _as_is)
FRONT_RESULT_TURN_HOURS: Setting[Any] = Setting("front", "result_turn_hours", 24, _as_is)
FRONT_RESULT_TURN_CAP: Setting[Any] = Setting("front", "result_turn_cap_per_hour", 6, _as_is)
FRONT_TURN_SENDERS: Setting[Any] = Setting("front", "turn_senders", [], _as_is)
FRONT_TURN_SENDER_CAP: Setting[Any] = Setting("front", "turn_sender_cap_per_hour", 6, _as_is)
FRONT_TO_BACKGROUND_SENDERS: Setting[Any] = Setting("front", "to_background_senders", [], _as_is)
FRONT_REQUEST_STAND_IN_PAGE: Setting[Any] = Setting("front", "request_stand_in_page", "", _as_is)
FRONT_REQUEST_ITEM_SENDERS: Setting[Any] = Setting("front", "request_item_senders", [], _as_is)
WEB_PATH_PREFIX: Setting[Any] = Setting("web", "path_prefix", "", _as_is)
WEB_LEGACY_REDIRECTS = Setting("web", "legacy_redirects", True, _switch)
WEB_CLIENT_API_UNDER_NAME = Setting("web", "client_api_under_name", False, _true)
WEB_PAGE_TOKEN: Setting[Any] = Setting("web", "page_token", "", _as_is)
PAGES_DIRS: Setting[Any] = Setting("pages", "dirs", ["projects"], _as_is)
PAGES_FLAVOR: Setting[Any] = Setting("pages", "flavor", "plain", _as_is)
PAGES_TEMPLATE_PAGE: Setting[Any] = Setting("pages", "template_page", "", _as_is)
PAGES_RULES_LINE: Setting[Any] = Setting("pages", "rules_line", "", _as_is)
PAGES_TIMELINE_SOURCE: Setting[Any] = Setting("pages", "timeline_source", "stackshot", _as_is)
PAGES_COPY_PROJECT_LINES = Setting("pages", "copy_project_lines", True, _not_false)
PAGES_MIRROR_SOURCE: Setting[Any] = Setting("pages", "mirror_source", "", _as_is)
PAGES_MIRROR_CHECKOUT: Setting[Any] = Setting("pages", "mirror_checkout", "", _as_is)
PAGES_MIRROR_BRANCH: Setting[Any] = Setting("pages", "mirror_branch", "main", _as_is)
SETTINGS: tuple[Setting[Any], ...] = (RUNNER_PROCESS, WAIT_GUARD_ENABLED, WAIT_GUARD_MAX_CALLS, WAIT_GUARD_TIMEOUT, WAIT_GUARD_MODEL, *FRESHNESS,
                                      STEPS_OWNER_SHELL, STEPS_BASH_HOST, STEPS_SHELL_NAME, STEPS_SHELL_URL, REGISTRY_AUDIT_SEND, REGISTRY_KEEPER_DEBTS,
                                      BOARD_CHECK_MODE, ITEMS_API_OWNER_MOVER_KIND,
                                      LADDER_ENABLED, LADDER_LOOK_MINUTES, ANSWER_TIMELINE_ENABLED, ANSWER_TIMELINE_SECOND_BRAIN, PRESENCE_MINUTES, LOCKS_CROSS_PROCESS,
                                      ASK_LEAVES, ASK_REFUSE_AFTER, ASK_REFUSE_LINK_PREFIXES, BACKGROUND_AGENT_ENABLED, BACKGROUND_AGENT_MAX_OPEN, BACKGROUND_AGENT_COOLDOWN_MINUTES,
                                      GREEN_PR_REPOS, GREEN_PR_MINUTES, WAITING_CAP_DAYS, WAITING_CAP_NEEDS_OWNER, WAITING_BASIS_WEEKDAY, WAITING_DATED_MIN_HOURS,
                                      AUTOSPAWN_ENABLED, AUTOSPAWN_IDLE_MINUTES, AUTOSPAWN_BUSY_OVER, AUTOSPAWN_PER_PROJECT, AUTOSPAWN_TOTAL, AUTOSPAWN_PER_PASS, AUTOSPAWN_SALA,
                                      AUTOSPAWN_ESCALATE_PROJECT, AUTOSPAWN_SALA_TIMEOUT, JOB_ALERT_PROJECTS, JOB_ALERT_INTERVALS, JOB_ALERT_FALLBACK_PROJECT, JOB_ALERT_GRACE_MINUTES,
                                      SAID_TRANSCRIPTS, SAID_INJECTED_MARKER, SAID_INJECTED_PREFIXES, SAID_INJECTED_PHRASES, TERMINAL_FALLBACK_PROJECT, CANVAS_IMPORT, CANVAS_WRITE,
                                      FOR_YOU_SLACK_COMMAND, SLACK_POST_AGENT, SLACK_POST_CHANNELS, SLACK_POST_TOKEN_FILE, STEP_PROOF_LIVE, CHECK_GITHUB_MINUTES,
                                      STALE_WAITS_MODE, STALE_WAITS_KEEPER, STALE_WAITS_NEVER_CLOSE, STALE_WAITS_MAX_CALLS, STALE_WAITS_MODEL, ANCHORS_OFFERS,
                                      CALLER_KEYS_ITEM_PROJECT, GLOSSARY_TERMS, IDLE_PARK_DAYS, REGISTRY_SNAPSHOT_MAX_AGE, MACHINES_PANEL_LATEST_LOOKUPS, MACHINES_PANEL_PACKAGES,
                                      PORTAL_ACCOUNT_ID, PORTAL_SERVER_ID, PORTAL_TOKEN_FILE, PORTAL_CATALOG_FILE, PORTAL_CATALOG_COMMIT, CLOSE_REASON_MAX,
                                      INVITES_ADMINS, INVITES_MCP_URL, ANDROID_PACKAGE_NAME, ANDROID_FINGERPRINTS,
                                      HEALTH_MODE, HEALTH_JUDGE, HEALTH_PROGRESS, HEALTH_UNANSWERED, HEALTH_RAISE_AFTER, HEALTH_CALLS, HEALTH_MINUTES, HEALTH_CALLS_PER_DAY,
                                      HEALTH_RAISES_PER_DAY, HEALTH_LANE, HEALTH_MODEL, HEALTH_SKIP_TEST_ITEMS, AGENT_STATE_SHARED_PATH, UI_LOCALE_DIR, UI_DRIVE_SCHEME,
                                      JOB_GAP_REPOS, VM_GITHUB_MACHINE, VM_GITHUB_APP_DIR, VM_GITHUB_WRITE, VM_GITHUB_READ, VM_GITHUB_SESSIONS, VM_GITHUB_TOKEN_MACHINES, VM_GITHUB_GROUP,
                                      VM_GITHUB_DELIVERY, VM_JOBS_MODEL, VM_JOBS_SALA, VM_JOBS_MACHINE, VM_JOBS_ADDRESSES,
                                      REVIEW_VERDICTS_KEY, REVIEW_VERDICTS_REPOS, REVIEW_VERDICTS_ALERT_TO,
                                      CROSSING_REPORT_ENABLED, CROSSING_REPORT_TO, CROSSING_REPORT_SENDER,
                                      REFUSAL_REPORT_ENABLED, REFUSAL_REPORT_TO, REFUSAL_REPORT_TOP, REFUSAL_REPORT_SENDER,
                                      RULEBOOK_ENABLED, RULEBOOK_FILES, RULEBOOK_KEEPER, RULEBOOK_TERMS, RULEBOOK_SERVER, RULEBOOK_SALA, RULEBOOK_HELP_VERBS, RULEBOOK_SENDER, RULEBOOK_SALA_LIB, RULEBOOK_SALA_KEEPER,
                                      STANDBY_EXTRA_DIRS, STANDBY_PUSH_TO, STANDBY_PUSH_KEY, STANDBY_PUSH_KNOWN_HOSTS, STANDBY_PUSH_TIMEOUT,
                                      PAGE_RULE_GRACE_MINUTES, PAGE_RULE_SLACK_SECONDS, PAGE_GATE_KEEPER_CURRENCY,
                                      SCOPE_ORDER, SCOPE_DEFAULT, SCOPE_ORGS, SCOPE_RETIRED_STATUSES, SCOPE_BY_PREFIX, SCOPE_BY_TAG,
                                      AUDIT_ENABLED_SETTING, AUDIT_AGENT_SETTING, AUDIT_PROJECT_SETTING, AUDIT_AT_SETTING, AUDIT_MODE_SETTING, AUDIT_MAX_CALLS_SETTING,
                                      AUDIT_MAX_MINUTES_SETTING, AUDIT_THRESHOLD_SETTING, AUDIT_FRONT_STEP_MOVE_HOURS_SETTING, AUDIT_REMIND_HOURS_SETTING, AUDIT_WAIT_END_SETTING, AUDIT_WAIT_END_SETTLE_MINUTES_SETTING,
                                      AUDIT_HOURLY_LINE_SETTING, AUDIT_HAND_IDLE_SETTING, AUDIT_MOVER_TELL_SETTING, AUDIT_BUSY_TELL_SETTING, AUDIT_BUSY_TELL_HOURS_SETTING, AUDIT_BALANCE_SETTING,
                                      AUDIT_BALANCE_MINUTES_SETTING, AUDIT_ORPHAN_HANDOVER_SETTING, AUDIT_BUILDER_SETTING, AUDIT_STALE_FEED_PROJECT_SETTING, AUDIT_MAIN_SETTING, AUDIT_SUMMARY_TO_SETTING,
                                      AUDIT_MODEL_SETTING, AUDIT_LANE_SETTING, AUDIT_PATTERN_REVIEW_SETTING,
                                      CATCH_REPORT_ENABLED, CATCH_REPORT_TO, CATCH_REPORT_TOP, CATCH_REPORT_SENDER,
                                      REGISTRY_DB_HOST, REGISTRY_DB_PASSWORD_FILE, REGISTRY_DB_PORT, REGISTRY_DB_NAME, REGISTRY_DB_USER, REGISTRY_DB_CONNECT_TIMEOUT, REGISTRY_DB_CACHE,
                                      RELEASED_REPOS, RELEASED_LAST_GOOD, FRONT_AGENT, FRONT_RESULT_TURN_AGENTS,
                                      FRONT_RESULT_TURN_HOURS, FRONT_RESULT_TURN_CAP, FRONT_TURN_SENDERS, FRONT_TURN_SENDER_CAP, FRONT_TO_BACKGROUND_SENDERS, FRONT_REQUEST_STAND_IN_PAGE,
                                      FRONT_REQUEST_ITEM_SENDERS, WEB_PATH_PREFIX, WEB_LEGACY_REDIRECTS, WEB_CLIENT_API_UNDER_NAME, WEB_PAGE_TOKEN, PAGES_DIRS, PAGES_FLAVOR, PAGES_TEMPLATE_PAGE,
                                      PAGES_RULES_LINE, PAGES_TIMELINE_SOURCE, PAGES_COPY_PROJECT_LINES, PAGES_MIRROR_SOURCE, PAGES_MIRROR_CHECKOUT, PAGES_MIRROR_BRANCH)
RETIRED_KEYS = (("runner", "enabled"),       # in a declared table, no longer read: told so by a note of its own,
                ("idle", "hours"), ("idle", "stuck_to"), ("machines_panel", "ssh_hosts"),
                ("ladder", "main_hours"), ("ladder", "silence"),
                ("waiting", "default_days"), ("waiting", "agent_hours"),
                ("ui", "answer_frame_origins"), ("front", "back"), ("front", "idle_peers_to_background"),       # or left unsaid, as before the table was declared
                ("page_rule", "mode"), ("page_gate", "mode"), ("page_gate", "block_after"), ("page_gate", "steward_currency"),
                ("registry_database", "read_from_database"), ("registry_database", "write_to_database"))


def runner_process_is_default() -> bool:
    """True when [runner] process is not set (missing, empty or blank): the default, "unit", applies. A value that is set always wins, a misspelt one included (it reads as "inline", see `runner_process`)."""
    return not _text(RUNNER_PROCESS.raw(), "")


def runner_process() -> str:
    """[runner] process: where the minute set's runner runs. "unit" (the default, when the setting is not set) = the server starts no runner and the separate process `stackshot minute` runs it (stackshot-minute.service,
    which `./install.sh units` installs and `deploy.sh` restarts). "inline" = a thread of the server, started by `server._start_background`: the choice for a host with no minute unit. A value that is set and is neither
    reads as "inline" (`notes` says so): a misspelt value never leaves a box with no runner. Restart-only (RESTART_ONLY): a reload keeps the running value in CFG, so a process reads it once, at its start."""
    return RUNNER_PROCESS.value()


WAIT_GUARD_REASON_MIN = 15        # characters a wait_reason needs


def wait_guard_on() -> bool:
    """[wait_guard] enabled (default true): the check on a wait a session sets on its own item (self_wait.py). false = no refusal for a missing reason and no model call. Live."""
    return WAIT_GUARD_ENABLED.value()


def wait_guard_max_calls() -> int:
    """[wait_guard] max_calls: the most model calls in any rolling hour; a write past it goes through unjudged and is logged. Default 30; 0 = no call (the missing-reason refusal still applies)."""
    return WAIT_GUARD_MAX_CALLS.value()


def wait_guard_timeout() -> float:
    """[wait_guard] timeout_seconds: how long one call may take before the write goes through unjudged. Default 30; below 1 reads as the default."""
    return WAIT_GUARD_TIMEOUT.value()


def wait_guard_model() -> str:
    """[wait_guard] model: the model of the call; "" (the default) = the [router] model."""
    return WAIT_GUARD_MODEL.value()


def freshness_days() -> dict[str, float]:
    """[freshness] call_days · agent_days · external_days: how long an active open item may go unconfirmed in its lane
    (your call · on agent · on others) before it reads stale. Defaults 1, 1 and 3; a value that is not a positive
    number keeps its default."""
    return {s.key: s.value() for s in FRESHNESS}


def fleet_dir() -> Path:
    """Where every reader finds <letter>/{machine,sessions}.json: the view the server materialises from its own clients
    (clients.py, <state>/clients/fleet); STACKSHOT_FLEET_DIR points the readers elsewhere (tests)."""
    if os.environ.get("STACKSHOT_FLEET_DIR"):
        return Path(os.environ["STACKSHOT_FLEET_DIR"])
    return state("clients", "fleet")


def fleet_tool() -> str:
    """[fleet] tool_name: the name the prose gives the fleet tool that relaunches panes and keeps the session view ("the board
    shows … (<name> runs it)", "open this session in <name>"). "" (the default) = "the fleet tool": stackshot names no tool of
    its own and runs with none installed."""
    return str(get("fleet", "tool_name") or "").strip()


def _members():
    """The one reader of who the members are (members.py), imported at call time: it reads this module."""
    from stackshot.core import members
    return members


def owner() -> str:
    """How the prose names the person this board is for: [instance] owner, or the first of [[members]] ("the owner" when the config names nobody; notes() says so at the start)."""
    return _members().prose_name()


BOARD_KINDS = ("personal", "shared")


def kind_of(value: Any) -> str:
    """A board's kind from a `[board] kind` value: "personal" (one owner) or "shared" (several members). Anything else, a missing key and a bad value included, is "shared": a board
    that does not say it is one person's is never trusted with a person's own accounts."""
    v = str(value).strip().lower() if isinstance(value, str) else ""
    return v if v in BOARD_KINDS else "shared"


def board_kind(cfg: dict[str, Any] | None = None) -> str:
    """The kind of the board this config runs, the one every consumer reads: `[board] kind` through `kind_of`, except that a personal board with more than one member is shared (it is one
    person's board no longer, and a mailbox read for its first member must not reach the others). The members are read as they are now, so a members change at run time counts."""
    k = kind_of(get("board", "kind", default=None, cfg=cfg))
    if k == "personal" and len(_members().build(cfg) if cfg is not None else _members().members()) > 1:
        return "shared"
    return k


def kind_line(cfg: dict[str, Any] | None = None) -> str:
    """One plain sentence naming the board's kind and what it means for a person's own accounts, for the instructions text and the headers of the answers."""
    if board_kind(cfg) == "personal":
        return "Board kind: personal (one person). The agents that act for that person may read the person's own accounts (mailbox, Drive, Slack direct messages)."
    return "Board kind: shared. It never reads a person's own accounts (mailbox, Drive, Slack direct messages); a board with no kind counts as shared."


def address_alt() -> str:
    """On a board with no agents a member's name may be their email address (the members file's key): that alternative of a name pattern, ending in "|". "" on any other board, where a name holds no "@"."""
    return r"[^\W_][\w.+\-'%&=#!$~]*@[\w\-]+(?:\.[\w\-]+)+|" if get("board", "agents") is False else ""


def actor_name() -> str:
    """The (?P<name>...) group of the name that opens a step line, shared by every pattern that reads one."""
    return rf"(?P<name>{address_alt()}[^\W_][\w.\-]*(?: [\w.\-]+){{0,2}})"


def file_pages_line() -> str:
    """On a board with no agents (`[board] agents = false`), what a connected app is told about filing: the instructions text and the no-such-page refusal. "" on any other board."""
    if get("board", "agents") is not False:
        return ""
    pages = page_dirs()[0]
    return (f" This board has no agents: file an item on project={pages}/general unless it belongs to another page; a page that does not exist yet, {pages}/general included, is made first with the brain's put_page (slug {pages}/<name>). "
            "A create with no mover, needs or next is the member's own step.")


def personal_owner_ok(who: str) -> bool:
    """May a capability that reads a person's own accounts (mailbox, calendar, drive) act for `who`, the signed caller: personal board: its owner and its owner's agents; shared board: never.
    The board's agents act for its one member (they connect with the machine token, which stands for `[auth] portal_identity`, the owner by default), so the caller is the owner's identity; any
    other caller, and an empty one (sign-in off, a job with no caller), is refused."""
    if board_kind() != "personal" or not who:
        return False
    m = _members()
    p = m.person_of_email(who) or next((x for x in m.members() if x.declared and x.name == who), None)      # a front door signs the member's name when the member has no address
    return p is not None and p.declared and p.name == m.first().name


OWNER_KIND = "owner"          # the generic word for the owner's mover kind (the kind the code uses inside, and what [items_api] owner_mover_kind = "owner" emits)


def owner_mover_kind() -> str:
    """The `mover.kind` the items API emits for an item that is the owner's move: [items_api] owner_mover_kind. "legacy" (the default) is a legacy owner label that stays supported: the
    owner's first name in lower case ([instance] owner; "owner" when the instance names no one), the word a reader of the API may match exactly; "owner" is the generic word."""
    if ITEMS_API_OWNER_MOVER_KIND.value() == OWNER_KIND:
        return OWNER_KIND
    name = owner().lower()
    words = re.findall(r"[^\W_]+", name) if name != "the owner" else []      # the placeholder names no one
    return words[0] if words else OWNER_KIND


def owner_shell_mode() -> str:
    """Where the owner runs the commands of a board step ([steps] owner_shell): "powershell" (also written pwsh), "sala-shell" (also sala_shell, salashell), or "" for anything else (no place is asked for)."""
    return STEPS_OWNER_SHELL.value()


def _shell_mode_of(v: Any) -> str:
    v = str(v or "").strip().lower()
    return "powershell" if v in ("powershell", "pwsh") else "sala-shell" if v in ("sala-shell", "sala_shell", "salashell") else ""


def shell_url_ok(v: Any) -> bool:
    """Is `v` a page address a link may point at: an http(s) URL with a host (no user name or password in it, a port from 1 to 65535 when one is written), or a path that starts with one "/" (not "//", which names
    another host)? No space or control character in it."""
    from urllib.parse import urlsplit
    if not isinstance(v, str) or not v or re.search(r"[\s\x00-\x1f\x7f\\]", v):
        return False
    if v.startswith("/"):
        return not v.startswith("//")
    try:
        u = urlsplit(v)
    except ValueError:
        return False
    if u.scheme.lower() not in ("http", "https") or not u.netloc or not u.hostname or "@" in u.netloc:
        return False
    try:
        port = u.port
    except ValueError:
        return False
    return port is None or 1 <= port <= 65535


def shell_url() -> str:
    """[steps] shell_url: the page that opens the owner's shell, which a command's box links to as "Open shell"; "" when it is unset or is not an http(s) URL or a path starting with "/" (notes() says so)."""
    return STEPS_SHELL_URL.value()


def _shell_url_of(v: Any) -> str:
    v = v.strip() if isinstance(v, str) else ""
    return v if shell_url_ok(v) else ""


# frame_origin: the one check of an origin that may frame the answer frame (GET /items/<key>/answer-frame). The origins are a signed-in person's own list (web/uiprefs.py frame_origins,
# POST /prefs/frame-origins). An entry is written into a response header and
# into the frame's page as a postMessage target, so it is accepted only as exactly https://<host>[:<port>] with an ASCII host name or IPv4 address: no path (not even "/"),
# query, fragment, user name, wildcard, IPv6 literal, space or punctuation a header would read as more than one origin.
_FRAME_ORIGIN = re.compile(r"https://((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)(?::([1-9][0-9]{0,4}))?", re.I | re.A)


def frame_origin(v: Any) -> str:
    """The origin `v` names, written as a browser writes one (lower case, port 443 left out); "" when `v` is not exactly an https origin."""
    m = _FRAME_ORIGIN.fullmatch(v) if isinstance(v, str) else None
    if not m or len(m[1]) > 253 or (m[2] and int(m[2]) > 65535):
        return ""
    port = "" if m[2] in (None, "443") else ":" + m[2]
    return f"https://{m[1].lower()}{port}"


def path_prefix(cfg: dict[str, Any] | None = None) -> str:
    """The address prefix of this board's web pages, written "/<name>" ("" by default and when the value is refused: the pages are at the root address, as ever). The prefix is the board's one name: the one
    stored for it (core/behind_door_members.py own_address), and only for a board that has none, [web] path_prefix. A `[web] path_prefix` that differs from the stored name is not a second name: the stored
    one is used, and path_prefix_notes says so. The name must pass core/board_names.py (a lower-case slug that is no reserved word); a leading or trailing "/" is allowed and dropped."""
    from stackshot.core import behind_door_members as _bd
    v = _bd.own_address(cfg)
    if not v:
        v = WEB_PATH_PREFIX.raw(cfg)
    name = v.strip().strip("/") if isinstance(v, str) else ""
    if not name:
        return ""
    from stackshot.core import board_names as _bn      # at the call: board_names reads this module for the page directories
    return "" if _bn.valid(name) else "/" + name


def web_legacy_redirects() -> bool:
    """[web] legacy_redirects (default true): with a path prefix on, an old root page address (`/items/N`, `/closed` ...) answers a 302 to the same address under the prefix (web/legacy_redirect.py); false = the old
    address is a 404. Without a prefix it is not read. Read live, so turning the old addresses off is one value and a reload, not a release."""
    return WEB_LEGACY_REDIRECTS.value()


def web_client_api_under_name() -> bool:
    """[web] client_api_under_name (default false): with a path prefix on, the board's client API is served at /<name>/client/... too, each route behind the token check it has at the root (web/app.py
    BoardAddress). For a board whose own machines reach it at its name because the root /client goes to another board. Only the TOML boolean true opens it. Read live."""
    return WEB_CLIENT_API_UNDER_NAME.value()


def web_page_token() -> str:
    """[web] page_token (default ""): the name in this board's clients file of the one token a page on another server presents at the board's own name (web/member_reach.py `PAGE_TOKEN_ROUTES`,
    web/app.py BoardAddress). "" unless [web] client_api_under_name is true as well. Read live."""
    name = WEB_PAGE_TOKEN.value()
    return name.strip() if isinstance(name, str) and web_client_api_under_name() else ""


def vm_token_held(machine: str, cfg: dict[str, Any] | None = None) -> bool:
    """Whether the server holds `machine`'s token as a VM's board token on every call: [vm_github] names it and the board serves its client API at its own name. A call that came in by that name holds every
    token, whatever this says (service/member_scope.py `_board_only`)."""
    return (machine in VM_GITHUB_MACHINE.read(VM_GITHUB_MACHINE.raw(cfg), ())
            and WEB_CLIENT_API_UNDER_NAME.read(WEB_CLIENT_API_UNDER_NAME.raw(cfg), False))


def path_prefix_notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """notes()'s line for [web] path_prefix: a value that is refused, so the board stays at its root address, and a value that is a second name beside the board's stored one."""
    v = WEB_PATH_PREFIX.raw(cfg)
    if v is None or v == "":
        return []
    from stackshot.core import behind_door_members as _bd
    stored = _bd.own_address(cfg)
    if stored and isinstance(v, str) and v.strip().strip("/") != stored:
        return [f"[web] path_prefix ({repr(v)[:60]}) is a second name: this board's name is {stored!r}, which is used; remove the key"]
    if path_prefix(cfg):
        return []
    from stackshot.core import board_names as _bn
    why = _bn.valid(v.strip().strip("/")) if isinstance(v, str) else f"it is text, not {type(v).__name__}"
    return [f"[web] path_prefix ({repr(v)[:60]}) is refused, so the pages stay at the root address: {why}"]


def first_aliases() -> list[str]:
    """The other names a session may open a line of next with for the owner's step (the owner's initials, a name in another language): the first member's aliases; [] by default.
    The name `you` is always one (a line `you: …` is the owner's) and is not listed here."""
    return list(_members().first().aliases)


def owner_names() -> list[str]:
    """The owner's name and every alias, the name first; with no owner named, only the aliases."""
    return _members().names()


def owner_openers() -> list[str]:
    """What a line of next may open with, as the tool text lists it: the aliases with `you` after the first one (`<alias>`, `you`, `<alias>`), or just `you` when none is set."""
    al = first_aliases()
    return al[:1] + ["you"] + al[1:]


# ---------------------------------------------------------------------------------------------------------------- [keywords]: the words of another language
# The matchers that read free text (a step, a notice, an owner's answer) ship with English words only. A language the instance writes in adds its own words under
# [keywords.<feature>] in stackshot.toml; each list ADDS to the English defaults, and a missing section or key is an empty list (the English behavior, exactly).
# A "words" key holds literal words or phrases (matched as written, case-insensitive for scripts that have case; a space inside a phrase stands for any run of white
# space); a "patterns" key holds regular expressions (Python `re` syntax, matched case-insensitively), for a construct that words alone cannot spell.
# KEYWORDS is the one list of the keys: the example file and the docs/configuration*.md pages document each, and notes() names a key that is not here or a value that is not a list of strings.
KEYWORDS: dict[str, dict[str, tuple[str, str]]] = {
    "step_commands": {
        "shell_names": ("words", "other-language names of a shell (the English ones are PowerShell, pwsh, WSL, terminal, shell, console): a text that names one asks the owner to run something there"),
        "windows_words": ("words", "other-language names of Windows or PowerShell: a command with one of them says where it runs"),
        "run_commands": ("words", "other-language imperative phrases that ask the owner to run, type or paste something (run it, type it, paste it)"),
        "after_command": ("words", "words that right after a command's closing backtick make it a command for the owner to run (the verb that follows its object; a particle may be part of the phrase)"),
        "subject_markers": ("words", "the particles that mark a subject right before a backticked command: a session named as the subject runs it, not the owner"),
        "pointer_patterns": ("patterns", "other-language regular expressions for a step that points elsewhere (\"see the description\", \"see below\")"),
        "pane_cues": ("words", "other-language run cues that may stand before a pane-form `! command` (the English ones are type, run, enter, execute, paste)"),
    },
    "router": {
        "decision": ("words", "other-language words for a decision: a notice with one needs the owner (weak signal)"),
        "urgent": ("words", "other-language words for urgent: a notice with one passes the quiet hours"),
    },
    "model_guards": {
        "wait_words": ("words", "other-language words that say an item waits (waiting, wait for): a next line with one reads as a wait"),
        "overnight_words": ("words", "other-language words for overnight: a doing item whose next line says so reads as a wait"),
        "defer_after_id": ("words", "other-language phrases that follow a board id and defer on it (closes, is done, after, until, before)"),
    },
    "dates": {
        "month_suffix": ("words", "the word written right after a month number in a month-and-day date (\"<month number> <this word> <day number> <day_suffix word>\")"),
        "day_suffix": ("words", "the word written right after a day-of-month number (and after a number of days)"),
        "week_suffix": ("words", "the word written right after a number of weeks"),
        "later_words": ("words", "the words after a number of days or weeks that mean \"from now\""),
        "weekday_suffix": ("words", "the word ending that makes a weekday name (a word that ends with it names a weekday)"),
        "hour_suffix": ("words", "the word written right after an hour number (the o'clock of \"1 o'clock\")"),
        "tomorrow": ("words", "other-language words for tomorrow"),
        "day_after_tomorrow": ("words", "other-language words for the day after tomorrow"),
        "next_week": ("words", "other-language words for next week"),
        "next_month": ("words", "other-language words for next month"),
    },
    "pages": {
        "board_label": ("words", "other-language words for the Board label of a turn's closing board line"),
        "no_change": ("words", "other-language words for 'no change' in that line"),
    },
    "rebullet": {
        "pronouns": ("words", "other-language pronouns a rewrite must not resolve into a name (matched as whole words)"),
        "negations": ("words", "other-language negation words or endings a rewrite must not lose (matched anywhere in a word)"),
        "negation_words": ("words", "other-language negation words matched only as whole words"),
    },
    "reports": {
        "ask_words": ("words", "other-language words that make a report an ask (needs, please review, decide, approve)"),
    },
    "draft": {
        "stems": ("words", "other-language words that say a step posts, sends or pastes a text (matched anywhere in the step)"),
        "stem_patterns": ("patterns", "regular expressions for such words that need a condition after them (found anywhere in the step)"),
        "standalone_stems": ("words", "such words that count only as a whole word, with at most one particle after them"),
        "particles": ("words", "the particles that may follow a standalone stem"),
        "ignore_phrases": ("words", "phrases that contain a stem but are not about posting a text (a screen share)"),
    },
    "waiting": {
        "park_words": ("words", "other-language words for park, postpone or hold: the owner's answer with one parks the item"),
    },
    "ask_options": {
        "particles": ("words", "the suffixes that may follow the last word of an option's label in a Recommend sentence (a language that glues them on): the label still counts as named"),
        "refusals": ("words", "other-language words or phrases that say 'not this option' right before a label, letter or place (the English ones are not, no, avoid, never, skip, except, don't, instead of, rather than): the option after one is turned away"),
        "refusals_after": ("words", "other-language words that say 'not this option' right after a label (a language that puts the refusing word after it): the option right before one is turned away"),
        "yes_no_words": ("words", "other-language words for yes, no, approve, decline, go and hold: a decision with no options is accepted only when its Recommend part opens with one of these or an English one; a `particles` suffix may follow"),
    },
    "server": {
        "command_cues": ("words", "other-language words that say an item waits on the owner running or pasting a command"),
        "open_cues": ("words", "other-language words that ask the person a step is for to open, check or test something (a step for him that asks it with no link in it draws a note)"),
        "back_refs": ("words", "other-language words that point back at a link elsewhere (the link above, a message sent earlier): with an open cue and no link in the step, a note says to put the link in the step"),
    },
}


def keywords(feature: str, key: str, cfg: dict[str, Any] | None = None) -> tuple[str, ...]:
    """[keywords.<feature>] <key>: the extra words or patterns of that key, in file order, trimmed, without blanks and repeats. A missing section, a missing key and a value that is not a list of strings
    (a bare string counts as a one-item list) are () : the English behavior. Read where it is used, so a reload is seen at once."""
    v = get("keywords", feature, key, cfg=cfg)
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, (list, tuple)):
        return ()
    out: list[str] = []
    for x in v:
        if isinstance(x, str) and x.strip() and x.strip() not in out:
            out.append(x.strip())
    return tuple(out)


def _kw_one(word: str, kind: str, ws: str) -> str | None:
    if kind == "patterns":
        try:
            re.compile(word)
        except re.error:
            return None
        return "(?:" + word + ")"
    return ws.join(re.escape(p) for p in word.split())


def kw_alt(feature: str, key: str, ws: str = r"\s*") -> str:
    """The configured words of a key as one regex alternation (longest first; a space inside a phrase becomes `ws`), "" when the key is empty. A pattern that does not compile is left out."""
    kind = KEYWORDS.get(feature, {}).get(key, ("words", ""))[0]
    parts = [p for p in (_kw_one(w, kind, ws) for w in sorted(keywords(feature, key), key=len, reverse=True)) if p]
    return "|".join(parts)


def kw_or(feature: str, key: str, ws: str = r"\s*") -> str:
    """`|` + the alternation of a key, or "" when it is empty: appended to an English alternation, so an empty key leaves the pattern as it was."""
    a = kw_alt(feature, key, ws)
    return "|" + a if a else ""


def kw_pipe(alt: str) -> str:
    """`|` + an alternation, or "" when it is empty (a key with no words leaves the pattern it is appended to as it was)."""
    return "|" + alt if alt else ""


_NEVER = r"(?!x)x"      # a pattern nothing matches: a key with no words


_KW_RX: dict[tuple, Any] = {}


def kw_rx(name: str, build, specs: tuple[tuple[str, str], ...], flags: int = 0):
    """re.compile(build(*alts), flags), where alts[i] is kw_alt(*specs[i]) for each (feature, key) of specs; compiled once per set of words (a reload that changes a list builds a new one).
    `name` tells the patterns of different callers apart."""
    alts = tuple(kw_alt(f, k) for f, k in specs)
    key = (name, flags, alts)
    if key not in _KW_RX:
        _KW_RX[key] = re.compile(build(*alts), flags)
    return _KW_RX[key]


GMAIL_LABEL = re.compile(r"[A-Za-z0-9._-]+$")       # a mailbox name a Gmail anchor can scope itself to ([anchor_hub] gmail_names): no space, "@", "," or ":"
GMAIL_ADDR = re.compile(r"[^@\s,:]+@[^@\s,:]+$")


def gmail_names_notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """notes() lines for [anchor_hub] gmail_names ({ work = "user@example.com" }): an entry the Gmail reader skips without a word is said here, at
    the start and on a reload (the key itself is read when the Google receiver starts): an address that is no email address, a name with a
    space, "@", "," or ":" (or none), two names that differ only in case (a scope matches the exact spelling first, then any case, and another case of the two is the one that sorts first), and two names
    for one address (the last one wins)."""
    gn = get("anchor_hub", "gmail_names", cfg=cfg)
    if gn is None or gn == {}:
        return []
    if not isinstance(gn, dict):
        return ["[anchor_hub] gmail_names is not a table, so no mailbox has a name: write gmail_names = { work = \"user@example.com\" }"]
    out: list[str] = []
    names: dict[str, str] = {}
    addrs: dict[str, str] = {}
    for k, v in gn.items():
        name, addr = str(k).strip(), str(v).strip()
        if not GMAIL_LABEL.match(name):
            out.append(f"[anchor_hub] gmail_names name {name!r} is skipped: a mailbox name is letters, digits, \".\", \"_\" and \"-\" only (no space or \"@\")")
            continue
        if not GMAIL_ADDR.match(addr):
            out.append(f"[anchor_hub] gmail_names {name} = {addr!r} is skipped: the value is the mailbox's email address, user@example.com")
            continue
        if name.lower() in names:
            first, second = sorted((names[name.lower()], name))
            out.append(f"[anchor_hub] gmail_names names {first!r} and {second!r} differ only in case: a scope that spells one exactly reads that mailbox, any other case of them reads {first!r}; give each mailbox a name that differs by more than case")
        if addr.lower() in addrs:
            out.append(f"[anchor_hub] gmail_names gives {addr!r} two names, {addrs[addr.lower()]!r} and {name!r}: the last one wins, give each mailbox one name")
        names[name.lower()] = name
        addrs[addr.lower()] = name
    return out


def keyword_notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """notes() lines for [keywords]: a section or key this version does not read, a value that is not a list of strings, a pattern that does not compile."""
    kw = get("keywords", cfg=cfg)
    if kw is None:
        return []
    if not isinstance(kw, dict):
        return ["[keywords] is not a table, so no extra words are used: write each list under [keywords.<feature>] (the example config shows them)"]
    out: list[str] = []
    for feat, sec in kw.items():
        known = KEYWORDS.get(feat)
        if known is None:
            out.append(f"[keywords.{feat}] is not read by this version, so its words are unused: the features are {', '.join(sorted(KEYWORDS))}")
            continue
        if not isinstance(sec, dict):
            out.append(f"[keywords.{feat}] is not a table, so its words are unused: write the lists under it")
            continue
        for key, val in sec.items():
            if key not in known:
                out.append(f"[keywords.{feat}] {key} is not read by this version, so it is unused: the keys are {', '.join(sorted(known))}")
                continue
            vals = [val] if isinstance(val, str) else val
            if not isinstance(vals, (list, tuple)) or not all(isinstance(x, str) for x in vals):
                out.append(f"[keywords.{feat}] {key} is not a list of strings, so no extra words are used: write {key} = [\"word\", \"another\"]")
                continue
            if known[key][0] == "patterns":
                for p in vals:
                    try:
                        re.compile(p)
                    except re.error as e:
                        out.append(f"[keywords.{feat}] {key}: the pattern {p!r} does not compile ({e}), so it is left out")
    return out


def recycle_when_idle() -> list[str]:
    """[fleet] recycle_when_idle: the command, as words, that asks the fleet tool for a pane recycle once the box is idle; the
    reason is appended as its last argument. Sessions are told to run it when no item covers a change (the recycle gate and
    recycle-due), and release.sh runs it on a recycle (picked from the PR's files, or --recycle) when no item was flagged. "" (the default) = no such command: nothing
    is run and no session is told to run one."""
    import shlex
    try:
        return shlex.split(str(get("fleet", "recycle_when_idle") or ""))
    except ValueError:
        return []


def notice_cmd() -> list[str]:
    """[fleet] notice_cmd: the command, as words, that tells the running sessions about a change they should know but need not
    reload (a rule, a tool's wording). release.sh runs it after a green deploy whose session pick is a notice, one argument
    appended, "<title> — <summary>" (newlines and tabs as spaces, cut to 400 characters). "" (the default) = no such command: the release logs that none is
    set and goes on."""
    import shlex
    try:
        return shlex.split(str(get("fleet", "notice_cmd") or ""))
    except ValueError:
        return []


_REPO_NAME = re.compile(r"[\w.-]+/[\w.-]+")


def moved_repos() -> dict[str, str]:
    """[github.moved]: the repositories transferred to another owner, old "owner/repo" → new "owner/repo", both lower-cased. Empty (the
    default) = nothing moved. An entry whose key or value is not in owner/repo form, is not text, or maps a name to itself is ignored, and
    so is a table that is not a table, so a malformed table changes nothing. Every entry on a cycle (a → b with b → a, or a longer one) is dropped too: such a pair has no current name. Read at each call (CFG is swapped whole on a reload), so
    adding the entries on the day of a transfer needs a config reload (SIGHUP), not a restart."""
    m = get("github", "moved")
    out: dict[str, str] = {}
    for k, v in (m.items() if isinstance(m, dict) else ()):
        if not isinstance(k, str) or not isinstance(v, str):
            continue
        a, b = k.strip().lower(), v.strip().lower()
        if a != b and _REPO_NAME.fullmatch(a) and _REPO_NAME.fullmatch(b):
            out[a] = b
    loops: set[str] = set()                         # a → b and b → a, or any longer cycle: no repository has "moved" to where it came from, so every entry on one is dropped
    for start in out:
        path, r = [], start
        while r in out and r not in path:
            path.append(r); r = out[r]
        if r in path: loops.update(path[path.index(r):])
    return {k: v for k, v in out.items() if k not in loops}


def canon_repo(name: Any) -> str:
    """A repository name through [github.moved]: "owner/repo" (any case) → its current name, lower-cased; a name not in the table is only
    lower-cased and stripped, and what is not owner/repo is returned that way unchanged. Chains are followed (a → b → c gives c), so an
    old and a new name of one repository compare equal (moved_repos leaves no cycle, the seen set is only a guard). Every comparison of two repository names goes through this on both sides;
    stored names are never rewritten."""
    r = str(name or "").strip().lower()
    moved = moved_repos()
    seen = {r}
    while r in moved and moved[r] not in seen:      # the seen set ends a loop (a → b → a) after one hop
        r = moved[r]
        seen.add(r)
    return r


@dataclass(frozen=True)
class RemoteCheckout:
    """A [released.repos] checkout that is on another machine, read over ssh (released_live.git): `ssh` is the entry's host as written (a name ssh takes, or a role word "host:<role>", looked up each time git
    runs), `path` the checkout there, absolute or "~/..." (the home folder over there)."""
    ssh: str
    path: str


def ssh_target(value: str) -> str:
    """`value` (a host name, or a role word looked up now) as the one word ssh takes as a host, for the read of another repository's live checkout; "" when there is none. Unlike host(), a role whose lookup
    does not answer gives none, whatever it answered before: the role may have moved, and the checkout it left is not the live one. An answer is trusted for [hosts] cache_seconds, as everywhere."""
    h = str(host(value))      # for a role word: runs the lookup when one is due
    role = _host_role(value)
    if role is not None:
        sec = CFG.get("hosts") if isinstance(CFG, dict) else None
        key = (str((sec if isinstance(sec, dict) else {}).get("lookup")), role)
        with _HOST_LOCK:
            good = None if key in _HOST_FAILED else _HOST_GOOD.get(key)      # with the latest lookup failed, what host() gave is an old answer
        h = good[0] if good else ""
    return h if _HOST_NAME.fullmatch(h) else ""


def _released_checkout(v: Any) -> "Path | RemoteCheckout | None":
    """One [released.repos] value → where its checkout is, or None for a value that is ignored. With `ssh` present the checkout is another machine's and is never looked for here instead, so a bad `ssh`
    drops the whole entry, and so does any other key (a misspelled `ssh` would read the path on this machine)."""
    co = v.get("checkout") if isinstance(v, dict) and not set(v) - {"checkout", "ssh"} else None
    co = co.strip() if isinstance(co, str) else ""
    if not co:
        return None
    if "ssh" not in v:
        local = os.path.expanduser(co)
        return Path(local) if os.path.isabs(local) else None
    h = v["ssh"].strip() if isinstance(v["ssh"], str) else ""
    if not (_HOST_NAME.fullmatch(h) or _host_role(h)) or not co.startswith(("/", "~/")):
        return None
    return RemoteCheckout(h, co)


def released_repos() -> "dict[str, Path | RemoteCheckout]":
    """[released.repos]: the other repositories whose pull requests count as released here, "owner/repo" (lower-cased, through [github.moved]) → the checkout that holds their live copy: a Path on this
    machine (`"owner/repo" = { checkout = "/abs/path" }`; ~ expanded, absolute), or a RemoteCheckout for one on another machine (`{ checkout = "/abs/path", ssh = "host" }`). A pull request of such a
    repository is live when its merge commit is an ancestor of that checkout's HEAD. Absent (no defaults are merged) = none: only this repository's pull requests are released. An entry whose key is not
    owner/repo or whose value is neither of those forms (one with any other key included) is ignored, and so is a table that is not a table (released_notes says so). Read at each call: a reload applies it."""
    t = RELEASED_REPOS.raw()
    out: "dict[str, Path | RemoteCheckout]" = {}
    for k, v in (t.items() if isinstance(t, dict) else ()):
        co = _released_checkout(v)
        a = str(k).strip().lower()
        if isinstance(k, str) and _REPO_NAME.fullmatch(a) and co is not None:
            out[canon_repo(a)] = co
    return out


def released_notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """Lines for the entries of [released.repos] that are ignored (see released_repos): said at the start and on a reload, since an ignored entry leaves its repository refused without a word."""
    t = RELEASED_REPOS.raw(cfg)
    if t is None:
        return []
    if not isinstance(t, dict):
        return ["[released.repos] is not a table, so no other repository's pull requests are read as released: write each as \"owner/repo\" = { checkout = \"/abs/path\" }"]
    out = []
    for k, v in t.items():
        if not (_REPO_NAME.fullmatch(str(k).strip().lower()) and _released_checkout(v) is not None):
            out.append(f"[released.repos] {k!r} is ignored: it needs the form \"owner/repo\" = {{ checkout = \"/absolute/path\" }}; a checkout on another machine adds ssh = \"<host>\" (its path may then start with ~/); no other key is read")
    return out


def canon_name(name: Any) -> str:
    """canon_repo for a name that [github.moved] knows (an old or a current name of a transferred repository), the name exactly as given
    for any other: a stored id keeps its case, and an empty table changes nothing. For code that builds a key from a stored name."""
    r = str(name or "").strip().lower()
    moved = moved_repos()
    return canon_repo(r) if r in moved or r in moved.values() else str(name or "")


def repo_aliases(name: Any) -> set[str]:
    """Every name [github.moved] gives the repository `name` is (it, its current name and each earlier one), lower-cased. For the matching of an
    "owner/*" entry, which has to see the owner a repository used to have."""
    c = canon_repo(name)
    out = {c, str(name or "").strip().lower()}
    out.update(k for k in moved_repos() if canon_repo(k) == c)
    return out


# [units] scope and the four [client] mode keys: one value each is left, the others were
# removed. A file that still carries a key at that value loads as before (the line can go; doctor lists it); any other value
# stops every reader of this module with the line below, never a silent remap: a system-scope instance is never installed
# over with user units, and no box runs a mode the code no longer has. What the removed modes did is described in the last release
# that had them (its stackshot.example.toml, [units] and [client]), which this repository does not keep.
REMOVED = {
    ("units", "scope"): ("user", "the units are user units, systemctl --user; an instance still installed under /etc/systemd/system moves first: "
                                 "https://github.com/howardpark-ai/stackshot/blob/main/INSTALL.md#an-instance-installed-in-the-system-scope"),
    ("client", "reads"): ("api", "a machine that is not the server box reads the page registry and page times through the server's client API"),
    ("client", "sessions"): ("client", "the server learns its sessions and machines from its own clients, the pullers and the hooks"),
    ("client", "delivery"): ("inbox", "a line for a pane on another machine waits in the server's inbox for that machine's puller"),
    ("client", "liveness"): ("puller", "a machine is online while its puller checks in, within online_minutes"),
}


def refused(cfg: dict[str, Any] | None = None) -> list[str]:
    """One line per key of REMOVED whose value in the file (or in `cfg`) is not the one left, and per fault of the [[members]] table (members.problems); [] when the file is fine."""
    out = []
    for (sec, key), (keep, what) in REMOVED.items():
        v = get(sec, key, cfg=cfg)
        if v is None or str(v).strip().lower() == keep:
            continue
        out.append(f'[{sec}] {key} = "{v}" in {PATH}: removed; "{keep}" is the one value left ({what}) '
                   f'— set {key} = "{keep}" or drop the line')
    return out + _members().problems(cfg)


def obsolete() -> list[str]:
    """The keys of REMOVED still in the file (at their one value, or refused() would have stopped the import): doctor lists them."""
    return [f"[{sec}] {key}" for (sec, key) in REMOVED if get(sec, key) is not None]


def secret_file_mode_problem(path: str) -> str:
    """"" when the file at `path` (a `[[brains]]` or `[gbrain]` secret_file) is not readable by group or others (mode & 0o077 == 0), or does not exist (the
    read says so); else a few words saying it is, with the mode. Never reads the file."""
    try:
        mode = os.stat(path).st_mode
    except OSError:
        return ""
    return secret_mode_text(mode)


def secret_mode_text(mode: int) -> str:
    """"" when a secret file's mode is private to its owner (mode & 0o077 == 0); else the few words saying it is not, with the mode. The one wording,
    used by the load-time note (by the path's stat) and by the call (by the opened descriptor's mode)."""
    return f"is readable by group or others (mode {mode & 0o777:04o}), so it is not used: chmod 600 it" if mode & 0o077 else ""


def prefix_folder(prefix: str) -> str:
    """The page folder a [[brains]] prefix points into: everything before its last "/" ("projects/beta-" -> "projects"; "projects/beta/" -> "projects/beta");
    "" when the prefix has no "/" (a page key always starts with a folder, so such a prefix matches no page)."""
    p = str(prefix).strip().lstrip("/")
    return p.rsplit("/", 1)[0] if "/" in p else ""


def _copy_readable(path: str) -> bool:
    """True when a brain's local copy is there to look into: a git copy that holds a page in some page folder. A missing, unmounted or half-cloned
    copy is not judged (the readers already say so). The look costs a few directory reads and no network."""
    root = Path(path)
    if not (root / ".git").exists():
        return False
    for sub in page_dirs():
        try:
            if next((root / sub).rglob("*.md"), None) is not None:
                return True
        except OSError:
            pass
    return False


def _prefix_folder_notes(name: str, b: dict[str, Any], prefixes: Any) -> list[str]:
    """One line for each [[brains]] prefix that names no folder in the brain's local copy: every page under such a prefix reads as missing."""
    path = os.path.expanduser(str(b.get("path") or "").strip())
    if not path or not _copy_readable(path):
        return []
    out: list[str] = []
    for p in [prefixes] if isinstance(prefixes, str) else prefixes:
        if not isinstance(p, str) or not p.strip():
            continue
        folder = prefix_folder(p)
        if folder and (Path(path) / folder).is_dir():
            continue
        what = f"no folder {folder!r} in its local copy {path}" if folder else f"no folder part in it (a page key starts with its folder, as in projects/beta-) to look for in {path}"
        out.append(f"[[brains]] {name} prefix {p.strip()!r} has {what}, so every page under it reads as missing: "
                   f"fix the prefix, or bring the copy up to date if the folder is new there")
    return out


def _strs_ok(v: Any) -> bool:
    """True when a list-of-strings key holds at least one usable (non-empty string) item."""
    return any(isinstance(x, str) and x.strip() for x in ([v] if isinstance(v, str) else v if isinstance(v, (list, tuple)) else []))


def _new_page_notes(name: str, b: dict[str, Any]) -> list[str]:
    """One line for each bad value of a [[brains]] entry's `new_prefixes` or `keep`. A bad value is ignored (brains.extra), never an error:
    a key that is not a string or a list of strings is left out whole, a non-string item or an empty one is skipped, a `new_prefixes` entry
    without a "/" after its folder part matches no page key, one that does not end in "-" or "/" also catches longer names, and a `keep`
    with no `new_prefixes` changes nothing."""
    out: list[str] = []
    for key in ("new_prefixes", "keep"):
        v = b.get(key)
        if v is None:
            continue
        if not isinstance(v, (str, list, tuple)):
            out.append(f"[[brains]] {name} {key} is not a list of strings, so it is ignored: write {key} = [\"projects/beta-\"]" if key == "new_prefixes"
                       else f"[[brains]] {name} {key} is not a list of strings, so it is ignored: write {key} = [\"beta-old\"]")
            continue
        for x in [v] if isinstance(v, str) else v:
            if not isinstance(x, str) or not x.strip():
                out.append(f"[[brains]] {name} {key} holds {x!r}, which is not a non-empty string, so it is skipped")
            elif key == "new_prefixes" and "/" not in x.strip().lstrip("/"):
                out.append(f"[[brains]] {name} new_prefixes {x.strip()!r} has no \"/\" (a page key starts with its folder, as in projects/beta-), so it matches no page")
            elif key == "new_prefixes" and not x.strip().endswith(("-", "/")):
                out.append(f"[[brains]] {name} new_prefixes {x.strip()!r} does not end in \"-\" or \"/\", so it also catches longer names: end it with the separator, for example {x.strip() + '-'!r}")
    if b.get("keep") and not _strs_ok(b.get("new_prefixes")):
        out.append(f"[[brains]] {name} has keep but no new_prefixes, so keep changes nothing: add new_prefixes or remove keep")
    return out


def server_box(cfg: dict[str, Any] | None = None) -> bool | None:
    """[server] box: True = this machine is the server box and reads the page registry and page times from its own checkouts; False = it never does (a pane
    hook always asks the server's client API, whatever clones it holds); None = unset, the older rule: a machine that has the pages checkout is the server box
    (pages.py decides from the checkout). Anything but a boolean or a string that is "true" or "false" (any case, spaces around it left off) reads as unset; `notes` says so."""
    v = get("server", "box", cfg=cfg)
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and v.strip().lower() in ("true", "false"):
        return v.strip().lower() == "true"
    return None


# The settings notes (and the stall pause they name first) live in config_notes.py; the names stay here for every caller. A plain import: it runs nothing,
# and it is absolute because this file also runs as a script (python3 stackshot/core/config.py ...), where a relative import has no package.
from stackshot.core.config_notes import notes, stall_auth, stall_item_answers, stall_notes  # noqa: E402


def behind_door_settings(cfg: dict[str, Any] | None = None) -> Any:
    """The `[behind_frontdoor]` settings (core/behind_door_settings.py: a board that checks a front door's signed identity and reads its members from the door's file). Imported at call time: that module reads this one."""
    from stackshot.core import behind_door_settings as _bds
    return _bds.settings(cfg)


def behind_door_notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """The lines for the `[behind_frontdoor]` table: [] when the config has no such table."""
    from stackshot.core import behind_door_settings as _bds
    return _bds.notes(cfg)


def invites_notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """The lines for the `[invites]` table (core/invites.py): [] when the config has no such table."""
    from stackshot.core import invites
    return invites.notes(cfg)


def frontdoor_notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """The lines for the `[frontdoor]` table and its `[[frontdoor.backends]]` entries (core/frontdoor_config.py judges them): [] when the config has no such table.
    Imported at call time: that module reads this one."""
    from stackshot.core import frontdoor_config
    return frontdoor_config.notes(cfg)


def frontdoor_signin_notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """The lines for the `[frontdoor_signin]` table (core/frontdoor_signin_config.py judges it): [] when the config has no such table. Imported at call time: that module reads this one."""
    from stackshot.core import frontdoor_signin_config
    return frontdoor_signin_config.notes(cfg)


def frontdoor_splitter_notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """The lines for the `[frontdoor_splitter]` table (core/frontdoor_splitter_config.py judges it): [] when the config has no such table. Imported at call time: that module reads this one."""
    from stackshot.core import frontdoor_splitter_config
    return frontdoor_splitter_config.notes(cfg)


def sessions_proxy_notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """The lines for the `[sessions_proxy]` table (core/sessions_proxy_config.py judges it): [] when the config has no such table. Imported at call time: that module reads this one."""
    from stackshot.core import sessions_proxy_config
    return sessions_proxy_config.notes(cfg)


def user_vm_notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """The lines for the `[user_vms]` table (core/user_vm_config.py judges it): [] when the config has no such table. Imported at call time: that module reads this one."""
    from stackshot.core import user_vm_config
    return user_vm_config.notes(cfg)


def sala_app_notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """The lines for the `[sala_app]` table (core/sala_app_config.py judges it): [] when the config has no such table. Imported at call time: that module reads this one."""
    from stackshot.core import sala_app_config
    return sala_app_config.notes(cfg)


_bad = refused()
if _bad:
    raise SystemExit("\n".join(_bad))


# Settings a reload does not apply: what the running process wired in at its start. A reload that changes one logs
# "<key> changed: takes effect at the next restart" and keeps the running value in CFG, so every reader still agrees with
# what is wired. A section name covers all its keys. The note says what else the change needs.
RESTART_ONLY: dict[str, str] = {
    "server": "",                                 # host, port, path: uvicorn binds and mounts them at start
    "server.port": "after ./install.sh units",    #   (anchor-hub's unit waits for the server on its port)
    "server.socket": "after ./install.sh units",  #   (the splitter and anchor-hub's unit connect to it)
    "auth.mode": "",                              # the OAuth provider is built at import (_auth): Google client, base URL,
    "auth.base_url": "",                          #   redirect URIs, the portal token's identity
    "auth.allowed_client_redirect_uris": "",
    "auth.portal_identity": "",
    "behind_frontdoor": "",                       # the guard of the MCP endpoint is put around the HTTP app at start (web/door_guard.py), and the members the front door lists are read from the first call on
    "invites": "",                                # the invite tool, the setup page and the apps' redirect URIs are put in at start
    "runner.process": "",                         # where the minute set's runner runs (a thread of the server, or `stackshot minute`): read once at a start, by the server and by that process
    "locks": "",                                  # the store locks are made at import and each holds or skips its flock for a whole hold
    "paths": "",                                  # the store, state and secrets dirs hold the running process's files, ids and locks,
                                                  #   and anchor-hub watches them; the others are tied to them (a path move is a restart)
    "ids.letter": "",                             # its store dir is made at import; named in the connector's instructions
    "github.issues_letter": "",                   # the store letter of issue-numbered items: the files already written under it stay
    "github.local_letter": "",                    # the same for the items created while GitHub was down
    "instance.name": "",                          # these are written into the MCP tool descriptions and the connector's
    "instance.owner": "",                         #   instructions when the tools are registered at start
    "instance.owner_aliases": "",
    "members": "",                                # the members are read into the tool texts at start (and a sign-in address is a person's: the list is as restart-only as the keys it replaces)
    "steps": "",                                  # the shell rule is written into the create and update descriptions at start
    "instance.board_url": "",                     # the site root (https://host), no board name after it: every item link a tool text, a mail or a GitHub issue holds is <it>/<board name>/items/<n> (ghsync.item_link); an old value ending in the name is read the same
    "web.path_prefix": "",                        # the pages' address prefix is read once, when the web package is imported
    "instance.machine": "",                       # written into a temporary id (board-tmp-<machine>#<n>) and its page address
    "instance.timezone": "after ./install.sh units",   # (and anchor-hub's unit TZ)
    "subject.prefixes": "",
    "fleet.operator_label": "",
    "fleet.tool_name": "",                        # these two are written into the update tool's description at start
    "fleet.recycle_when_idle": "",
    "freshness": "",
    "anchor_hub.hook_url": "",                    # anchor-hub's webhook receiver is bound at start and the Drive/Gmail watch
    "anchor_hub.hook_port": "",                   #   channels are registered with Google at that address
    "anchor_hub.slack_team": "",                  # read when the receivers start (Slack's permalink host, the owner's Notion ids)
    "anchor_hub.self_emails": "",
    "anchor_hub.github_login": "",                # read when the GitHub receiver starts (the login whose own activity is not news, for a token that cannot say it)
    "anchor_hub.gmail_topics": "",                # a Gmail watch keeps the topic it was registered with; a restart re-registers it
    "anchor_hub.gmail_names": "",                 # the mailbox names a Gmail anchor can scope itself to are read when the Google receiver starts
    "anchor_hub.enabled": "after ./install.sh units",   # these four decide which units install.sh installs, and when
    "audit.enabled": "after ./install.sh units",
    "audit.at": "after ./install.sh units",
    "portal": "after ./install.sh units",
}


def _restart_only(key: str) -> str | None:
    """The RESTART_ONLY entry covering a dotted key (its note), or None when the key is live."""
    sec = key.split(".", 1)[0]
    return RESTART_ONLY.get(key, RESTART_ONLY.get(sec))


def _flat(cfg: dict[str, Any]) -> dict[str, Any]:
    """{"section.key": value} for every key of every section (a top-level value that is not a section: "key")."""
    out: dict[str, Any] = {}
    for s, v in cfg.items():
        if isinstance(v, dict):
            out.update({f"{s}.{k}": x for k, x in v.items()} or {s: {}})
        else:
            out[s] = v
    return out


def _say(line: str) -> None:
    print(f"config reload: {line}", file=sys.stderr, flush=True)


_MISSING = object()
PENDING: list[str] = []      # the RESTART_ONLY keys whose value in the file differs from the running one, after the last reload


def reload() -> list[str] | None:
    """Re-read the file (PATH) and check it as `config.py check` does. Valid: swap CFG at once and → the live keys that changed
    ([] for none); a changed RESTART_ONLY key keeps its running value and is logged, never applied. Invalid (a TOML syntax
    error, a missing file, a refused key): log why, keep CFG as it is and → None. Never raises."""
    global CFG, PENDING, SIG
    SIG = signature()                                   # before the read, and kept when the file then fails to load: a broken file is looked at (and said) once, not at every look
    try:
        new = load(PATH)
        bad = refused(new)
        if bad:
            _say("refused, the running config is kept:\n" + "\n".join(bad)); return None
        old = CFG
        fo, fn = _flat(old), _flat(new)
        changed = sorted(k for k in fo.keys() | fn.keys() if fo.get(k, _MISSING) != fn.get(k, _MISSING))
        held = [k for k in changed if _restart_only(k) is not None]
        for k in held:                                  # keep what is wired: the running value (or its absence) stays in CFG
            sec, _, key = k.partition(".")
            if not key:
                if k in fo: new[sec] = fo[k]
                else: new.pop(sec, None)
                continue
            if not isinstance(new.get(sec), dict):
                new[sec] = {}
            if k in fo: new[sec][key] = fo[k]
            else: new[sec].pop(key, None)
        CFG = new
        PENDING = held
        _host_reset()                                   # the lookup may be another command now
        for n in notes(new):
            _say(n)
        for k in held:
            note = _restart_only(k)
            _say(f"{k} changed: takes effect at the next restart" + (f" ({note})" if note else ""))
        return [k for k in changed if k not in held]
    except Exception as e:                              # tomllib.TOMLDecodeError, OSError, anything else: the old config stays
        _say(f"{PATH} not loaded, the running config is kept: {type(e).__name__}: {e}")
        return None


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["file"]:
        print(PATH); sys.exit(0)
    if a == ["files"]:                # every file the instance reads: the board's own file, then its base when it includes one (`file` stays one line: install.sh takes it as a path)
        print(PATH)
        if base_of(PATH) is not None: print(base_of(PATH))
        sys.exit(0)
    if a == ["check"]:                # a removed mode in the file already stopped the import above with its line; here: nothing to say
        sys.exit(0)
    if a == ["server-box"]:           # [server] box as server_box() reads it: true, false, or nothing when unset or not a boolean (the SessionStart hook asks); unset with deploy_ssh naming another machine prints false too
        v = server_box()
        if v is None and server_elsewhere(): v = False
        print("" if v is None else "true" if v else "false"); sys.exit(0)
    if len(a) < 2 or a[0] not in ("get", "path", "state", "secrets"):
        sys.exit("usage: config.py get a.b.c | path a.b | state <parts…> | secrets <parts…> | server-box | file | files | check")
    if a[0] == "get":
        v = get(*a[1].split("."))
        print("" if v is None else v if isinstance(v, str) else __import__("json").dumps(v))
    elif a[0] == "path":
        print(path(*a[1].split(".")))
    elif a[0] == "state":
        print(state(*a[1:]))
    else:
        print(secrets(*a[1:]))
