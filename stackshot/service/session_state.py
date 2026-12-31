"""session_state.py: `POST /client/session-state`, a board's agents VM telling the server the state of its own sessions, for the board's owner to read with the `sessions` tool.

    {"schema": 1, "written": <epoch s>,
     "sessions": {"<session name>": {"mode": <MODES>, "activity": <ACTIVITIES>, "since": <epoch s> | null, "window": <WINDOWS>,
                                     "helpers": {"count": <n>, "items": ["<board>#<n>", ...]} | null}}}      # `helpers` may be left out

These fields and these words only: there is no free text, and an unknown field or value refuses the whole body. The caller is a VM's own agent key (`vm_of`) and the VM is the one the server holds for that key (the key's record, or the instance config's `[session_state] vms`),
never anything in the request. A push replaces that VM's last report and no other's. A name live on another machine is left out without a word: the answer is the same as for any name, so a key learns nothing of where one is.

Off unless the instance config's `[session_state] boards` lists the board's name (`main` for the main board): a VM key is otherwise refused here as on every `/client` route, and nothing is shown.
The table routes nothing: it is no part of `[agents_box]`, which says where a board's agents run.

Storing a report starts no turn, sends no notice and moves no item. The file it leaves is also what says whether a session of that VM is there (fleet/vm_sessions.py): the wakes, messages and mover checks read it
there, and show nothing of the report's words. The balancer, the hourly audit and the health check read `activity` and `helpers` there as the session's busy or idle (audit/agent_state.py `vm_read`). It is one file,
`<paths.state>/session-state.json` (mode 0600), written whole and renamed over the last one, so no database holds it."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

from stackshot.core import config as _cfg
from stackshot.core import nums as _nums
from stackshot.core import readonly as _ro
from stackshot.fleet import clients as _clients, liveness as _lv, owners as _owners, sessions_registry as _sr, vm_sessions as _vm
from stackshot.registry import agents as _registry_agents
from stackshot.service import agent_keys as _agent_keys
from stackshot.service import member_scope as _scope

# the wire shape: the names and the lists of values are here and nowhere else
VERB = "session-state"      # the /client/<verb> the VM calls
SCHEMA = 1
BODY_FIELDS = frozenset({"schema", "written", "sessions"})
SESSION_FIELDS = frozenset({"mode", "activity", "since", "window"})
OPTIONAL_FIELDS = frozenset({"helpers"})      # left out or null: the running helpers are not known (audit/agent_state.py `vm_read`)
HELPER_FIELDS = frozenset({"count", "items"})
HELPERS_MAX = 100
ITEMS_MAX = 20
_ITEM_ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,39}#[1-9][0-9]{0,8}")      # an item's shown id and nothing else: no free text gets in
MODES = ("default", "acceptEdits", "plan", "auto", "bypassPermissions", "dontAsk", "unknown")
ACTIVITIES = ("working", "idle", "asleep", "unknown")       # "unknown": a status the sender does not recognise
WINDOWS = ("none", "permission", "question", "startup", "other", "unknown")      # "startup": held at a window before its first turn; "unknown": a screen the sender could not read or did not recognise, never "none"

FILE = _vm.REPORT_FILE        # in <paths.state>
MAX_BYTES = 64_000
SESSIONS_MAX = 200
STALE_S = _vm.STALE_S       # a report older than this is shown as no report, never as what it last said
AHEAD_S = 300.0             # a stored report dated further than this ahead of the server's clock does not make another "older"
TIME_MAX = 1e11             # a time is epoch seconds, small enough to be drawn as a date
_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,99}")
_LOCK = threading.Lock()    # reading the stored reports and replacing the file are one step


def path() -> Path:
    return _cfg.state(FILE)


def _board() -> str:
    """The running board's name: `registry.agents.own_board()`, else `main` when the running config is the instance config (a server with no front door), else ""."""
    name = _registry_agents.own_board()
    if name:
        return name
    return "main" if os.path.realpath(_cfg.PATH) == os.path.realpath(os.path.expanduser(_cfg.INSTANCE_CONFIG)) else ""


def enabled() -> bool:
    """`[session_state] boards` is a list that holds this board's name; false for a missing table, any other type and a board with no name."""
    listed, name = _cfg.get("session_state", "boards"), _board()
    return bool(name) and isinstance(listed, list) and name in listed


def offered(token: str) -> bool:
    """Whether the route hands a request with the bearer `token` to this module: the board takes reports and the token is an agent key."""
    return enabled() and _agent_keys.is_key(token)


