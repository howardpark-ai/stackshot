"""outside_reads.py: what sessions and jobs outside the server used to take straight from the server's folders, served by the client API.

  GET /client/{what}    `READS`: the key list, the event feed, message and routing rows without text, the delivery export, the brain records, the board list, the item ids, the source files of the
                        panel check, whether the item lock is held and a person's autonomy levels
  POST /client/{what}   `WRITES`: approve a caller key, mint a plain machine token, and the delivery export asked at further times

Who is served: a machine token that is not held to what is its own (service/member_scope.py `restricted`), of this board only (a token is per board). The two instance-wide reads (boards, brains) are
served only to a token that names an admin of the instance. The two that hand out access (keys-approve, client-mint) also want that token to be an `--operations` one, and the board to be that admin's own:
a personal board with no other member. A shared board, or one with a second member, hands out nothing over the API, whatever order its members are in. Every refused call of those two has its own line
on the access log.

Never text of a message or a notice, never a key or a hash. Imports point down only: never web/."""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import os
import re
import socket
import time
from pathlib import Path
from typing import Any

from fastmcp.exceptions import ToolError

from stackshot.anchors import event_log as _event_log
from stackshot.core import access_log as _access
from stackshot.core import autonomy as _autonomy
from stackshot.core import behind_door_settings as _door
from stackshot.core import boards as _boards
from stackshot.core import brain_records as _brain_records
from stackshot.core import config as _cfg
from stackshot.core import instance as _inst
from stackshot.core import members as _members
from stackshot.core import personal_job as _personal_job
from stackshot.core import readonly as _ro
from stackshot.fleet import caller_keys as _caller_keys
from stackshot.fleet import client as _client
from stackshot.fleet import clients as _clients
from stackshot.github import ghsync as _gh
from stackshot.model import pr_ref as _pr_ref
from stackshot.model.ids import _norm_id
from stackshot.registry import brains as _brains
from stackshot.service import agent_keys as _agent_keys
from stackshot.service import decision_time as _decision_time
from stackshot.service import member_scope as _scope
from stackshot.service import messaging as _messaging
from stackshot.service import pr_link as _pr_link
from stackshot.model.item import meta_of
from stackshot.service import released_live as _rlive
from stackshot.service import vm_github as _vm_github

READS = ("keys-list", "events", "message-log", "routing-log", "delivery", "brains", "boards", "item-ids", "panel-status", "item-lock", "autonomy")
WRITES = ("keys-approve", "client-mint", "delivery-points")
EVENTS_MAX = 8 * 1024 * 1024        # the most bytes of the event feed one call answers
_DAYS_MAX = 400
_NAME_MAX = 100                     # bytes of a name minted here: its token file and temporary file take more, and a file name holds 255
_INSTANCE_WIDE = ("boards", "brains")
ACCESS = ("keys-approve", "client-mint")      # the writes that hand out access
_LIVE = re.compile(r"PR (?:(\S+?)#|#)?(\d+) live \d\d:\d\d \(")
_PULL = re.compile(r"https://github\.com/([^/]+/[^/]+)/pull/(\d+)")


class _No(Exception):
    def __init__(self, status: int, why: str, reason: str = "", detail: dict[str, Any] | None = None) -> None:
        super().__init__(why)
        self.status = status
        self.reason = reason            # what the access log calls this refusal of an access write
        self.detail = detail or {}      # names only, never a token or a key


def _refuse(machine: str, what: str, reason: str, why: str) -> _No:
    """A refused read, on the access log (rate limited)."""
    _access.refusal("client_access_refused", reason=reason, actor=_scope.MACHINE + machine, board=_door.settings().board, tool=what)
    return _No(403, why, reason)


def log_refused(machine: str, what: str, status: int, reason: str, detail: dict[str, Any] | None = None) -> None:
    """One access log line for one refused call of an access write (`ACCESS`): never rate limited."""
    _access.event("client_access_refused", "refused", actor=_scope.MACHINE + machine, board=_door.settings().board, reason=reason, tool=what, detail={**(detail or {}), "status": status})


def _instance_admin(machine: str) -> _members.Person | None:
    """The member the token of `machine` names, when that member is on this board and is an admin of the instance."""
    record = _client._clients().get(machine)
    member = str(record.get("member") or "") if isinstance(record, dict) else ""
    person = _scope.person(member) if member else None
    return person if person is not None and _scope._runs_instance(person) else None


def _may_read(machine: str, what: str) -> None:
    if _scope.restricted(_scope.MACHINE + machine):
        raise _refuse(machine, what, "held_member", f"{what} shows the whole board's: not for a member's machine token")
    if what in _INSTANCE_WIDE and _instance_admin(machine) is None:
        raise _refuse(machine, what, "not_instance_admin", f"{what} is the whole instance's: it wants the token of an instance admin (client.py mint <name> --rotate --member <admin>, on the server)")


