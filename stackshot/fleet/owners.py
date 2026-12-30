"""owners.py: which machine may run each session, when a fleet's sessions can run on more than one machine.

One record per session NAME (a name is unique across the fleet's machines): {"machine", "epoch", "state", "at"}. `machine` is the name of a machine token, taken from the token of the call, never from a body. `epoch` starts at 1
and only rises: every change adds 1. `claim` makes a record for a name that has none; it and `rename`, which moves a record to such a name, are for a sala machine only ([fleet] sala_machines). A record that exists is changed only by compare-and-set from the machine that owns it (`set`, `rename`: the caller names the epoch it saw), or by `takeover`.
`takeover` gives a record to the calling sala machine, at the epoch it saw, while the recorded machine is not reporting (the route judges that: clients.takeover_block). The record then holds `by` "takeover", `from`, and `lost`: every machine a takeover took it from, with the name it knew the session by. A later `set`, `rename` or `takeover` keeps each one until the record is that machine's again.
`release` drops a record that is still at epoch 1 (claimed, never moved or renamed), by its owner: a claim whose session was never made. A record that has moved is never dropped, so its epoch never starts again.
There is no lease and no expiry. `state` "owned": the owner may start the session and its waiting lines are handed to it alone. "moving": neither is true of any machine, and the lines wait.
A session with no record is not affected: a fleet that claims none is served as before.

The file is `<paths.state>/owners.json` (mode 0600), written whole and renamed into place under `owners.lock`. A file that is there but cannot be read refuses every change and every read, and holds every line back:
it is never taken for an empty one."""
from __future__ import annotations

import json
import logging
import os
import time
from typing import Any, Callable, Collection

from stackshot.core import config as _cfg
from stackshot.core import flock as _flock

VERB = "owner"          # POST /client/owner
READ = "owners"         # GET /client/owners
FILE = "owners.json"    # in <paths.state>
STATES = ("owned", "moving")
NAME_MAX = 128
REASON_MAX = 300
MARKS = ("by", "from")      # who last took a record over, and from whom

log = logging.getLogger("stackshot.owners")


class Unreadable(Exception):
    """The records file is there and cannot be read as records."""


def _record_ok(r: Any) -> bool:
    return isinstance(r, dict) and isinstance(r.get("machine"), str) and bool(r["machine"]) and type(r.get("epoch")) is int and r.get("state") in STATES


def _load() -> dict[str, dict[str, Any]]:
    try:
        raw = _cfg.state(FILE).read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as e:
        raise Unreadable(e.__class__.__name__) from None
    try:
        owners = json.loads(raw)["owners"]
        if not (isinstance(owners, dict) and all(_record_ok(r) for r in owners.values())):
            raise ValueError
    except (ValueError, TypeError, KeyError, RecursionError):
        raise Unreadable("not the records' form") from None
    return owners


