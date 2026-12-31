"""vm_sessions.py: whether a session of a board's agents VM is there, and where its lines go.

A session is a VM's when the server's own records put its name on that VM (a key issued beside the VM's token, `[session_state] vms`, an ownership record), on this board or on another board of this host.
Only that VM's report (service/session_state.py writes it) speaks for the name; a report of any other VM changes nothing. Then:

    live        the VM's fresh report lists it, whatever a retired mark or an old row says (logged once)
    gone        a retired mark AND a fresh report that leaves it out; what becomes of a line is then as for any retired session
    no_report   anything else: the line goes to the session first and, when it is not handed over within COPY_AFTER, to today's taker as well

A line for a VM session waits in the inbox of the board the VM is keyed to (`put`), for that VM's puller alone. Each is listed in <paths.state>/vm-copies.json until it is handed over (`sweep`, the job
runner's clients tick). Sessions on no VM: `of` answers None and every caller goes on as before. A VM of another board takes a name only when it is that board's member's as much as this board says it is this member's (`_claims`):
one member's line never reaches another member's VM. Another board's records are read for that and yield the VM's name, state and inbox."""
from __future__ import annotations

import contextlib
import contextvars
import datetime
import json
import os
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, NamedTuple

from stackshot.core import atomic as _atomic
from stackshot.core import boards as _boards
from stackshot.core import config as _cfg
from stackshot.core import xlock as _xlock
from stackshot.core import members as _members
from stackshot.fleet import clients as _clients
from stackshot.fleet import liveness as _lv
from stackshot.fleet import sessions_registry as _sr

REPORT_FILE = "session-state.json"      # in a board's <paths.state>
STALE_S = 600.0                         # a report older than this says nothing
COPY_AFTER = 900.0                      # s a line waits for its session before today's taker has it too
COPIES_FILE = "vm-copies.json"
_COPIES_LOCK = _xlock.XLock("vm-copies")      # the server, the job runner and every push.py write the list
_BUSY = contextvars.ContextVar("vm_sessions_busy", default=False)      # `of` reads things that ask `sessions_registry.retired`, which asks `of`
_COPYING = contextvars.ContextVar("vm_sessions_copying", default=False)      # a copy is sent once: it is not listed for a copy of its own
_STRICT = contextvars.ContextVar("vm_sessions_strict", default=False)      # set by `of(strict=True)`: a record or a board that is there and cannot be read raises
_logged: set[str] = set()


class Vm(NamedTuple):
    state: str              # live | no_report | gone
    vm: str                 # the machine name
    since: float | None     # when the report that speaks was made
    inbox: Path             # the inbox of the board the VM is keyed to
    own: bool               # that board is this process's
    name: str               # the name the VM's puller knows the session by: a line is addressed to it


def _read(path: Path) -> dict[str, Any]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        if _STRICT.get():
            raise
        return {}
    return _table(doc)


def _table(v: Any) -> dict[str, Any]:
    if isinstance(v, dict):
        return v
    if v is not None and _STRICT.get():
        raise ValueError(f"a {type(v).__name__} where a table belongs")
    return {}


def _boards_read() -> Iterator[tuple[bool, Path, dict[str, Any], Path | None]]:
    """(this process's board, its state folder, its `[session_state]` table, its secrets folder) of each board that takes reports: this one first."""
    from stackshot.registry import agents as _agents      # at the call: it imports fcntl, and push.py, which imports this module, loads on a client machine with none
    own_name = _agents.own_board() or ("main" if os.path.realpath(_cfg.PATH) == os.path.realpath(os.path.expanduser(_cfg.INSTANCE_CONFIG)) else "")
    own_state = _cfg.state()
    table = _table(_cfg.get("session_state"))
    if own_name and isinstance(table.get("boards"), list) and own_name in table["boards"]:
        yield True, own_state, table, None
    strict = _STRICT.get()
    try:
        if strict:      # `listing` reads a boards folder that cannot be listed as one with no boards
            with contextlib.suppress(FileNotFoundError):
                next(_boards.boards_dir().iterdir(), None)
        listed, skipped = _boards.listing()
    except OSError:
        if strict:
            raise
        listed, skipped = [], []
    if strict and skipped:
        raise ValueError(f"board {skipped[0][0]} cannot be read: {skipped[0][1]}")
    others = [b for b in listed if not b.main]
    home = _boards.home_beside(strict=strict)
    for b in others + ([home] if home else []):
        if b.state is None or os.path.realpath(b.state) == os.path.realpath(own_state):
            continue
        try:
            doc = _cfg.read(Path(b.config))
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            if strict:
                raise
            continue
        table, front = _table(doc.get("session_state")), _table(doc.get("behind_frontdoor")).get("board_name")
        name = front.strip() if isinstance(front, str) and front.strip() else "main" if isinstance(doc.get("frontdoor"), dict) else b.name
        if isinstance(table.get("boards"), list) and name in table["boards"]:
            secrets = _table(doc.get("paths")).get("secrets")
            yield False, b.state, table, Path(os.path.expanduser(str(secrets))) if secrets else None