def _admin_member(machine: str) -> str:
    """The member an access write is made for: the token is an `--operations` one naming an instance admin, and this is that admin's own board (personal, with no other member)."""
    person = _instance_admin(machine)
    if person is None or _client._clients()[machine].get("operations") is not True:
        raise _No(403, "this wants the operations token of an instance admin (client.py mint <name> --rotate --member <admin> --operations, on the server)", "not_admin_token")
    if _cfg.board_kind() != "personal" or [p.name for p in _members.members()] != [person.name]:
        raise _No(403, "access is handed out over the API only on the admin's own personal board, with no other member: do this one on the server", "not_own_board")
    return person.name


# ---- the reads

def _keys_list(_key: str) -> dict[str, Any]:
    return {"keys": _caller_keys.listing(), "agents": _agent_keys.listing()}


def _events(key: str) -> bytes:
    """`key` is "" or "<inode>:<offset>". The first line is "<inode> <size> <start>", then the file's bytes from `start`: the given offset, or 0 when the inode differs or the file is shorter. With no key
    only the first line is answered, `start` at the end of the file."""
    saved = None
    if key:
        m = re.fullmatch(r"(-1|\d{1,20}):(\d{1,20})", key)
        if not m:
            raise _No(400, 'key = "<inode>:<offset>"')
        saved = int(m[1]), int(m[2])
    try:
        f = open(_event_log.path(), "rb")
    except FileNotFoundError:
        raise _No(404, "no event feed") from None
    with f:
        st = os.fstat(f.fileno())
        if saved is None:
            return f"{st.st_ino} {st.st_size} {st.st_size}\n".encode()
        start = saved[1] if saved[0] == st.st_ino and saved[1] <= st.st_size else 0
        f.seek(start)
        return f"{st.st_ino} {st.st_size} {start}\n".encode() + f.read(EVENTS_MAX)


def _since(key: str) -> float:
    if not key:
        return 0.0
    try:
        return dt.datetime.fromisoformat(key.replace("Z", "+00:00")).timestamp()
    except ValueError:
        raise _No(400, "key = an ISO time") from None


def _stamp(value: Any) -> float:
    """A row's time as epoch seconds: the router writes a number, the message log an ISO text."""
    if isinstance(value, (int, float)):
        return float(value)
    return dt.datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()


