"""testslots.py — the record the test runner keeps of the test hosts' slots, read on the machine that wrote it ([runners] test_slots_dir). Stdlib only: the puller sends the reading with its
poll (facts.test_slots) and the server shows it (web/slots.py). In that folder:
  <name>.json     one per run, the name starting with its time: session, label ("<repository>: <tool>"), host, state ("waiting" or "running"), queued_at, started_at (epoch seconds
                  or ISO 8601), pid (the runner's process on this machine)
  *total*         the number of slots of a host, in the folder or beside it: {h: {"slots": n}} or {h: n}, {"host": h, "total": n}, or a bare number (the host is in the file's name).
                  A host's object may also say what the host is: "kind" (one of KINDS) and "on", the host it runs on. The page tells it behind the host's "?"
A field may be missing and an extra one is ignored; a record whose pid is gone is left over from a run that died and is not counted.

Every word of a record is untrusted: only what safe_label(), _session() and _host() let through leaves this machine, so a command's arguments never do. The server takes what arrives through
clean(), which cuts it down again."""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import pathlib
import re
import stat
import sys
from typing import Any

NO_PID_MAX_S = 6 * 3600.0    # a record with no pid cannot be checked: it counts this long after its last write
MAX_FILES = 2000             # the newest records read; what is left out is counted as not read
MAX_ROWS = 200               # runs of one host in one list; more are counted as not read
MAX_HOSTS = 20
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
KINDS = frozenset({"test_vm"})        # what a totals file may say a host is; each has its words in the page's catalog (runners.slots.kind.*)
_HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,39}")
_OF_REPO = re.compile(r"([^\s:]{1,40}): (\S{1,40})")          # "<repository>: <tool>", as the test runner writes a label


def safe_label(label: Any) -> str:
    """What a run runs, cut down to allowed words. "<repository>: <tool>" keeps a repository's name made of plain words and a known tool ("command": none was named).
    Anything else keeps known programs, plain verbs, test files (their base name) and the suite after a suite runner. "" when nothing is allowed."""
    text = label if isinstance(label, str) else ""
    if m := _OF_REPO.fullmatch(text):
        repo, tool = m.groups()
        if tool not in _PROGRAMS and tool not in _VERBS and tool != "command":
            return ""
        if _SUITE.fullmatch(repo) and not _SECRET_START.match(repo):
            return f"{repo}: {tool}"
        return "" if tool == "command" else tool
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
    """A small plain file's text and write time. O_NONBLOCK: a pipe left in the folder does not hold the poll."""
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


def _meaning(v: Any) -> dict[str, str]:
    """The `kind` and `on` of one host's object, cut down; {} with no known kind."""
    if not isinstance(v, dict) or not isinstance(kind := v.get("kind"), str) or kind not in KINDS:
        return {}
    return {"kind": kind, "on": _host(v.get("on"))}


def _totals(p: pathlib.Path) -> dict[str, tuple[int, dict[str, str]]]:
    d = json.loads(_text(p)[0])
    named = _host(re.sub(r"(?i)[._-]?totals?[._-]?", "", p.name.removesuffix(".json")))
    if not isinstance(d, dict):
        d = {named: d}
    elif "total" in d or "slots" in d:
        d = {_host(d.get("host")) or named: d.get("total", d.get("slots"))}
    elif isinstance(d.get("totals"), dict):
        d = d["totals"]
    return {h: (n, _meaning(v)) for k, v in d.items() if (h := _host(k)) and (n := _count(v.get("slots", v.get("total")) if isinstance(v, dict) else v))}


def _alive(pid: int) -> bool:
    return os.path.exists(f"/proc/{pid}")


def _row(hosts: dict[str, dict[str, Any]], host: str) -> dict[str, Any]:
    return hosts.setdefault(host, {"total": 0, "running": [], "waiting": []})