def _records(state: Path, table: dict[str, Any], reports: dict[str, Any]) -> dict[str, str]:
    """Case-folded agent name → the VM a board's records put it on (the rule of session_state.known_vms, read from the files so that another board's can be read too)."""
    named = {str(k).casefold(): v for k, v in _table(table.get("vms")).items() if isinstance(v, str) and v}
    for k, e in _table(_read(state / "agent-keys.json").get("keys")).items():
        e = _table(e)
        if "vm_token" in e and "stopped" not in e and e.get("machine"):
            named[str(k).casefold()] = str(e["machine"])
    vms = set(named.values()) | set(reports)
    for name, record in _table(_read(state / "owners.json").get("owners")).items():
        record = _table(record)
        if record.get("state") == "owned":
            named[name.casefold()] = str(record.get("machine") or "")
    return {name: vm for name, vm in named.items() if vm in vms}


def _rows(names: set[str]) -> list[dict[str, Any]]:
    return [r for r in _sr._sessions_index().values() if str(r.get("name") or "").casefold() in names]


def _retired_mark(refs: set[str]) -> bool:
    """A retired mark of the sessions registry or of a project page."""
    if any(_sr.retired_mark(x) for x in refs):
        return True
    try:
        from stackshot.anchors import anchors as _anc
        roles = _anc.session_roles()
        return any((roles.get(_sr._role_name(roles, x)) or {}).get("retired") for x in refs)
    except Exception:  # noqa: BLE001
        return False


def _member(m: str) -> str:
    """A member as one word: the person's name where a name or a sign-in address finds one, else as written."""
    p = _members.person_of(m) or _members.person_of_email(m)
    return (p.name if p else m).casefold()


def _claims(refs: set[str], names: set[str]) -> set[str]:
    """Whose this board says the name is: what its members list, its agent keys, its project records and the machines its rows are on say; the first member's when none of them names one."""
    from stackshot.projects import project_registry as _pr
    from stackshot.projects import projects as _prj
    said = [p.name for x in refs if (p := _members.agent_member(x))]
    said += [str(e.get("member") or "") for k, e in _table(_read(_cfg.state("agent-keys.json")).get("keys")).items() if k.casefold() in names and isinstance(e, dict)]
    maps = [*(e.get("agents") or {} for e in _pr.entries().values()), *_prj._pending_all().values()]
    said += [str(a.get("member") or "") for agents in maps for n, a in agents.items() if n.casefold() in names and isinstance(a, dict)]
    clients, letters = _read(_cfg.secrets("clients.json")), {r.get("machine") for r in _rows(names)}
    said += [str(_table(clients.get(m)).get("member") or "") for m, row in _clients.load()["machines"].items() if row.get("letter") in letters]
    return {_member(m) for m in said if m} or {_member(_members.first().name)}


def _vm_member(state: Path, secrets: Path | None, names: set[str], vm: str) -> str:
    """The member of a VM of another board: the key of the name records one, else the VM's token does; the first member's when neither does."""
    keys = _table(_read(state / "agent-keys.json").get("keys"))
    said = next((str(e["member"]) for k, e in keys.items() if k.casefold() in names and isinstance(e, dict) and e.get("member")), "")
    said = said or str(_table(_read(secrets / "clients.json").get(vm) if secrets else None).get("member") or "")
    return _member(said or _members.first().name)