def _save(owners: dict[str, dict[str, Any]]) -> None:
    path = _cfg.state(FILE)
    tmp = path.with_name(f".{FILE}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"owners": owners}, f, indent=1, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    folder = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


def _locked():
    return _flock.held(_cfg.state("owners.lock"), mode="a")


def _name(value: Any) -> str:
    """`value` as a session name, "" when it is none."""
    return value if isinstance(value, str) and 0 < len(value) <= NAME_MAX and value == value.strip() and value.isprintable() else ""


def _lost(rec: dict[str, Any], *out: str) -> list[dict[str, str]]:
    """The machines a takeover took the record from, each with the name it knew the session by, less those in `out`."""
    return [e for e in rec.get("lost", []) if e["machine"] not in out]


def _marks(rec: dict[str, Any], to: str) -> dict[str, Any]:
    """What a record set to `to` keeps of its takeovers. A machine leaves `lost` only once the record is its own again."""
    kept = {} if to == rec.get("from") else {k: rec[k] for k in MARKS if k in rec}
    if lost := _lost(rec, to):
        kept["lost"] = lost
    return kept


def why_of(body: dict[str, Any]) -> str:
    """The reason of a takeover as it is logged: one line, "" for none."""
    value = body.get("reason")
    return " ".join(value.split())[:REASON_MAX] if isinstance(value, str) else ""


def owner(name: str) -> str:
    """The machine that owns the session `name` (a record in state "owned"), "" for none or records that cannot be read."""
    try:
        r = _load().get(name)
    except Unreadable:
        return ""
    return r["machine"] if r and r["state"] == "owned" else ""


def moved(name: str) -> bool:
    """Whether the record of `name` has been changed since its claim (`set` or `rename`, by its owner or the server's operator)."""
    try:
        r = _load().get(name)
    except Unreadable:
        return False
    return bool(r) and r["epoch"] > 1


def stamp() -> tuple[int, int, int] | None:
    """A cheap value that differs once the records `deliverable` reads were rewritten (inbox.stamp's counterpart for them)."""
    try:
        st = _cfg.state(FILE).stat()
        return st.st_ino, st.st_mtime_ns, st.st_size
    except OSError:
        return None


def deliverable(machine: str, live: dict[str, str]) -> dict[str, str]:
    """Of the sessions a machine reports (uuid → name), those whose lines it may be handed: a name with no record, or one this machine owns in state "owned". Records that cannot be read: none."""
    try:
        owners = _load()
    except Unreadable as e:
        log.error("owners: %s cannot be read (%s); no line is handed out until it can", FILE, e)
        return {}
    return {u: n for u, n in live.items() if (r := owners.get(n)) is None or (r["machine"] == machine and r["state"] == "owned")}


def listing(machine: str) -> tuple[int, dict[str, Any]]:
    """(status, body) of `GET /client/owners`: the caller's machine name and every record."""
    try:
        return 200, {"machine": machine, "owners": _load()}
    except Unreadable:
        return 503, {"error": "the ownership records cannot be read"}


def change(machine: str, body: dict[str, Any], machines: Collection[str], takeover_block: Callable[[str, str], str] | None = None) -> tuple[int, dict[str, Any]]:
    """(status, body) of `POST /client/owner` from `machine` (the token's). `machines`: the sala machines, the only names that may claim or rename a record or have one set to them (each holds a token and is not a member's).
    `takeover_block(name, holder)`: why `holder`'s record of `name` may not be taken now, "" when it may; with none given no record is taken.
    {"op": "takeover", "name", "epoch", "reason"} | {"op": "claim", "name"} | {"op": "set", "name", "epoch", "to", "state"} | {"op": "rename", "name", "epoch", "new"} | {"op": "release", "name", "epoch"}. 409 carries the record as it stands."""
    op, name = body.get("op"), _name(body.get("name"))
    if op not in ("claim", "set", "rename", "release", "takeover") or not name:
        return 400, {"error": "op = claim | set | rename | release | takeover, name = the session's name"}
    to, state, new = body.get("to"), body.get("state", "owned"), _name(body.get("new"))
    if op == "set" and (not isinstance(to, str) or to not in machines or state not in STATES):
        return 400, {"error": "to = a machine listed in [fleet] sala_machines that holds a token and is not a member's, state = " + " | ".join(STATES)}
    if op == "rename" and (not new or new == name):
        return 400, {"error": "new = the session's new name"}
    if op == "takeover" and not why_of(body):
        return 400, {"error": "reason = why the session is taken over"}
    if op in ("claim", "rename", "takeover") and machine not in machines:     # the ops that take a name the caller does not own
        return 403, {"error": "the ownership record accepts claims, renames and takeovers from sala machines only ([fleet] sala_machines)"}
    with _locked():
        try:
            owners = _load()
        except Unreadable:
            return 503, {"error": "the ownership records cannot be read; nothing is changed"}
        rec = owners.get(name)

        def refused(why: str) -> tuple[int, dict[str, Any]]:
            return 409, {"error": why, "record": rec}

        stands = f"'{name}' is owned by {rec['machine']} ({rec['state']}, epoch {rec['epoch']})" if rec else f"'{name}' has no ownership record"
        if op == "claim":
            if rec is not None:
                if rec["machine"] != machine or rec["state"] != "owned":
                    return refused(stands)
                return 200, {"ok": True, "name": name, "record": rec}
            new, rec = name, {"machine": machine, "epoch": 1, "state": "owned"}
        elif op == "takeover":
            if rec is not None and rec["machine"] == machine and rec["state"] == "owned":
                return 200, {"ok": True, "name": name, "record": rec}
            if rec is None or type(body.get("epoch")) is not int or body["epoch"] != rec["epoch"]:
                return refused(stands)
            why = takeover_block(name, rec["machine"]) if takeover_block else "no takeover is judged here"
            if why:
                return refused(f"{stands}: {why}")
            was = rec["machine"]
            owners[name] = {"machine": machine, "epoch": rec["epoch"] + 1, "state": "owned", "at": int(time.time()), "by": "takeover", "from": was,
                            "lost": [*_lost(rec, machine, was), {"machine": was, "name": name}]}
            _save(owners)
            return 200, {"ok": True, "name": name, "record": owners[name], "from": was}
        else:
            if rec is None or rec["machine"] != machine or type(body.get("epoch")) is not int or body["epoch"] != rec["epoch"]:
                return refused(stands)
            if op == "release":
                if rec["epoch"] != 1:
                    return refused(f"{stands}: moved or renamed since it was claimed, so it is not released")
                del owners[name]
                _save(owners)
                return 200, {"ok": True, "name": name, "record": None}
            if op == "set":
                new, rec = name, {**_marks(rec, to), "machine": to, "epoch": rec["epoch"] + 1, "state": state}
            else:
                if new in owners:
                    return refused(f"'{new}' already has an ownership record")
                rec = {**owners.pop(name), "epoch": rec["epoch"] + 1}
        owners[new] = {**rec, "at": int(time.time())}
        _save(owners)
        return 200, {"ok": True, "name": new, "record": owners[new]}


def check() -> None:
    """Raises Unreadable when the records file is there and cannot be read."""
    _load()


def reassign(name: str, to: str) -> str:
    """The server operator's move of a record to `to`, whoever owns it (tools/release_session.py): the epoch rises as on every change. → the machine it named
    before; "" when there is no record or it names `to` already, and nothing is written. Raises Unreadable."""
    with _locked():
        owners = _load()
        rec = owners.get(name)
        if rec is None or rec["machine"] == to:
            return ""
        was = rec["machine"]
        owners[name] = {**_marks(rec, to), "machine": to, "epoch": rec["epoch"] + 1, "state": "owned", "at": int(time.time())}
        _save(owners)
    return was
