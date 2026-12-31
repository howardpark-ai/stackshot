"""agent_key_store.py: the per-agent key store of a board. One key per agent name, kept only as a hash, issued and revoked by the launcher through `stackshot/tools/agent_keys.py`.

The only reader on a request path is service/agent_keys.py: `verify` (the header of a direct call, which only logs what it finds) and `sign_in` (a bearer key, which signs the agent in), through `entry_for_key` and `holds`.

File `<paths.state>/agent-keys.json`, mode 0600, written whole to a temporary file beside it and renamed over it (never half of one). One entry per agent, keyed by the case-folded name:

    {"schema": 1, "keys": {"<name>": {"agent": "<name>", "board": "<board>", "created": <epoch seconds>, "machine": "<host>", "session": "<permanent id>", "others": {"<permanent id>": <bool>}, "sha256": "<hex of sha256(key)>", "waiting": true, "held": true, "stopped": <epoch seconds>, "member": "<member>", "side": "front" | "back", "mark": "ordinary" | "vm-held", "vm_token": "<hex>", "tied_vm": "<VM>", "tied_vm_token": "<hex>"}}}

`mark` is what the issuing side says the key is (`issue` refuses without it): "vm-held" is a key held inside a VM, which the server limits (service/vm_held.py). Only `issue` writes it, so the key's holder cannot change it.
Keys issued before the mark existed carry none: an unmarked entry counts as ordinary only when its `created` is earlier than the time in `agent-keys-marks-since`, a file beside the store written once by the first code that reads it
(were it lost, it is written again no later than the earliest marked key). Every other entry, and one whose `mark` is no known word, is refused (`mark_of`), so a mark that a rewrite or a restore dropped never turns a key into an old one.

`member` marks the key as that member's own agent (vm/keys.py, or `tools/agent_keys.py issue AGENT --member`): service/member_scope.py (through agent_keys) holds such a key to that member's own sessions, and at the front door
it also reaches the personal brain of its board whose one member that is, while the agent is still theirs (agent_keys `sign_in`). An issue that names no member keeps it; only `revoke` drops it.
`side` marks a member's VM key as the key of that member's cos front or cos back (vm/keys.py alone writes it): service/member_scope.py `vm_pair` lets the two write to each other and `own_back` lets the member write to the back one. An issue that names none drops it.

`vm_token` (vm/keys.py) ties the key to the VM `machine` names: the key works only while that VM's token is on record. `tied_vm` and `tied_vm_token` (`tie` and `untie` alone write them) name the VM a key already in
use is held in, and only its canvas writes read them (`tied_vm`, service/vm_canvas.py): the key does not stop with that token, and an issue drops both.

`session` is the session the key was issued to: the id the launcher sends with the issue, else the session that goes by the name then, by the sessions registry (the latest made, where several live ones share it), and left out when
the registry holds no live session of that name. A key with no `session` goes by the name alone. `others` is every other session the registry then showed with that name, now or before, and whether it was then a live session under it.
The registry is published behind the launcher, so a key is judged only once the registry holds its session: a sent id it does not hold yet is a new session. From then on, a name can be given up and taken by another
session: once the name looks up to another session, or a session that is not in `others` (and was not retired before the issue) has the name, or one in `others` that was not live under it at issue is now, the key
belongs to nobody, so the session that had it never signs in as the one that has it now. An entry with no `others` (issued before it was kept) is judged by the name lookup alone. The first lookup that sees a
takeover writes `stopped` into the entry, and a stopped key never works again, whatever later happens to the name. A new `issue` is the way back.

The registry may also hold the session at issue and be behind on its name or state (a rename or a revive not yet published). Such an entry carries `waiting` until a use finds the session live under the name. While it
waits, a takeover refuses the key and writes `held`, not `stopped`: a held key works again only once its own session is shown live under the name, and is judged from then on as above.

A key is `PREFIX` plus `secrets.token_urlsafe(32)` (256 random bits), so a plain sha256 is enough and the prefix lets a scan find a leaked key. The key text exists in the caller of `issue` and nowhere else: not in this
file, not in a log, not in an error text. A second `issue` for the same agent replaces the first (the old key stops working at once); `revoke` removes the entry. Keys never expire by time.

A file that cannot be read or parsed is never overwritten: `issue` and `revoke` raise `StoreError` (its text holds no key) and `agent_for_key` answers None, so a damaged store refuses and never loses the other agents' keys.
Stdlib plus the config and the sessions registry, and in `tie` alone service/member_scope.py."""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Any

