"""access_log.py: the record of what changes who can see or do what on a board: sign-ins and their refusals, members-file changes (registered, joined, removed, first sign-in), boards created.

One line per event, written twice: on the `stackshot.access` logger's standard error (the server's journal: `journalctl --user -u <the board's unit>`, lines that start with `access `), and
appended as JSON to `<paths.state>/access/YYYY-MM.jsonl` (one file per UTC month, never pruned). A line:

    {"ts":"2027-01-02T01:02:03Z","event":"signin","outcome":"ok","actor":"a@example.com","account":"a@example.com","board":"main","reason":"","changes":[]}

`event` says what happened (signin, signout, session_renew, invite_created, invite_accepted, invite_refused, invite_removed, member_boards, board_created, app_callbacks, call, move_start, move_end, said_unverified, registry_agents_mirror, registry_agents_check, the agent_key_* lines of service/agent_keys.py, session_bridge, session_claim_would_refuse and session_claim_refused of fleet/claims.py, session_takeover of POST /client/owner, session_release and session_restore of tools/release_session.py, shell_open, shell_request, shell_socket), `outcome` is ok, refused, observed or error, `reason` is a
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
SHOWN_INVITED = ("by", "at", "removed_from", "cut_off")                 # the same, for the members-file `invited` entry
TAGGED_INVITED = ("google_sub", "former_subs")               # written as a short tag of the account id
_SECRETISH = re.compile(r"token|cookie|secret|password|passwd|code|state|key|verifier|sub$", re.I)
MAX_TEXT = 300
_TOOL_OK = re.compile(r"[A-Za-z0-9_.\-]{1,64}")                 # what a `tool` value may be: a tool or route name, nothing a caller can type an address or a sentence into
_lock = threading.Lock()
_last: dict[str, float] = {}                                  # event key -> when it was last written (`once`)
_seen: dict[tuple[str, str, str], float] = {}                 # (event, reason, account) -> when `refusal` last wrote it
_bucket: dict[str, list[float]] = {}                          # reason -> [window start, lines written, lines held back]
_calls: dict[tuple[str, str, str, str, str], list[float]] = {}  # (member, board, tool, outcome, reason) -> [when `call` last wrote it, calls held back since]
CALL_WINDOW = 60.0                                            # one `call` line per (member, board, tool, outcome, reason) in this many seconds, with a count of the calls it stands for
WINDOW = 3600.0                                               # one line per (event, reason, account) in this many seconds
CAP = 60                                                      # lines per reason in one window, whoever the accounts are
MAX_KEYS = 2000
_hourly: dict[str, float] = {}                                # key -> when `hourly` last said yes (monotonic clock)
_handler_ready = False


def _now() -> float:
    return time.time()


def _mono() -> float:
    return time.monotonic()      # the clock of `call`'s window: a step of the wall clock never holds a line back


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


def hourly(key: str, seconds: float = WINDOW) -> bool:
    """True the first time `key` is asked in `seconds` on the monotonic clock, False after: a line that a valid cookie can make again and again (a sign-out) is written once an hour per key.
    The table is bounded (expired keys go first, then all of them). Like the refusal limit it lives in this process only."""
    now = _mono()
    with _lock:
        if len(_hourly) > MAX_KEYS:
            for k in [k for k, t in _hourly.items() if now - t >= seconds]:
                del _hourly[k]
            if len(_hourly) > MAX_KEYS:
                _hourly.clear()
        t = _hourly.get(key)
        if t is not None and now - t < seconds:
            return False
        _hourly[key] = now
        return True


def _tighten(path: str, mode: int) -> None:
    """Best effort: a folder or file that already exists with more access than `mode` loses the extra bits. Never raises."""
    try:
        if os.stat(path).st_mode & 0o077:
            os.chmod(path, mode)
    except Exception:  # noqa: BLE001
        pass


def event(name: str, outcome: str = "ok", *, actor: str = "", account: str = "", board: str = "", reason: str = "", changes: list[dict[str, Any]] | None = None,
          detail: dict[str, Any] | None = None, tool: str = "", count: int = 0) -> bool:
    """Write one line. Never raises; True when the line is in the file, for a caller that must not act unlogged. `detail` (names and numbers, never item text) is written as a `detail` object only when given: the item-move run and the unverified `said` use it.
    `tool` (a tool or route name, never its arguments) and `count` (the calls a `call` line stands for) are in the line only when given."""
    try:
        ts = _now()
        rec: dict[str, Any] = {"ts": dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "event": name, "outcome": outcome,
                               "actor": actor, "account": account, "board": board, "reason": reason, "changes": changes or []}
        if detail:
            rec["detail"] = detail
        if tool:
            t = str(tool)[:64]
            rec["tool"] = t if _TOOL_OK.fullmatch(t) else "?"      # a name a caller typed is written only when it is name-shaped (no address, no space); else a question mark
        if count:
            rec["count"] = count
        rec = {k: (_scrub(v) if k != "ts" else v) for k, v in rec.items()}
        line = json.dumps(rec, ensure_ascii=False, separators=(",", ":"))
    except Exception as e:  # noqa: BLE001
        _journal(f"access log: {name} not formed: {e.__class__.__name__}")
        return False
    _journal("access " + line)
    try:
        p = _file(ts)
        os.makedirs(p.parent, mode=0o700, exist_ok=True)      # the lines hold full addresses: the owner's eyes only
        _tighten(str(p.parent), 0o700)                          # a folder or file made looser earlier is tightened (best effort)
        fd = os.open(str(p), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            try:
                if os.fstat(fd).st_mode & 0o077:
                    os.fchmod(fd, 0o600)
            except Exception:  # noqa: BLE001
                pass
            data = (line + "\n").encode("utf-8")
            return os.write(fd, data) == len(data)      # a short write (a full disk) is no line
        finally:
            os.close(fd)
    except Exception as e:  # noqa: BLE001  — the journal line above is what is left
        _journal(f"access log: file not written ({e.__class__.__name__}); the journal line above is the record")
        return False


def refusal(name: str, outcome: str = "refused", *, reason: str, account: str = "", **kw: Any) -> None:
    """`event` for what a caller who is not signed in can repeat at will (a refused sign-in, an error): the same (event, reason, account) is written once in WINDOW seconds, and a reason
    writes at most CAP lines in a window, whoever the accounts are; the first line of the window after one that held lines back is a `suppressed` line that counts them. The lines held
    back are written nowhere (the journal included). A signed-in success and a change of who may do what never come here."""
    now = _now()
    note = 0
    with _lock:
        if len(_seen) > MAX_KEYS:
            for k in [k for k, t in _seen.items() if now - t >= WINDOW]:
                del _seen[k]
            if len(_seen) > MAX_KEYS:
                _seen.clear()
        if len(_bucket) > MAX_KEYS:
            _bucket.clear()
        b = _bucket.get(reason)
        if b is None or now - b[0] >= WINDOW:
            note = int(b[2]) if b is not None else 0
            b = _bucket[reason] = [now, 0.0, 0.0]
        key = (name, reason, account or str(kw.get("actor", "")))
        if now - _seen.get(key, -1e18) < WINDOW or b[1] >= CAP:
            b[2] += 1
            write = False
        else:
            _seen[key] = now
            b[1] += 1
            write = True
    if note:
        event("suppressed", "ok", reason=reason, changes=[{"field": "held_back", "before": None, "after": note}])
    if write:
        event(name, outcome, reason=reason, account=account, **kw)


def call(member: str, board: str, tool: str, outcome: str = "ok", reason: str = "") -> None:
    """One line for a call a signed-in member made through the front door: who (the member's key in the members file), which board, which tool, and how it ended (`ok`, `refused` or
    `error`, with a `reason` for the last two). Never the token and never the call's arguments. A busy member would make a line per call, so the same (member, board, tool, outcome, reason)
    is written at most once in CALL_WINDOW seconds, and its `count` is the calls since the previous line of that key, this one included (a call that ends another way is another key, so
    a failure is written at once). The first call after a quiet spell is always written. Never raises."""
    try:
        now = _mono()
        key = (member, board, tool, outcome, reason)
        with _lock:
            if len(_calls) > MAX_KEYS:
                for k in [k for k, v in _calls.items() if now - v[0] >= CALL_WINDOW]:
                    del _calls[k]
                if len(_calls) > MAX_KEYS:
                    _calls.clear()
            have = _calls.get(key)
            if have is not None and now - have[0] < CALL_WINDOW:
                have[1] += 1
                return
            n = int(have[1]) + 1 if have is not None else 1
            _calls[key] = [now, 0.0]
        event("call", outcome, actor=member, board=board, reason=reason, tool=tool, count=n)
    except Exception as e:  # noqa: BLE001
        _journal(f"access log: call not written: {e.__class__.__name__}")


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
    try:
        return _diff(before, after)
    except Exception as e:  # noqa: BLE001  — a malformed entry is named, never raised into the caller that has written the file already
        return [{"member": "", "field": "(diff failed)", "before": None, "after": e.__class__.__name__}]


def _diff(before: Any, after: Any) -> list[dict[str, Any]]:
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