def _ordered(hosts: dict[str, dict[str, Any]], now: float) -> tuple[dict[str, dict[str, Any]], int]:
    """The hosts by name, each list oldest first and cut to MAX_ROWS -> (hosts, the runs cut)."""
    cut = 0
    for h in hosts.values():
        for k in ("running", "waiting"):
            h[k].sort(key=lambda r: r["since"] or now)
            cut += max(0, len(h[k]) - MAX_ROWS)
            del h[k][MAX_ROWS:]
    return dict(sorted(hosts.items())[:MAX_HOSTS]), cut


def read(path: str, now: float) -> dict[str, Any]:
    """The record as hosts: {"hosts": {host: {"total": n or 0 (not readable), "running": [...], "waiting": [...]}}, "bad": runs that did not read}. OSError when the folder cannot be listed."""
    root = pathlib.Path(path).expanduser()
    files = list(root.iterdir())
    hosts: dict[str, dict[str, Any]] = {}
    try:
        beside = [p for p in root.parent.iterdir() if "total" in p.name.lower() and p.is_file()][:20]
    except OSError:
        beside = []
    for p in beside + [p for p in files if "total" in p.name.lower()][:20]:
        try:
            for h, (n, meaning) in _totals(p).items():
                _row(hosts, h).update(total=n, **meaning)
        except (OSError, ValueError, RecursionError):
            pass                                  # the host's total is then "not readable"
    records = sorted((p for p in files if p.name.endswith(".json") and "total" not in p.name.lower() and not p.name.startswith(".")), key=lambda p: p.name, reverse=True)
    bad = max(0, len(records) - MAX_FILES)
    for p in records[:MAX_FILES]:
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
        _row(hosts, host)["waiting" if waiting else "running"].append(
            {"session": _session(d.get("session")), "label": safe_label(d.get("label")), "since": queued if waiting else started})
    hosts, cut = _ordered(hosts, now)
    return {"hosts": hosts, "bad": bad + cut}


def reading(path: str, now: float) -> dict[str, Any] | None:
    """What a poll carries as facts.test_slots: {"at", "ok", "hosts", "bad"}. None, so nothing is sent, when `path` is empty, this box has no /proc to check a pid in, or there is no such
    folder; "ok" false when the folder is there and cannot be listed."""
    if not path or not sys.platform.startswith("linux"):
        return None
    try:
        return {**read(path, now), "at": now, "ok": True}
    except (FileNotFoundError, NotADirectoryError):
        return None
    except (OSError, RuntimeError):               # RuntimeError: a ~ with no home to expand
        return {"at": now, "ok": False, "hosts": {}, "bad": 0}


def clean(payload: Any, now: float) -> dict[str, Any] | None:
    """A poll's facts.test_slots as the server keeps it: the known fields only, each cut down as the reading machine does. None for one with no reading time that reads."""
    if not isinstance(payload, dict) or not (at := _time(payload.get("at"), now)):
        return None
    hosts: dict[str, dict[str, Any]] = {}
    bad = payload.get("bad") if isinstance(payload.get("bad"), int) and not isinstance(payload.get("bad"), bool) else 0
    raw = payload.get("hosts") if isinstance(payload.get("hosts"), dict) else {}
    for name, h in list(raw.items())[:MAX_HOSTS]:
        if not (host := _host(name)) or not isinstance(h, dict):
            bad += 1
            continue
        row = _row(hosts, host)
        row["total"] = _count(h.get("total"))
        row.update(_meaning(h))
        for k in ("running", "waiting"):
            rows = h.get(k) if isinstance(h.get(k), list) else []
            bad += max(0, len(rows) - MAX_ROWS)
            for r in rows[:MAX_ROWS]:
                if not isinstance(r, dict):
                    bad += 1
                    continue
                row[k].append({"session": _session(r.get("session")), "label": safe_label(r.get("label")), "since": _time(r.get("since"), now)})
    hosts, cut = _ordered(hosts, now)
    return {"at": min(at, now), "ok": payload.get("ok") is True, "hosts": hosts, "bad": max(0, bad) + cut}