from stackshot.core import config as _cfg
from stackshot.fleet import sessions_registry as _sr

FILE = "agent-keys.json"      # in <paths.state>
SCHEMA = 1
PREFIX = "ssk_"               # a key starts with this: a leaked one is found by a scan for it
SIDES = ("front", "back")
ORDINARY, VM_HELD = "ordinary", "vm-held"      # what an issue says a key is
MARKS = (ORDINARY, VM_HELD)
SINCE_FILE = "agent-keys-marks-since"      # beside the store: the time (epoch seconds) from which every key carries a mark
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,60}")     # the shape of a session name (an agent's written name)
_LOCK = threading.Lock()
_SESSION = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")      # a permanent session id


class StoreError(Exception):
    """The store cannot be read, parsed or written, or a name is not an agent name. The text never holds a key."""


def path() -> Path:
    return _cfg.state(FILE)


def board_name() -> str:
    """The name of the board this config serves: `[behind_frontdoor] board_name`, else the name of the folder that holds the state folder."""
    v = _cfg.get("behind_frontdoor", "board_name", default="")
    if isinstance(v, str) and v.strip():
        return v.strip()
    return path().parent.name


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0


def _since(keys: dict[str, dict[str, Any]] | None = None) -> float | None:
    """The time from which every key carries a mark; None when it cannot be read or made. With `keys` (a store just loaded) a missing file is written, once: it takes the time now, or that of the earliest marked key when
    that is earlier, and it is never written over."""
    p = path().with_name(SINCE_FILE)
    try:
        try:
            raw = p.read_text(encoding="utf-8")
        except FileNotFoundError:
            if keys is None:
                return None
            times = [e["created"] for e in keys.values() if "mark" in e and _number(e.get("created"))]
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(f".{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.unlink(missing_ok=True)
            try:
                tmp.write_text(f"{math.floor(min([time.time(), *times]) * 1000) / 1000}\n", encoding="utf-8")
                try:
                    os.link(tmp, p)      # whole or not at all, and never over one another process made
                except FileExistsError:
                    pass
            finally:
                tmp.unlink(missing_ok=True)
            raw = p.read_text(encoding="utf-8")
        since = float(raw.strip())
        return since if _number(since) else None
    except (OSError, ValueError):
        return None


def mark_of(entry: Any) -> str:
    """ORDINARY or VM_HELD for the key of a store entry; "" for one whose mark cannot be read, which is refused: a word that is neither, or no mark on a key that is not from before the marks."""
    if not isinstance(entry, dict):
        return ""
    if "mark" in entry:
        return entry["mark"] if entry["mark"] in MARKS else ""
    since, created = _since(), entry.get("created")
    return ORDINARY if since is not None and _number(created) and created < since else ""


def mark_of_agent(agent: str) -> str:
    """`mark_of` the key `agent` holds; "" for no key. Raises StoreError."""
    return mark_of(_load_cached().get(agent.strip().casefold()))


def _load() -> dict[str, dict[str, Any]]:
    """The entries by case-folded name; {} when no file exists. Raises StoreError for a file that cannot be read or is not the store's shape."""
    p = path()
    try:
        raw = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        _since({})
        return {}
    except OSError as e:
        raise StoreError(f"the key store cannot be read ({e.__class__.__name__})") from None
    try:
        doc = json.loads(raw)
        keys = doc["keys"]
        if doc.get("schema") != SCHEMA or not isinstance(keys, dict):
            raise ValueError
        for k, e in keys.items():
            if not (isinstance(e, dict) and isinstance(e.get("sha256"), str) and isinstance(e.get("agent"), str) and isinstance(k, str)):
                raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError):
        raise StoreError("the key store is not in the expected form; it is left as it is") from None
    _since(keys)
    return keys


