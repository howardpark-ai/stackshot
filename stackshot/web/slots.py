"""slots.py — the builders' test slots on the test hosts, shown under the CI runners on /runners ([runners] test_slots_dir; "" = not used).

The test runner that hands out the slots writes its own record on the server's machine; this module only reads it. In that folder:
  <name>.json     one per run: session, label ("<repository>: <tool>"), host, state ("waiting" or "running"), queued_at, started_at (epoch seconds or ISO 8601), pid (the
                  runner's process here)
  *total*         the number of slots of a host, in the folder or beside it: {h: {"slots": n}} or {h: n}, {"host": h, "total": n}, or a bare number (the host is in the file's name)
A field may be missing and an extra one is ignored; a record whose pid is gone is left over from a run that died and is not counted.

The server's schedule reads it (runners.tick), a page view never does. Every word of a record is untrusted: only what safe_label(), _session() and _HOST let
through is kept, so a command's arguments never reach the cache or the page. A folder that cannot be read is told as such, never as no slot in use."""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import pathlib
import re
import stat
import time
from typing import Any

from stackshot.core import config as _cfg

EVERY_S = 15.0               # the record is read this often
STALE_S = 90.0               # a reading older than this is told as old
NO_PID_MAX_S = 6 * 3600.0    # a record with no pid cannot be checked: it counts this long after its last write
MAX_FILES = 500
MAX_BYTES = 16384
MAX_SLOTS = 1000

_PROGRAMS = frozenset({"bash", "bun", "cargo", "go", "gradlew", "jest", "make", "mypy", "node", "npm", "playwright", "pnpm", "pyright", "pytest", "python", "python3",
                       "ruff", "run-suite", "run.sh", "sh", "tsc", "uv", "vitest", "yarn"})
_VERBS = frozenset({"build", "check", "lint", "run", "test", "typecheck"})
_SUITE_RUNNERS = frozenset({"run-suite", "run.sh"})          # the word after one of these is a suite's name
# A name is words of letters with at most a few digits after them: a token or a key is longer or mixes the two, and does not pass.
_PART = r"(?:[a-z]{1,20}[0-9]{0,4}|[0-9]{1,4})"
_SUITE = re.compile(rf"{_PART}(?:[_-]{_PART}){{0,7}}")
_TEST_FILE = re.compile(rf"(?:test_{_PART}(?:_{_PART}){{0,9}}\.py|{_PART}(?:[_-]{_PART}){{0,9}}(?:_(?:test|check|scenario)\.(?:py|sh|go|rs)|\.(?:test|spec)\.(?:ts|tsx|js|mjs)))")
_SESSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_SECRET_START = re.compile(r"(?i)gh[pousr]_|github_pat_|sk-|xox|akia|eyj")
_HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,39}")
_OF_REPO = re.compile(r"([^\s:]{1,40}): (\S{1,40})")          # "<repository>: <tool>", as the test runner writes a label

_CACHE: dict[str, Any] = {}


def clock() -> float:
    return time.time()


def folder() -> str:
    return str(_cfg.get("runners", "test_slots_dir") or "").strip()


def safe_label(label: Any) -> str:
    """What a run runs, cut down to allowed words. "<repository>: <tool>" keeps a repository's name made of plain words and a known tool ("command": none was named).
    Anything else keeps known programs, plain verbs, test files (their base name) and the suite after a suite runner. "" when nothing is allowed."""
    text = label if isinstance(label, str) else ""
    if m := _OF_REPO.fullmatch(text):
        repo, tool = m.groups()
        if tool not in _PROGRAMS and tool not in _VERBS and tool != "command":
            return ""
        return f"{repo}: {tool}" if _SUITE.fullmatch(repo) and not _SECRET_START.match(repo) else tool
    out: list[str] = []
    before = ""
    for word in text[:2000].split():
        base = word.rsplit("/", 1)[-1]
        if "=" not in word and not word.startswith("-") and (
                base in _PROGRAMS or word in _VERBS or (before in _SUITE_RUNNERS and len(word) <= 40 and _SUITE.fullmatch(word) and not _SECRET_START.match(word)) or (len(base) <= 60 and _TEST_FILE.fullmatch(base))):
            out.append(base)
        before = base
    return " ".join(out[:5])


def _session(v: Any) -> str:
    return v if isinstance(v, str) and _SESSION.fullmatch(v) and not _SECRET_START.match(v) else ""


def _host(v: Any) -> str:
    h = v.rsplit("@", 1)[-1] if isinstance(v, str) else ""
    return h if _HOST.fullmatch(h) else ""


