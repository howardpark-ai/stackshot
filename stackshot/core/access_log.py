"""access_log.py: the record of what changes who can see or do what on a board: sign-ins and their refusals, members-file changes (registered, joined, removed, first sign-in), boards created.

One line per event, written twice: on the `stackshot.access` logger's standard error (the server's journal: `journalctl --user -u <the board's unit>`, lines that start with `access `), and
appended as JSON to `<paths.state>/access/YYYY-MM.jsonl` (one file per UTC month, never pruned). A line:

    {"ts":"2027-01-02T01:02:03Z","event":"signin","outcome":"ok","actor":"a@example.com","account":"a@example.com","board":"main","reason":"","changes":[]}

`event` says what happened (signin, signout, session_renew, invite_created, invite_accepted, invite_refused, invite_removed, member_boards, board_created), `outcome` is ok, refused or error, `reason` is a
short key (not_member, bad_state, other_account, ...), `account` is the Google address the event is about (written in full: it stays on this machine), `actor` is who did it. `changes` lists what a
members-file write changed: {"member", "field", "before", "after"}, for the fields boards, emails, aliases and the `invited` details; a field of any other name is named, its value is not. A Google
account id is never written, only `sub:` and the first 8 hex digits of its hash.

Nothing secret reaches a line: a caller passes names and addresses, never a token, cookie, code, state value or key (`_scrub` also drops any key with such a word in it and cuts long values). A write that
fails never fails the caller: one journal line says so, and the event stays on the journal line. Stdlib only."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import os
import re
import sys
import threading
import time
from typing import Any

LOG = logging.getLogger("stackshot.access")
FIELDS = ("event", "outcome", "actor", "account", "board", "reason")
SHOWN = ("boards", "emails", "aliases")                       # member fields whose before/after are written
SHOWN_INVITED = ("by", "at", "removed_from")                 # the same, for the members-file `invited` entry
TAGGED_INVITED = ("google_sub", "former_subs")               # written as a short tag of the account id
_SECRETISH = re.compile(r"token|cookie|secret|password|passwd|code|state|key|verifier|sub$", re.I)
MAX_TEXT = 300
_lock = threading.Lock()
_last: dict[str, float] = {}                                  # event key -> when it was last written (`once`)
_handler_ready = False


def _now() -> float:
    return time.time()


def tag(sub: Any) -> str:
    """A short tag of a Google account id (`sub:` and 8 hex digits), "" for none: enough to tell two accounts apart, no use to anyone else."""
    s = str(sub or "")
    return "sub:" + hashlib.sha256(s.encode()).hexdigest()[:8] if s else ""


def _scrub(v: Any, depth: int = 0) -> Any:
    if isinstance(v, str):
        return v if len(v) <= MAX_TEXT else v[:MAX_TEXT] + "..."
    if isinstance(v, dict) and depth < 4:
        return {str(k): _scrub(x, depth + 1) for k, x in v.items() if not _SECRETISH.search(str(k))}
    if isinstance(v, (list, tuple)) and depth < 4:
        return [_scrub(x, depth + 1) for x in v[:50]]
    return v if isinstance(v, (int, float, bool)) or v is None else str(v)[:MAX_TEXT]


def _file(ts: float):
    from stackshot.core import config as _cfg      # at the call: this module is read by code that runs before the config
    return _cfg.state("access") / (dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m") + ".jsonl")


def _journal(text: str) -> None:
    global _handler_ready
    if not _handler_ready:
        _handler_ready = True
        if not LOG.handlers:
            h = logging.StreamHandler(sys.stderr)
            h.setFormatter(logging.Formatter("%(message)s"))
            LOG.addHandler(h)
            LOG.setLevel(logging.INFO)
            LOG.propagate = False
    LOG.info(text)


def once(key: str, seconds: float = 3600.0) -> bool:
    """True the first time `key` is asked in `seconds`, False after (a line that a busy path would repeat is written once an hour)."""
    now = _now()
    with _lock:
        if len(_last) > 2000:
            _last.clear()
        if now - _last.get(key, -1e18) < seconds:
            return False
        _last[key] = now
        return True


def event(name: str, outcome: str = "ok", *, actor: str = "", account: str = "", board: str = "", reason: str = "", changes: list[dict[str, Any]] | None = None) -> None:
    """Write one line. Never raises."""
    try:
        ts = _now()
        rec: dict[str, Any] = {"ts": dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "event": name, "outcome": outcome,
                               "actor": actor, "account": account, "board": board, "reason": reason, "changes": changes or []}
        rec = {k: (_scrub(v) if k != "ts" else v) for k, v in rec.items()}
        line = json.dumps(rec, ensure_ascii=False, separators=(",", ":"))
    except Exception as e:  # noqa: BLE001
        _journal(f"access log: {name} not formed: {e.__class__.__name__}")
        return
    _journal("access " + line)
    try:
        p = _file(ts)
        p.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(p), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o640)
        try:
            os.write(fd, (line + "\n").encode("utf-8"))
        finally:
            os.close(fd)
    except Exception as e:  # noqa: BLE001  — the journal line above is what is left
        _journal(f"access log: file not written ({e.__class__.__name__}); the journal line above is the record")


def _fields(entry: Any) -> dict[str, Any]:
    """The fields of a members-file entry as `field -> value` (`invited.<name>` for the registration's details); an old-style entry is a bare list of boards."""
    if isinstance(entry, list):
        return {"boards": entry}
    out: dict[str, Any] = {}
    if not isinstance(entry, dict):
        return out
    for k, v in entry.items():
        if k == "invited" and isinstance(v, dict):
            for ik, iv in v.items():
                out[f"invited.{ik}"] = iv
        else:
            out[str(k)] = v
    return out


def _shown(field: str, v: Any) -> Any:
    inner = field[8:] if field.startswith("invited.") else ""
    if field in SHOWN or inner in SHOWN_INVITED:
        return v
    if inner in TAGGED_INVITED:
        return [tag(x) for x in v] if isinstance(v, list) else tag(v)
    return "(not shown)"


def diff(before: Any, after: Any) -> list[dict[str, Any]]:
    """What a change of the members file's document changed, member by member and field by field (see the module's note on which values are shown)."""
    out: list[dict[str, Any]] = []
    b, a = dict(before or {}), dict(after or {})
    for member in list(dict.fromkeys([*b, *a])):
        fb, fa = (_fields(b[member]) if member in b else None), (_fields(a[member]) if member in a else None)
        if fb == fa:
            continue
        if fb is None or fa is None:
            out.append({"member": member, "field": "entry", "before": "absent" if fb is None else "present", "after": "absent" if fa is None else "present"})
        for f in dict.fromkeys([*(fb or {}), *(fa or {})]):
            vb, va = (fb or {}).get(f), (fa or {}).get(f)
            if vb != va:
                out.append({"member": member, "field": f, "before": None if fb is None or f not in fb else _shown(f, vb),
                            "after": None if fa is None or f not in fa else _shown(f, va)})
    return out