def _named(agent: str) -> str:
    """The VM `[session_state] vms` names for `agent`, "" with none: a table of agent name (in any case) to VM name, which the server's operator alone writes. No table, a value that is no text and two
    spellings of the agent's name name no VM."""
    table = _cfg.get("session_state", "vms")
    if not isinstance(table, dict):
        return ""
    found = [v for k, v in table.items() if k.casefold() == agent.casefold()]
    return found[0] if len(found) == 1 and isinstance(found[0], str) else ""


def vm_of(token: str) -> str:
    """The VM whose key `token` is, "" for any other key: it must be a working key of this board (`sign_in` refuses one whose record names another board) marked VM-held, and a member its record names must
    have the board. A key issued beside a VM's machine token (vm/keys.py) takes the VM from its record, and needs a member; `[session_state] vms` may not name another for it. Any other VM-held key names
    this server's own box in its record, so its VM is the one that table names, or none."""
    signed = _agent_keys.sign_in(token)
    if signed is None or not signed.vm_held:
        return ""
    try:
        entry = _agent_keys.live_entry(signed.agent)
    except _agent_keys.StoreError:
        return ""
    if not entry:
        return ""
    member = entry.get("member")
    if member and not _scope.has_board(str(member)):
        return ""
    named = _named(signed.agent)
    if "vm_token" not in entry:
        return named
    machine = str(entry.get("machine") or "")
    return machine if member and named in ("", machine) else ""


def too_large(length: Any) -> str:
    """The refusal (one line) for a body of `length` bytes (an int, or a Content-Length header's text), "" when it is within `MAX_BYTES` or cannot be read as a length."""
    try:
        n = int(length)
    except (TypeError, ValueError):
        return ""
    return f"the body is {n} bytes, over the {MAX_BYTES}-byte limit" if n > MAX_BYTES else ""


def _time(v: Any) -> float | None:
    t = _nums.finite_or_none(v, TIME_MAX)
    return t if t is not None and t > 0 else None


def _helpers(v: Any) -> dict[str, Any] | None:
    """The `helpers` value as stored, None for one that is not the shape."""
    if not isinstance(v, dict) or set(v) != HELPER_FIELDS or type(v["count"]) is not int or not 0 <= v["count"] <= HELPERS_MAX:
        return None
    items = v["items"]
    if not isinstance(items, list) or len(items) > ITEMS_MAX or not all(isinstance(i, str) and _ITEM_ID.fullmatch(i) for i in items):
        return None
    return {"count": v["count"], "items": list(items)}


def validate(body: Any) -> tuple[dict[str, Any] | None, str]:
    """(the report to store, "") or (None, the one-line reason the whole body is refused). No reason repeats what was sent."""
    if not isinstance(body, dict) or set(body) != BODY_FIELDS:
        return None, "the body is an object of exactly: " + ", ".join(sorted(BODY_FIELDS))
    if type(body["schema"]) is not int or body["schema"] != SCHEMA:
        return None, f"schema = {SCHEMA}"
    written = _time(body["written"])
    if written is None:
        return None, "written = the epoch second the report was made"
    sessions = body["sessions"]
    if not isinstance(sessions, dict) or len(sessions) > SESSIONS_MAX:
        return None, f"sessions = an object of at most {SESSIONS_MAX} session names"
    out: dict[str, Any] = {}
    for name, s in sessions.items():
        if not _NAME.fullmatch(name):
            return None, "a session name is 1 to 100 letters, digits, `.`, `_` or `-`"
        if not isinstance(s, dict) or set(s) - OPTIONAL_FIELDS != SESSION_FIELDS:
            return None, "a session is an object of exactly: " + ", ".join(sorted(SESSION_FIELDS)) + " (and optionally " + ", ".join(sorted(OPTIONAL_FIELDS)) + ")"
        for key, words in (("mode", MODES), ("activity", ACTIVITIES), ("window", WINDOWS)):
            if s[key] not in words:
                return None, f"{key} = " + " | ".join(words)
        since = None if s["since"] is None else _time(s["since"])
        if since is None and s["since"] is not None:
            return None, "since = an epoch second, or null when it is not known"
        out[name] = {"mode": s["mode"], "activity": s["activity"], "since": since, "window": s["window"]}
        if s.get("helpers") is not None:
            helpers = _helpers(s["helpers"])
            if helpers is None:
                return None, f'helpers = {{"count": 0 to {HELPERS_MAX}, "items": at most {ITEMS_MAX} ids as <board>#<n>}}, or null'
            out[name]["helpers"] = helpers
    return {"written": written, "sessions": out}, ""