_seen: tuple[tuple[int, int, int], dict[str, dict[str, Any]]] | None = None      # (inode, mtime_ns, size) of the file last read, and what it held


def _load_cached() -> dict[str, dict[str, Any]]:
    """`_load` for the request path: the file is read again only when its inode, mtime or size changed (a write renames a new file over it, so a revoke or an issue shows at the next call). Raises StoreError as `_load` does; a failure is never cached."""
    global _seen
    try:
        st = path().stat()
    except FileNotFoundError:
        _since({})
        return {}
    except OSError as e:
        raise StoreError(f"the key store cannot be read ({e.__class__.__name__})") from None
    sig = (st.st_ino, st.st_mtime_ns, st.st_size)
    seen = _seen
    if seen is not None and seen[0] == sig:
        return seen[1]
    keys = _load()
    _seen = (sig, keys)
    return keys


def _write(keys: dict[str, dict[str, Any]]) -> None:
    """The store whole to a temporary file beside it (mode 0600, created new, never through a link), then renamed over it; the temporary file is removed on a failure."""
    p = path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f".{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.unlink(missing_ok=True)
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                os.fchmod(f.fileno(), 0o600)      # whatever the umask says
                f.write(json.dumps({"schema": SCHEMA, "keys": keys}, ensure_ascii=False, indent=1, sort_keys=True))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, p)
        finally:
            tmp.unlink(missing_ok=True)
    except OSError as e:
        raise StoreError(f"the key store cannot be written ({e.__class__.__name__})") from None


class _Locked:
    """One writer at a time across threads and processes (the launcher's tool and the server): a lock file beside the store."""
    def __enter__(self) -> None:
        _LOCK.acquire()
        try:
            p = path()
            p.parent.mkdir(parents=True, exist_ok=True)
            self.fd = os.open(p.with_name(p.name + ".lock"), os.O_RDWR | os.O_CREAT | getattr(os, "O_CLOEXEC", 0), 0o600)
            fcntl.flock(self.fd, fcntl.LOCK_EX)
        except OSError as e:
            _LOCK.release()
            raise StoreError(f"the key store cannot be locked ({e.__class__.__name__})") from None

    def __exit__(self, *_: object) -> None:
        try:
            os.close(self.fd)      # closing drops the flock
        finally:
            _LOCK.release()


def _check_name(agent: Any) -> str:
    if not isinstance(agent, str) or not NAME.fullmatch(agent.strip()):
        raise StoreError("the agent name must be letters, digits and hyphens, starting with a letter or digit")
    return agent.strip()


def _taken(entry: dict[str, Any]) -> bool:
    """Whether another session has taken the name since the key was issued to its own. A registry that shows none is no."""
    sid, others = entry.get("session"), entry.get("others")
    if not sid or not _sr.is_perm_id(sid):      # not published yet: a new session, not a gone one
        return False
    if _sr.resolve(entry["agent"]) not in (None, sid):
        return True
    if not isinstance(others, dict):
        return False
    for i, holds in _sr.carriers(entry["agent"]).items():
        if i == sid:
            continue
        if i not in others:      # one retired before the key was issued, and only published since, cannot have taken the name after it
            if not _sr.retired_before(i, entry.get("created")):
                return True
        elif holds and not others[i]:
            return True
    return False


def _mark(entry: dict[str, Any], change: dict[str, Any], drop: tuple[str, ...] = ()) -> None:
    """Write `change` into the stored entry of this key and take the `drop` fields out; a key issued since is left alone. A write that fails says so on stderr and no more."""
    try:
        with _Locked():
            keys = _load()
            name = entry["agent"].casefold()
            if name in keys and keys[name]["sha256"] == entry["sha256"]:
                keys[name].update(change)
                for k in drop:
                    keys[name].pop(k, None)
                _write(keys)
    except StoreError as e:
        print(f"agent keys: the state of a key of {entry['agent']} is not written: {e}", file=sys.stderr, flush=True)