def _time(v: Any, now: float) -> float:
    """A record's time as epoch seconds; 0 when it has none that reads."""
    try:
        t = dt.datetime.fromisoformat(re.sub(r"Z$", "+00:00", v)).timestamp() if isinstance(v, str) else float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0
    except (ValueError, OverflowError, OSError):
        return 0.0
    return t if math.isfinite(t) and 0 < t <= now + 300 else 0.0


def _text(p: pathlib.Path) -> tuple[str, float]:
    """A small plain file's text and write time. O_NONBLOCK: a pipe left in the folder does not hold the schedule."""
    fd = os.open(p, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError("not a file")
        data = f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("too big")
    return data.decode("utf-8"), st.st_mtime


def _count(v: Any) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) and 0 < v <= MAX_SLOTS else 0


def _totals(p: pathlib.Path) -> dict[str, int]:
    d = json.loads(_text(p)[0])
    named = _host(re.sub(r"(?i)[._-]?totals?[._-]?", "", p.name.removesuffix(".json")))
    if not isinstance(d, dict):
        d = {named: d}
    elif "total" in d or "slots" in d:
        d = {_host(d.get("host")) or named: d.get("total", d.get("slots"))}
    elif isinstance(d.get("totals"), dict):
        d = d["totals"]
    return {h: n for k, v in d.items() if (h := _host(k)) and (n := _count(v.get("slots", v.get("total")) if isinstance(v, dict) else v))}


def _alive(pid: int) -> bool:
    return os.path.exists(f"/proc/{pid}")


def read(path: str, now: float) -> dict[str, Any]:
    """The record as hosts: {"hosts": {host: {"total": n or 0 (not readable), "running": [...], "waiting": [...]}}, "bad": records that did not read}. OSError when the folder cannot be listed."""
    root = pathlib.Path(path).expanduser()
    names = sorted(p for p in root.iterdir())[:MAX_FILES]
    hosts: dict[str, dict[str, Any]] = {}
    row = lambda h: hosts.setdefault(h, {"total": 0, "running": [], "waiting": []})
    bad = 0
    try:
        beside = [p for p in root.parent.iterdir() if "total" in p.name.lower() and p.is_file()][:20]
    except OSError:
        beside = []
    for p in beside + [p for p in names if "total" in p.name.lower()]:
        try:
            for h, n in _totals(p).items():
                row(h)["total"] = n
        except (OSError, ValueError, RecursionError):
            pass                                  # the host's total is then "not readable"
    for p in names:
        if not p.name.endswith(".json") or "total" in p.name.lower() or p.name.startswith("."):
            continue
        try:
            text, written = _text(p)
            d = json.loads(text)
            if not isinstance(d, dict):
                raise ValueError("not a record")
        except FileNotFoundError:
            continue                              # the run ended between the listing and the read
        except (OSError, ValueError, RecursionError):
            bad += 1
            continue
        pid = d.get("pid")
        if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0:
            if not _alive(pid):
                continue
        elif now - written > NO_PID_MAX_S:
            continue
        host = _host(d.get("host"))
        started, queued = _time(d.get("started_at"), now), _time(d.get("queued_at"), now)
        state = d.get("state")
        if state not in (None, "", "running", "waiting", "queued"):
            continue                              # a finished run
        if not host:
            bad += 1
            continue
        waiting = state in ("waiting", "queued") or (not state and not started)
        row(host)["waiting" if waiting else "running"].append(
            {"session": _session(d.get("session")), "label": safe_label(d.get("label")), "since": queued if waiting else started})
    for h in hosts.values():
        for k in ("running", "waiting"):
            h[k].sort(key=lambda r: r["since"] or now)
    return {"hosts": dict(sorted(hosts.items())), "bad": bad}


def reset() -> None:
    _CACHE.clear()


def tick() -> None:
    """Read the record when it is due (the server's schedule calls this)."""
    path, now = folder(), clock()
    if not path:
        _CACHE.clear()
        return
    if now - _CACHE.get("at", 0.0) < EVERY_S:
        return
    try:
        _CACHE.update(read(path, now), ok=True, at=now, good=now)
    except (OSError, RuntimeError):               # RuntimeError: a ~ with no home to expand
        _CACHE.update(hosts={}, bad=0, ok=False, at=now)


def view() -> dict[str, Any] | None:
    """The last reading for a page, never a read: None when the feature is off; `at` 0 before the first one."""
    if not folder():
        return None
    return {"at": 0.0, "good": 0.0, "ok": False, "hosts": {}, "bad": 0, **_CACHE}