def _held_elsewhere(machine: str) -> set[str]:
    """The case-folded names a session live on a machine other than `machine` goes by: a row that is not gone (a sleeper is not), under a name no release gives to `machine`."""
    state = _clients.load()
    mine = (state["machines"].get(machine) or {}).get("letter")
    given = {name for name, pin in state.get("released", {}).items() if pin.get("to") == machine}
    return {str(row.get("name") or "").casefold() for row in (*state["sessions"].values(), *_sr._sessions_index().values())
            if _lv.running(row) and not (mine and row.get("machine") == mine)} - given


def _load() -> dict[str, dict[str, Any]]:
    """The stored reports by VM name; {} for no file, or one that does not read."""
    try:
        machines = json.loads(path().read_text(encoding="utf-8"))["machines"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    return machines if isinstance(machines, dict) else {}


def _write(machines: dict[str, dict[str, Any]]) -> None:
    """The file whole to a temporary file beside it (mode 0600), then renamed over it."""
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.tmp")      # one name, written under _LOCK: a crashed write's leftover is removed by the next
    tmp.unlink(missing_ok=True)
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            os.fchmod(f.fileno(), 0o600)      # whatever the umask says
            f.write(json.dumps({"schema": SCHEMA, "machines": machines}, separators=(",", ":")))
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


def post(machine: str, body: Any) -> tuple[int, dict[str, Any]]:
    """(status, JSON) for the report of the VM `machine` (from its key): 200 `{ok, sessions}`, 200 `{ok, ignored: "older"}`, 400 for a body it refuses, 503 when it cannot be written. `sessions` counts the names sent, those left out too."""
    if _ro.is_read_only():
        return 503, {"error": _ro.REFUSAL}
    report, why = validate(body)
    if report is None:
        return 400, {"error": why}
    sent, elsewhere = len(report["sessions"]), _held_elsewhere(machine)
    report["sessions"] = {n: s for n, s in report["sessions"].items() if n.casefold() not in elsewhere}
    with _LOCK:
        machines = _load()
        now = time.time()
        held = _time((machines.get(machine) or {}).get("written"))
        if held is not None and report["written"] < held <= now + AHEAD_S:
            return 200, {"ok": True, "ignored": "older"}
        machines[machine] = {**report, "received": now}
        try:
            _write(machines)
        except OSError as e:
            return 503, {"error": f"the report could not be written ({e.__class__.__name__}); the last one stays"}
    return 200, {"ok": True, "sessions": sent}


def read_by(who: str) -> bool:
    """Whether the signed-in identity `who` is shown the reports: the board takes them and `who` is its owner's own sign-in, never an agent's key or a machine token."""
    return bool(who) and not who.startswith((_scope.AGENT, _scope.MACHINE)) and enabled() and _scope.is_board_owner(who)


def reported() -> dict[str, dict[str, Any]]:
    """Each reporting VM's machine letter → {"at", "sessions"}: when its newest report was made (never later than when it arrived), and case-folded session name → that report's word on it, with the `name` as sent."""
    seen = _clients.load()["machines"]
    out: dict[str, dict[str, Any]] = {}
    for machine, report in _load().items():
        letter = (seen.get(machine) or {}).get("letter")
        if not letter:
            continue
        out[letter] = {"at": min(report["written"], report["received"]), "sessions": {name.casefold(): {**s, "name": name} for name, s in report["sessions"].items()}}
    return out


def known_vms() -> dict[str, tuple[str, str]]:
    """Case-folded agent name → (the name, its VM's machine letter), for each agent the server records a VM for, report or none. A key issued beside a VM's token names it, else `[session_state] vms`;
    an ownership record (fleet/owners.py) stands over both, and one naming a machine that is no VM leaves the agent out. A VM is a machine one of those two or a stored report names."""
    table = _cfg.get("session_state", "vms")
    named = {str(k).casefold(): (str(k), v) for k, v in table.items() if isinstance(v, str) and v} if isinstance(table, dict) else {}
    try:
        for key in _agent_keys.listing():
            entry = _agent_keys.live_entry(str(key["agent"]))
            if entry and "vm_token" in entry and entry.get("machine"):
                named[str(key["agent"]).casefold()] = (str(key["agent"]), str(entry["machine"]))
    except _agent_keys.StoreError:
        pass                                   # a key store that does not read names no VM
    vms = {machine for _, machine in named.values()} | set(_load())
    for folded, (name, _) in list(named.items()):
        if (owner := _owners.owner(name)):
            named[folded] = (name, owner)
    for name, record in _owners.listing("")[1].get("owners", {}).items():      # no records when they cannot be read
        if record["state"] == "owned":
            named.setdefault(name.casefold(), (name, record["machine"]))
    seen = _clients.load()["machines"]
    return {folded: (name, seen[machine]["letter"]) for folded, (name, machine) in named.items() if machine in vms and (seen.get(machine) or {}).get("letter")}