def _vm_token_gone(entry: dict[str, Any]) -> bool:
    """Whether the key is a VM's (`vm_token`, vm/keys.py) and the token it was issued beside is no longer the one on record for that machine: revoked, rotated, or in a record that cannot be read."""
    if "vm_token" not in entry:
        return False
    try:
        return json.loads(Path(_cfg.secrets("clients.json")).read_text(encoding="utf-8"))[entry["machine"]]["sha256"] != entry["vm_token"]
    except (OSError, ValueError, KeyError, TypeError):
        return True


def _stopped(entry: dict[str, Any], *, write: bool = True) -> bool:
    """Whether the key of the entry is refused. For good once it says `stopped`, or the name was taken from a session the registry has shown under it, which is then written into it; an entry still `waiting` for that is refused without it. A write that fails still answers the same. With `write` false nothing is written into it."""
    if "stopped" in entry or _vm_token_gone(entry):
        return True
    if entry.get("waiting"):
        if _sr.carriers(entry["agent"]).get(entry.get("session")):
            if write:
                _mark(entry, {}, ("waiting", "held"))
        elif entry.get("held"):
            return True
        elif _taken(entry):
            if write:
                _mark(entry, {"held": True})
            return True
        else:
            return False
    if not _taken(entry):
        return False
    if write:
        _mark(entry, {"stopped": round(time.time(), 3)})
    return True


def issue(agent: str, *, board: str | None = None, machine: str | None = None, session: str | None = None, member: str | None = None, side: str | None = None, mark: str | None = None, vm_token: str | None = None) -> str:
    """A new key for `agent`, returned once; only its hash is stored. Any earlier key of the agent stops working. `session` is the permanent id of the session it is for; a text that is none is ignored. `vm_token` (vm/keys.py) is the sha256 of the VM's machine token: the key works only while that token is on record; left out, the earlier key's tie and machine are kept, and a tie to a token no longer on record is a StoreError. `member` marks the key as that
    member's own agent (None: the member the earlier key recorded is kept); whether the board's personal brain is that member's is checked by the front door at each call. `side` ("front" or "back", vm/keys.py) is recorded as given and never kept from the earlier key.
    `mark` (ORDINARY or VM_HELD) must be given: it is never taken from the earlier key. Raises StoreError."""
    name = _check_name(agent)
    if mark not in MARKS:
        raise StoreError(f"no key issued: say which kind of key this is, {ORDINARY} or {VM_HELD}")
    with _Locked():
        _load()
    if _since() is None:      # before `created` is taken, so a key issued now is never older than the marks
        raise StoreError(f"no key issued: {SINCE_FILE} beside the key store cannot be read or written")
    key = PREFIX + secrets.token_urlsafe(32)
    entry = {"agent": name, "board": board or board_name(), "created": round(time.time(), 3), "machine": machine or socket.gethostname(), "sha256": hash_key(key), "mark": mark}
    if vm_token:
        entry["vm_token"] = vm_token
    sent = (session or "").strip().lower()
    if sid := sent if _SESSION.fullmatch(sent) else _sr.newest_live(name):
        entry["session"] = sid
        carriers = _sr.carriers(name)
        entry["others"] = {i: holds for i, holds in carriers.items() if i != sid}
        if _sr.is_perm_id(sid) and not carriers.get(sid):      # held by the registry, not yet shown under the name: it may be behind
            entry["waiting"] = True
    with _Locked():
        keys = _load()
        earlier = keys.get(name.casefold()) or {}
        if kept := member or earlier.get("member"):
            entry["member"] = kept
        if not vm_token and "vm_token" in earlier:      # a VM's key issued again by hand stays tied to the VM's token
            if _vm_token_gone(earlier):
                raise StoreError(f"the key of {name} is tied to a token of the VM {earlier.get('machine')} that is not on record: revoke the key first")
            entry.update(machine=earlier["machine"], vm_token=earlier["vm_token"])
        if side in SIDES:
            entry["side"] = side
        keys[name.casefold()] = entry
        _write(keys)
    return key