def of(who: Any, now: float | None = None, strict: bool = False) -> Vm | None:
    """How the session `who` (a name, an alias or a permanent id) stands on its VM, None for a session on no VM and on any read that fails; `strict` raises what failed instead, for a caller to which "no VM" would be the unsafe answer."""
    w = str(who or "").strip()
    if not w or w.startswith("cse_") or _BUSY.get():
        return None
    token, mode = _BUSY.set(True), _STRICT.set(strict)
    try:
        return None if _members.is_member(w) else _of(w, time.time() if now is None else now)
    except Exception as e:  # noqa: BLE001  — a doubt is "as before"
        print(f"vm_sessions: {w!r} not judged: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        if strict:
            raise
        return None
    finally:
        _STRICT.reset(mode)
        _BUSY.reset(token)


def _of(w: str, now: float) -> Vm | None:
    boards = list(_boards_read())
    if not boards:
        return None
    refs = {x for x in (w, _sr.delivery(w), _sr.display_name(w)) if x}
    names = {x.casefold() for x in refs}
    found: list[tuple[bool, bool, str, float | None, Path, str]] = []      # (listed, own, vm, the report's time, state folder, the name)
    for own, state, table, secrets in boards:
        reports = _table(_read(state / REPORT_FILE).get("machines"))
        records = _records(state, table, reports)
        hit = next((n for n in sorted(names) if n in records), None)
        # strict: the claims' sources swallow their read errors, so no claim drops a VM record that names the agent
        if hit is None or (not own and not _STRICT.get() and _claims(refs, names) != {_vm_member(state, secrets, names, records[hit])}):
            continue
        report = _table(reports.get(records[hit]))
        try:
            at: float | None = min(float(report["written"]), float(report["received"]))
        except (KeyError, TypeError, ValueError):
            at = None
        said = next((str(k) for k in _table(report.get("sessions")) if str(k).casefold() in names), "")
        listed = at is not None and now - at <= STALE_S and bool(said)
        spelt = said or next((r for r in sorted(refs) if r.casefold() == hit), "") or _sr.display_name(w) or w
        found.append((listed, own, records[hit], at, state, spelt))
    if not found:
        return None
    listed, own, vm, at, state, spelt = max(found, key=lambda f: (f[0], f[1]))
    letter = _table(_clients.load()["machines"].get(vm)).get("letter") if own else None
    elsewhere = [r for r in _rows(names) if not (letter and r.get("machine") == letter)]
    if (not listed or not own) and any(_lv.running(r) for r in elsewhere):      # running on a machine of this board that is not the VM: no VM session
        return None
    mark = _retired_mark(refs)
    fresh = at is not None and now - at <= STALE_S
    status = "live" if listed else "gone" if fresh and mark else "no_report"
    if listed and (mark or elsewhere) and w.casefold() not in _logged:
        _logged.add(w.casefold())
        print(f"vm_sessions: {w} is live in the report of its VM {vm}, despite {'a retired mark' if mark else 'an old row of another machine'}", file=sys.stderr, flush=True)
    return Vm(status, vm, at, state / "inbox", own, spelt)


def report_of(v: Vm, now: float) -> dict[str, Any]:
    """What the fresh report of its VM says of the session `v` (from `of`); {} when the report is missing, older than STALE_S or leaves the session out."""
    if v.since is None or now - v.since > STALE_S:
        return {}
    sessions = _table(_table(_table(_read(v.inbox.parent / REPORT_FILE).get("machines")).get(v.vm)).get("sessions"))
    return next((_table(s) for name, s in sessions.items() if str(name).casefold() == v.name.casefold()), {})


def stands(who: Any) -> bool:
    """Is `who` a VM session that is not gone: no retired mark, old row or missing row says anything against it."""
    v = of(who)
    return v is not None and v.state != "gone"


# ----------------------------------------------------------------------------- the lines that wait for a copy
@contextlib.contextmanager
def _copies() -> Iterator[dict[str, dict[str, Any]]]:
    """The waiting list, read and written back under its lock."""
    with _COPIES_LOCK:
        path = _cfg.state(COPIES_FILE)
        lines = _table(_read(path).get("lines"))
        before = json.dumps(lines, sort_keys=True)
        yield lines
        if json.dumps(lines, sort_keys=True) != before:
            _atomic.write_text(path, json.dumps({"lines": lines}), tmp=path.with_name(f".{COPIES_FILE}.{os.getpid()}.tmp"))


def put(v: Vm, name: str, text: str, src: str, sender: str, kind: str = "", taker: str = "") -> str:
    """The line into the inbox of the VM's board, listed until it is handed over → its id. `taker`: who has a wake today."""
    from stackshot.fleet import inbox as _inbox
    iid = _inbox.put(name, text, src, sender=sender, kind=kind, root=v.inbox, vm=v.vm, cross=not v.own)
    if not v.own:
        print(f"vm_sessions: the line for {name} is in the inbox of the board its VM {v.vm} is keyed to", file=sys.stderr, flush=True)
    if not _COPYING.get():
        now = time.time()
        with _copies() as lines:
            lines[iid] = {"inbox": str(v.inbox), "name": name, "text": text, "from": sender, "taker": taker, "at": now, "due": now + COPY_AFTER}
    return iid


def _clock(t: float) -> str:
    when = datetime.datetime.fromtimestamp(t, _cfg.tz())
    return f"{when:%a %b %d %H:%M} {_cfg.tz_abbr(when)}"


def _copy(line: dict[str, Any], v: Vm | None, deliver: Callable[[str, str, str], int]) -> bool:
    """One copy to today's taker: the one the wake named, else the keeper the router passes the project's messages to, else the sender, else the fleet operator. False = nobody took it: it is tried again."""
    name, sender = str(line["name"]), str(line["from"])
    why = f"no report since {_clock(v.since if v.since and time.time() - v.since > STALE_S else float(line['at']))}" if v and v.state == "no_report" else "it has not been handed over"
    text = f"[stackshot] A line for {name} is not handed over ({why}); it comes to you as well.\n{line['text']}"
    from stackshot.fleet import push as _push

    def reaches(who: str) -> bool:
        """Is `who`, after the front door, a receiver outside a VM that does not report it? A copy is sent once, so it goes nowhere it could wait unseen."""
        if not who or who == name or _sr.same(who, name):
            return False
        v2 = of(_push.door(who, sender) or who)
        return v2 is None or v2.state == "live"

    def keeper() -> str:
        from stackshot.anchors import anchors as _anc
        from stackshot.fleet import retired_recipient as _rr
        from stackshot.router import router_live as _rl
        proj = _rr.project_of_name(name, _anc.session_roles())
        return _rl.stand_in(proj) if proj else ""

    def back() -> str:
        from stackshot.fleet import retired_recipient as _rr
        return _rr._sender_session(sender, _rr._view())

    for pick in (lambda: str(line["taker"]), keeper, back, lambda: str(_cfg.get("fleet", "operator_session") or "").strip()):
        who = pick()
        if reaches(who) and deliver(who, text, "stackshot") in (0, 1):
            return True
    return False


def sweep(now: float | None = None, deliver: Callable[[str, str, str], int] | None = None) -> list[str]:
    """One pass of the waiting list: a line handed over (no longer in its inbox) leaves it; a due one of a session that does not report gets one copy. → the names whose line was copied."""
    from stackshot.fleet import inbox as _inbox
    if deliver is None:
        from stackshot.fleet import push as _push
        deliver = _push.deliver_quietly
    now = time.time() if now is None else now
    with _copies() as lines:
        for iid in [i for i, x in lines.items() if not _inbox.exists(i, Path(x["inbox"]))]:
            del lines[iid]
        due = {i: dict(x) for i, x in lines.items() if x["due"] <= now}
        for i in due:
            lines[i]["due"] = now + COPY_AFTER      # claimed: sent outside the lock, and tried again if this process stops here
    sent: dict[str, str] = {}
    for iid, line in due.items():
        v = of(line["name"], now)
        if v and v.state == "live":
            continue
        token = _COPYING.set(True)
        try:
            if _copy(line, v, deliver):
                sent[iid] = str(line["name"])
        except Exception as e:  # noqa: BLE001  — the line stays listed
            print(f"vm_sessions: no copy of the line for {line['name']} yet: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        finally:
            _COPYING.reset(token)
    if sent:
        with _copies() as lines:
            for iid in sent:
                lines.pop(iid, None)
    return list(sent.values())