def _rows(path: Path, stamp: str, fields: tuple[str, ...], since: float) -> list[dict[str, Any]]:
    """The `fields` of each JSON line of `path` whose `stamp` is at or after `since`. A line that does not read, or a file that is not there, gives nothing."""
    out: list[dict[str, Any]] = []
    try:
        f = open(path, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return out
    with f:
        for line in f:
            try:
                row = json.loads(line)
                if since and _stamp(row[stamp]) < since:
                    continue
                out.append({k: row[k] for k in fields if k in row})
            except (ValueError, KeyError, TypeError):
                continue
    return out


def _message_log(key: str) -> dict[str, Any]:
    return {"rows": _rows(Path(_messaging.MSG_LOG), "t", ("t", "from", "to", "outcome"), _since(key))}


def _routing_log(key: str) -> dict[str, Any]:
    since = _since(key)
    return {"rows": [r for p in sorted(_cfg.state("routing").glob("*.jsonl")) for r in _rows(p, "ts", ("ts", "kind", "to", "ruling", "reminder", "batch"), since)]}


def _days(value: Any) -> float:
    try:
        days = float(value or 14)
    except (TypeError, ValueError):
        raise _No(400, "days = a number") from None
    if not 0 < days <= _DAYS_MAX:
        raise _No(400, f"days = more than 0, at most {_DAYS_MAX}")
    return days


def _store() -> Path:
    return Path(_cfg.path("paths", "store")).expanduser()


def _delivery(key: str) -> dict[str, Any]:
    """The finished items' figures (service/decision_time.py) of the last `key` days, each with its live lines, what ties it to pull requests and its public-safe name."""
    store = _store()
    rows, left = _decision_time.collect(store, time.time(), _days(key), _rlive.own_repo())      # a bare "PR #n" live line is this checkout's, as in tools/decision_time_report.py
    anchored: dict[str, set[str]] = {}
    for entries in json.loads((store / "anchors.json").read_text(encoding="utf-8")).values():
        for e in entries:
            m = _PULL.match(str(e.get("url") or ""))
            if m:
                for g in [*(e.get("items") or []), *(e.get("linked") or [])]:
                    anchored.setdefault(str(g), set()).add(f"{m[1]}#{m[2]}")
    name_key = _pr_link.key(create=False)
    for r in rows:
        gid = _norm_id(r["item"])
        meta = meta_of(json.loads((store / gid[0] / (gid[1:] + ".json")).read_text(encoding="utf-8")))
        told = [str(x)[len("merged "):] for x in (meta.get("released_told") or []) if str(x).startswith("merged ")]
        r["live_lines"] = [[m[1] or "", int(m[2]), e.get("at")] for e in (meta.get("timeline") or []) if e.get("by") == _inst.NAME
                           for m in [_LIVE.match(str(e.get("text") or ""))] if m]
        r["ties"] = {"live_seen": list(meta.get("live_seen") or []), "merged": list(meta.get("merged_seen") or []) + told, "anchor": sorted(anchored.get(gid, ()))}
        r["bx"] = _pr_ref.token(name_key, gid) if name_key else ""
    return {"rows": rows, "left_out": left, "key_read": bool(name_key)}


def _brain_list(_key: str) -> list[dict[str, Any]]:
    """The records as `stackshot brains list --json` prints them: a member whose name is an address is named without it."""
    with _brain_records.open_registry() as conn:
        records = _brains.rows(conn)
    for r in records:
        r["owners"] = [_personal_job.shown(o) for o in r["owners"]]
    return records


def _board_list(_key: str) -> dict[str, Any]:
    found, skipped = _boards.listing()
    return {"boards": [b.name for b in found], "unreadable": [name for name, _why in skipped]}


def _item_ids(_key: str) -> dict[str, Any]:
    return {"items": sorted(_gh.shown(p.parent.name + p.stem) for p in _store().glob("*/*.json"))}


def _source(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001  (the panel check reports which file does not read)
        return {"_unreadable": f"{path.name}: {e.__class__.__name__}"}


def _panel_status(_key: str) -> dict[str, Any]:
    fleet = _cfg.state("clients", "fleet")
    try:
        commit = _cfg.state("clients", "advertised-commit").read_text(encoding="utf-8").strip()
    except OSError:
        commit = ""
    return {"versions": _source(_cfg.state("site", "versions.json")), "status": _source(_cfg.state("anchor-hub", "status.json")), "commit": commit,
            "machines": {d.name: _source(d / "machine.json") for d in sorted(fleet.iterdir()) if (d / "machine.json").is_file()} if fleet.is_dir() else {},
            "checkins": {k: {"fleet": m.get("fleet"), "puller": m.get("puller")} for k, m in _clients.load()["machines"].items() if isinstance(m, dict)}}


def _item_lock(_key: str) -> dict[str, Any]:
    """Whether a write of an item holds the item lock now: a shared flock that is not waited for, let go at once."""
    try:
        fd = os.open(_cfg.state("item.lock"), os.O_RDONLY)
    except FileNotFoundError:
        return {"held": False}
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return {"held": True}
    finally:
        os.close(fd)
    return {"held": False}


def _autonomy_levels(key: str) -> dict[str, Any]:
    """The level of every kind of action for the member `key`, the board's owner with none. Read as `stackshot autonomy` reads it (core/autonomy.py): every gap reads hand-on."""
    owner = _members.first()
    person = key.strip() or (owner.name if owner.declared else "")
    found = _members.person_of(person)
    return {"person": found.name if found is not None else person, "levels": _autonomy.table(person)}


_SERVE = {"keys-list": _keys_list, "events": _events, "message-log": _message_log, "routing-log": _routing_log, "delivery": _delivery, "brains": _brain_list,
          "boards": _board_list, "item-ids": _item_ids, "panel-status": _panel_status, "item-lock": _item_lock, "autonomy": _autonomy_levels}


def read(what: str, key: str, machine: str) -> tuple[int, str, bytes | str]:
    """One of `READS` for the token of `machine` -> (status, content type, body)."""
    try:
        _may_read(machine, what)
        out = _SERVE[what](key)
    except _No as e:
        return e.status, "text/plain; charset=utf-8", str(e)
    except (_brain_records.Unavailable, _caller_keys.KeysFileError, _agent_keys.StoreError, OSError, ValueError) as e:
        return 503, "text/plain; charset=utf-8", f"{what} cannot be read: {e.__class__.__name__}"
    if isinstance(out, bytes):
        return 200, "application/octet-stream", out
    return 200, "application/json", json.dumps(out)


# ---- the writes

def _keys_approve(machine: str, body: dict[str, Any]) -> dict[str, Any]:
    member = _admin_member(machine)
    prefix = str(body.get("prefix") or "").strip()
    fp, entry = _caller_keys.approve(prefix)
    if not fp:
        raise _No(404, "no one pending key starts with that (at least 8 hex characters; keys-list shows them)", "no_pending_key")
    _access.event("client_key_approved", actor=_scope.MACHINE + machine, account=member, board=_door.settings().board,
                  detail={"key": _caller_keys.short(fp), "sender": str(entry.get("sender", ""))})
    return {"approved": _caller_keys.short(fp), "sender": entry.get("sender", ""), "label": entry.get("label", ""), "grants": list(_caller_keys.grants(str(entry.get("sender", ""))))}


def _client_mint(machine: str, body: dict[str, Any]) -> dict[str, Any]:
    """A plain machine token under a name that holds none: no member, no mark, never a replacement. The token is in this answer alone."""
    member = _admin_member(machine)
    name = str(body.get("name") or "").strip()
    if name in (".", "..") or len(name.encode(errors="replace")) > _NAME_MAX:      # before anything is written: a name whose token file cannot be made would stay taken
        raise _No(400, f"name = its fleet name, at most {_NAME_MAX} bytes, and not . or ..", "bad_name")
    if name.endswith(_cfg.REVIEW_KEY_SUFFIX):      # a reviewer's key writes what a release trusts: no token over the API may make one
        raise _No(403, "a reviewer's key is minted on the server box only", "reviewer_key", {"name": name})
    if _vm_github.job_key(name):      # a job account's key fetches GitHub tokens: the same rule
        raise _No(403, "a job account's key is minted on the server box only", "job_key", {"name": name})
    if name and name == str(_cfg.WEB_PAGE_TOKEN.value() or "").strip():      # that name opens calls of its own (web/member_reach.py): no token over the API may take it
        raise _No(403, "the page token is minted on the server box only", "page_token", {"name": name})
    if name.endswith(_cfg.DEPLOYER_KEY_SUFFIX):      # ... and a deployer's writes what a VM's queue trusts
        raise _No(403, "a deployer's key is minted on the server box only", "deployer_key", {"name": name})
    with _client.RECORD_LOCK:      # the name is still free when `mint` writes
        try:
            held = json.loads(Path(_client.CLIENTS).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise _No(503, "the clients file does not read: nothing was minted", "clients_unreadable") from None
        if not isinstance(held, dict):
            raise _No(503, "the clients file does not read: nothing was minted", "clients_unreadable")
        if name in held:
            raise _No(409, f"{name} already holds a token: rotate it on the server, or pick another name", "name_taken", {"name": name})
        if name == socket.gethostname():
            raise _No(409, "that is the server's own name: its token is not replaced over the API", "server_name", {"name": name})
        try:
            path = _client.mint(name)
        except _client.FormerName as e:
            raise _No(409, str(e), "former_name", {"name": name}) from None
        except ValueError as e:
            raise _No(400, str(e), "bad_name") from None
        with open(path, encoding="utf-8") as f:
            token = f.read().strip()
    _access.event("client_token_minted", actor=_scope.MACHINE + machine, account=member, board=_door.settings().board, detail={"name": name})
    return {"name": name, "token": token}


def _delivery_points(machine: str, body: dict[str, Any]) -> dict[str, Any]:
    """{days, points: {"<item>[ <repo>]": [times]}} -> {points: {the same key: [[minutes, parked minutes] up to each time]}}, for the items of the delivery read."""
    _may_read(machine, "delivery")
    asked = body.get("points")
    if not (isinstance(asked, dict) and all(isinstance(ts, list) and all(isinstance(t, (int, float)) for t in ts) for ts in asked.values())):
        raise _No(400, 'points = {"<item>[ <repo>]": [times as epoch seconds]}')
    ids: dict[str, str] = {}
    wanted: dict[str, list[float]] = {}
    for key, ts in asked.items():
        try:
            ids[key] = _norm_id(str(key).split(" ")[0])
        except ToolError:      # no item of this board is written that way: it is left out, as an item outside the export is
            continue
        wanted.setdefault(ids[key], []).extend(ts)
    rows, _left = _decision_time.collect(_store(), time.time(), _days(body.get("days")), points=wanted)
    answered = {g: dict(zip(wanted[g], r["points"])) for r in rows if (g := _norm_id(r["item"])) in wanted}
    return {"points": {key: [answered[g][t] for t in asked[key]] for key, g in ids.items() if g in answered}}


_TAKE = {"keys-approve": _keys_approve, "client-mint": _client_mint, "delivery-points": _delivery_points}


def write(what: str, machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """One of `WRITES` for the token of `machine` -> (status, JSON)."""
    try:
        if _ro.is_read_only() and what != "delivery-points":
            raise _No(503, _ro.REFUSAL, "read_only")
        return 200, _TAKE[what](machine, body)
    except _No as e:
        if what in ACCESS:
            log_refused(machine, what, e.status, e.reason, e.detail)
        return e.status, {"error": str(e)}
    except (_caller_keys.KeysFileError, OSError) as e:
        if what in ACCESS:
            log_refused(machine, what, 503, "error", {"error": e.__class__.__name__})
        return 503, {"error": f"{what} could not be done: {e.__class__.__name__}"}