def revoke(agent: str) -> bool:
    """Remove the agent's key. True when there was one, False when not (revoking twice is fine). Raises StoreError."""
    name = _check_name(agent)
    with _Locked():
        keys = _load()
        if keys.pop(name.casefold(), None) is None:
            return False
        _write(keys)
    return True


def _tieable(keys: dict[str, dict[str, Any]], name: str) -> dict[str, Any]:
    """The entry `tie` and `untie` may change: a working VM-held key of this board. Raises StoreError; writes nothing."""
    e = keys.get(name.casefold())
    if e is None:
        raise StoreError(f"{name} holds no key")
    if str(e.get("board") or "").casefold() != board_name().casefold():
        raise StoreError(f"the key of {name} is of another board")
    if mark_of(e) != VM_HELD:
        raise StoreError(f"the key of {name} is not marked {VM_HELD}")
    if _stopped(e, write=False):
        raise StoreError(f"the key of {name} is stopped")
    return e


def _vm_token_on_record(machine: str) -> str:
    """The sha256 of the machine token on record for `machine`; "" for none, or a record that cannot be read."""
    try:
        token = json.loads(Path(_cfg.secrets("clients.json")).read_text(encoding="utf-8"))[machine]["sha256"]
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    return token if isinstance(token, str) else ""


def tied_vm(entry: dict[str, Any]) -> str:
    """The VM `tie` recorded on a key while that still counts: a VM-held key, the token tied still the one on record, the machine still a VM's; else ""."""
    vm = str(entry.get("tied_vm") or "")
    if not vm or mark_of(entry) != VM_HELD or not _cfg.vm_token_held(vm):
        return ""
    token = _vm_token_on_record(vm)
    return vm if token and entry.get("tied_vm_token") == token else ""


def tie(agent: str, machine: str, *, apply: bool = False) -> bool:
    """Record on the VM-held key `agent` already holds that it is held in the VM `machine`: `tied_vm`, and `tied_vm_token` (that VM's token on record now); no other field changes. True when it changes anything
    (a tie to a token since rotated is written again), False when the key names that VM already. Without `apply` nothing is written. Raises StoreError."""
    name = _check_name(agent)
    with _Locked() if apply else contextlib.nullcontext():
        keys = _load()
        e = _tieable(keys, name)
        had = str((e.get("machine") if "vm_token" in e else e.get("tied_vm")) or "")
        if had and had != machine:
            raise StoreError(f"the key of {name} already names the VM {had}: it is not overwritten")
        token = _vm_token_on_record(machine)
        if not token:
            raise StoreError(f"no token of the machine {machine} is on record")
        if not _cfg.vm_token_held(machine):
            raise StoreError(f"{machine} is not a VM's machine here ([vm_github] machine, with [web] client_api_under_name)")
        record = json.loads(Path(_cfg.secrets("clients.json")).read_text(encoding="utf-8"))[machine]
        if record.get("jobs_only"):      # both refused as web/routes/client_api.py `_client_machine` refuses them
            raise StoreError(f"the token of the machine {machine} is jobs-only, which the server refuses")
        from stackshot.service import member_scope as _scope      # here, as it imports this module's reader
        if (member := str(record.get("member") or "")) and not _scope.has_board(member):
            raise StoreError(f"the token of the machine {machine} names a member who does not have this board, which the server refuses")
        if "vm_token" in e or (had and e.get("tied_vm_token") == token):
            return False
        if apply:
            e.update(tied_vm=machine, tied_vm_token=token)
            _write(keys)
    return True


def untie(agent: str, *, apply: bool = False) -> str:
    """Take off the key of `agent` the two fields `tie` wrote; the VM they named. A key `tie` did not write on is refused. Without `apply` nothing is written. Raises StoreError."""
    name = _check_name(agent)
    with _Locked() if apply else contextlib.nullcontext():
        keys = _load()
        e = _tieable(keys, name)
        if "tied_vm" not in e:
            raise StoreError(f"the key of {name} was not tied by `tie`: it is left as it is")
        vm = str(e["tied_vm"])
        if apply:
            del e["tied_vm"]
            e.pop("tied_vm_token", None)
            _write(keys)
    return vm


def member_of(agent: str) -> str:
    """The member the key of `agent` records; "" for a key with none, or no key. Raises StoreError."""
    return str((_load_cached().get(agent.strip().casefold()) or {}).get("member") or "")


def live_entry(agent: str) -> dict[str, Any] | None:
    """The entry of the key `agent` holds for this board that still works, or None. Raises StoreError."""
    e = _load_cached().get(agent.strip().casefold())
    if not e or str(e.get("board") or "").casefold() != board_name().casefold() or not mark_of(e) or _stopped(e):
        return None
    return e


def match_key(key: Any) -> tuple[dict[str, Any] | None, bool]:
    """(the store's entry a key hashes to, whether that key has stopped working); (None, False) for no such key, a text that is no key, a text that cannot be hashed, a store that cannot be read. The key is looked up by its
    hash and compared against every stored hash in constant time, with no early exit. An entry whose hash is not a plain hex text matches nothing and never raises. The store is read again only when its file changed, so a revoke shows at the next call."""
    if not isinstance(key, str) or not key:
        return None, False
    try:
        probe = hash_key(key).encode("ascii")
        keys = _load_cached()
    except (UnicodeError, StoreError):
        return None, False
    found: dict[str, Any] | None = None
    for e in keys.values():
        if hmac.compare_digest(probe, e["sha256"].encode("utf-8", "surrogatepass")):
            found = e
    return found, bool(found) and (not mark_of(found) or _stopped(found))


def entry_for_key(key: Any) -> dict[str, Any] | None:
    """The store's entry (agent, board, created, machine, session, others, sha256) of the agent a key belongs to, or None (no such key, see `match_key`, or one that has stopped working)."""
    entry, stopped = match_key(key)
    return None if stopped else entry


def agent_for_key(key: Any) -> str | None:
    """The agent a key belongs to, or None (see `entry_for_key`)."""
    e = entry_for_key(key)
    return e["agent"] if e else None


def stamp(entry: Any) -> str:
    """The stamp of the key an entry holds: its issue time in milliseconds, as digits ("" for an entry that has none). Issuing again for the agent writes a new entry with a new time, so the stamp tells a key from the one that replaced it
    without holding any part of either key; it is what a signed-in agent is bound to."""
    try:
        c = entry.get("created") if isinstance(entry, dict) else None
        return str(int(round(float(c) * 1000))) if isinstance(c, (int, float)) and not isinstance(c, bool) and c > 0 else ""
    except (ValueError, OverflowError):
        return ""


def holds(agent: Any, board: str, sid: str) -> bool:
    """Whether the store holds, now, the key of the agent `agent` for the board `board` that carries the stamp `sid` (names compared without case); False for a store that cannot be read. A key that was revoked or replaced
    is no longer there (a replacement has another stamp), and one whose name another session has taken is nobody's: this is how a signed-in agent is checked again at each call, with no key in hand."""
    if not isinstance(agent, str) or not agent or not sid:
        return False
    try:
        e = _load_cached().get(agent.strip().casefold())
    except StoreError:
        return False
    return bool(e) and isinstance(e.get("board"), str) and e["board"].casefold() == str(board).casefold() and stamp(e) == sid and bool(mark_of(e)) and not _stopped(e)


def listing() -> list[dict[str, Any]]:
    """The agents that hold a key (name, board, created, machine, member), by name. Never a hash or a key. Raises StoreError."""
    return [{k: e.get(k) for k in ("agent", "board", "created", "machine", "member")} for _, e in sorted(_load().items())]
