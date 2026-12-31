"""fleet_events.py: what the fleet's own clocks do once a minute, and the helpers they share.

The runner's `clients_tick` (a puller that stopped checking in makes its machine offline, fleet/clients.py) and, in the same tick, the inbox flag: a line that waits in a session's inbox for [client]
inbox_flag_minutes (default 5; 0 turns it off) while the session shows a sign of life (not marked gone, on a machine whose puller checks in: inbox.alive) is reported once, to the session that sent it (a running
pane) and to the fleet's builder (`fleet_builder`: the fleet operator, else the keeper of its project when it is retired), with the likeliest reason (inbox.why). The journal gets the line too. `fleet_names` is the
letter to fleet name map the board's messages and the sessions tool use.

The only thing they still reach in server.py is the time zone, through `Hooks` in service/passes_hooks.py. A suite that replaces a function of the pass (`inbox_flag_send`, `fleet_builder`) or its state
(`INBOX_FLAG_LAST`, `INBOX_FLAG_START`) sets it here, and the runner's watchdog and the recovery rung call these names here as well.

Imports point down only: this module imports the domain, core and the services beside it, never web/ and never audit/."""
from __future__ import annotations

import datetime as dt
import os
import re
import sys
import threading
import time
from typing import Any, Callable

from stackshot.anchors import anchors as _anc
from stackshot.core import config as _cfg
from stackshot.core import interp as _interp
from stackshot.core import proc as _proc
from stackshot.core import runner_files as _files
from stackshot.core.instance import NAME
from stackshot.fleet import clients as _clients
from stackshot.fleet import fleet as _fleet
from stackshot.fleet import front_door as _front_door
from stackshot.fleet import inbox as _inbox
from stackshot.fleet import inbox_holds as _inbox_holds
from stackshot.fleet import liveness as _lv
from stackshot.fleet import sessions_registry as _sr
from stackshot.fleet import vm_sessions as _vm
from stackshot.fleet.sessions_registry import _sessions_index
from stackshot.service import telling as _telling
from stackshot.service.passes_hooks import hooks as _hooks
from stackshot.service.save_hooks import hooks as _save_hooks


def clients_tick() -> None:
    """The server's own clients, as time passes: a puller that stopped checking in makes its machine offline (clients.py)."""
    _clients.tick()
    try:
        _inbox_holds.sweep()      # a hold made through the client API that was never released expires (its own clock inside)
    except Exception as e:  # noqa: BLE001  — an extra, as the flag is
        print(f"inbox: hold sweep failed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    try:
        _inbox_holds.sweep_resume()   # a key a reboot's resume held and no later resume verified is lifted past [client] resume_hold_max_hours (the lines it held stay in the inbox)
    except Exception as e:  # noqa: BLE001  — an extra, as the sweep above
        print(f"inbox: resume hold sweep failed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    try:
        inbox_flag_tick()     # its own clock, below; it reads no item, so it goes on while a migration holds the board
    except Exception as e:  # noqa: BLE001  — the flag is an extra: the clients' tick above has run
        print(f"inbox: flag pass failed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    try:
        _vm.sweep()      # a VM session's line not handed over in time goes to today's taker too; after the holds, and it reads no item
    except Exception as e:  # noqa: BLE001  — the lines stay listed
        print(f"inbox: VM copy pass failed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)


# ----------------------------------------------------------------------------- a line that waits too long in the inbox
# A message can wait in a session's inbox while the pane runs and
# takes other lines; the sender was told "waits in the server's inbox: the session is away" and nothing said otherwise later. A line that waits for a session that shows
# a sign of life (not marked gone, on a machine whose puller checks in: inbox.alive) for [client] inbox_flag_minutes (default 5; 0 turns it off) is reported once: to the session that
# sent it (a running pane), and to the fleet's builder (fleet_builder: the fleet operator, else the keeper of its project when it is retired), with the likeliest reason (inbox.why). The journal gets the line too.
INBOX_FLAG_EVERY = 60.0     # seconds between passes; the runner calls it every 60 s
INBOX_FLAG_LAST = [0.0]
INBOX_FLAG_START = [time.time()]     # the server's start (this process's, when the runner is its thread): the first pass waits one poll period (clients.POLL_MAX) and a margin
INBOX_FLAG_LINES = 5                 # at most this many lines in one sender's flag, then "+N more"


def flag_start() -> float:
    """The start the first-pass delay counts from. In the server with its runner inline it is INBOX_FLAG_START, this process's start. A runner in a process of its own restarts without the server and must not
    take its own start for it (the delay would run again at every runner restart): it takes the start the running server wrote (`runner.record_server_start`, core/runner_files.py), and its own only when
    there is none (no file, a torn one, or a server that is gone). One stat and, when the file moved, a parse, once a minute."""
    srv = _files.start_read()
    return INBOX_FLAG_START[0] if srv is None else srv


def inbox_flag_minutes() -> float:
    try:
        return float(_cfg.get("client", "inbox_flag_minutes", default=5))
    except (TypeError, ValueError):
        return 5.0


def inbox_flag_send(to: str, text: str) -> "threading.Thread":
    """One flag line to a session through push.py in the background (as the wake pass sends); a failure is a stderr line. → the thread (a test joins it)."""
    def run() -> None:
        try:
            r = _proc.run([*_interp.resilient(_telling.PUSH), "--from", NAME, to, text], text=True, timeout=110,
                          env={**os.environ, "ANCHOR_PUSH_SOURCE": "msg"})
            out = (r.stdout.strip().splitlines() or [""])[-1]
            if not out.startswith(("delivered", "queued", "inbox")):
                print(f"inbox: flag to {to} not delivered: {out or 'no result'}{(' — ' + r.stderr.strip().splitlines()[-1]) if r.stderr.strip() else ''}", file=sys.stderr, flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"inbox: flag to {to} failed: {e}", file=sys.stderr, flush=True)
    th = threading.Thread(target=run, daemon=True)
    th.start()
    return th


def inbox_flag_tick(now: float | None = None) -> list[str]:
    """One pass of the flag (see above). → the sessions told. `now` is for tests."""
    mins = inbox_flag_minutes()
    now = time.time() if now is None else now
    if mins <= 0 or now - INBOX_FLAG_LAST[0] < INBOX_FLAG_EVERY or now - flag_start() < _clients.POLL_MAX + 15:
        return []        # not before every puller has polled again since the server started: the machines' rows come back at their next check-in
    INBOX_FLAG_LAST[0] = now
    late = _inbox.new_overdue(mins * 60.0, now, skip_from=(NAME,))     # the flag's own lines are sent from NAME: never flagged in their turn
    if not late:
        return []
    idx = _sessions_index()
    running = {str(r.get("name")) for r in idx.values() if r.get("name") and _lv.running(r)}
    keeper = fleet_builder()
    at = lambda ts: dt.datetime.fromtimestamp(ts, _hooks().zone()).strftime("%H:%M")
    groups: dict[str, list[dict[str, Any]]] = {}
    for it in late:
        groups.setdefault(str(it.get("name") or it.get("to")), []).append(it)
        print(f"inbox: line {it['id']} for {it.get('name') or it.get('to')} (from {it.get('from') or '?'}, put {at(float(it['ts']))} {_cfg.tz_abbr()}) has waited {int(it['age'] // 60)} min though the session {'is asleep' if it.get('asleep') else 'runs'}: {it['why']}",
              file=sys.stderr, flush=True)
    told: list[str] = []
    senders: dict[str, list[str]] = {}
    slept: dict[str, list[bool]] = {}          # per sender: whether each of its lines waits for a session that is asleep (its wake is late), not one that runs
    for target, its in groups.items():
        for it in its:
            m = re.match(r"[A-Za-z0-9][\w.-]*", str(it.get("from") or ""))
            if m and m.group(0) in running and m.group(0) != target:
                senders.setdefault(m.group(0), []).append(f"to {target} ({at(float(it['ts']))} {_cfg.tz_abbr()}): {it['why']}")
                slept.setdefault(m.group(0), []).append(bool(it.get("asleep")))
    for who, lines in senders.items():
        shown = lines[:INBOX_FLAG_LINES] + ([f"+{len(lines) - INBOX_FLAG_LINES} more"] if len(lines) > INBOX_FLAG_LINES else [])
        inbox_flag_send(who, f"[stackshot] {len(lines)} of your message(s) {'is' if len(lines) == 1 else 'are'} still in the server's inbox after {mins:g} min, though the session {('is' if len(lines) == 1 else 'are') + ' asleep' if all(slept[who]) else 'runs' if len(lines) == 1 else 'run'}: "
                              + "; ".join(shown) + (f". {keeper} has been told." if keeper and keeper != who else "."))
        told.append(who)
    if keeper:
        parts = [f"{len(its)} line(s) for {target}, from " + ", ".join(sorted({str(i.get('from') or '?') for i in its})) + f" (the oldest put {at(min(float(i['ts']) for i in its))} {_cfg.tz_abbr()}): {its[0]['why']}" for target, its in groups.items()]
        parts = parts[:INBOX_FLAG_LINES] + ([f"+{len(parts) - INBOX_FLAG_LINES} more session(s)"] if len(parts) > INBOX_FLAG_LINES else [])
        inbox_flag_send(keeper, f"[stackshot] Lines are waiting in the server's inbox for running or sleeping sessions (more than {mins:g} min): " + "; ".join(parts)
                                 + ". Usual causes: two sessions carrying one name, a puller that is not taking them, a sleeping session whose wake is late (a line held on purpose, by a relaunch hold or a pause, is not reported). They are in the inbox until a puller takes them; nothing is lost.")
        told.append(keeper)
    else:
        print("inbox: nobody to tell about the waiting lines ([fleet] operator_session is unset or retired with no keeper)", file=sys.stderr, flush=True)
    return told


def _usable(name: str) -> bool:
    """Can a call to this session be read now: the registry does not list it as retired, it is not marked retired on its page, and its pane is not gone past the grace (a relaunch under way is not gone). `name` may be the session's permanent id or an old
    name as well: the page is read under the name it lists the session by now."""
    if not name:
        return False
    if _vm.stands(name):
        return True
    try:
        roles = _anc.session_roles()
        if _sr.retired(name) or (roles.get(_sr._role_name(roles, name)) or {}).get("retired"):
            return False
        row = _sessions_index().get(_sr.resolve(name) or name)
        return row is None or _lv.present(row)      # no heartbeat row at all is no sign of an ended pane (a machine that has not reported): only a row gone past the grace says so
    except Exception:  # noqa: BLE001
        return True


def operator_session() -> tuple[str, bool]:
    """([fleet] operator_session as the session it names now, whether that is a session the registry knows). The setting is a name, an alias or a session id; a renamed session is followed to its present
    name. ("", False) when unset. A value the registry cannot place (or no registry to ask) comes back as written, with False."""
    op = str(_cfg.get("fleet", "operator_session") or "").strip()
    if not op:
        return "", False
    try:
        sid = _sr.resolve(op)
        if sid:
            return (_sr.display_name(sid) or op), True
    except Exception:  # noqa: BLE001
        pass
    return op, False


def fallback_taker(project: str = "", awake_only: bool = False) -> str:
    """The session a call that must not end at nobody is made to, first that can be read now: the board's operator ([fleet] operator_session: a name, alias or id; a renamed session is followed to its present name;
    one that is retired or whose pane is gone is skipped), the keeper of `project` (page_keeper), the lead of `project` (anchors.chore_main), then the operator whatever its state, so the call names someone and the
    journal says who. "" only when the board names no operator and no session of the project can be found. With `awake_only` a session counts only when `awake` (its pane takes a wake), and the last rung, the operator whatever its state, is not
    taken: "" when none of the three is awake (the recovery request asks for it first and falls back to the plain answer). Each rung that names the board's front agent behind the board's `back` field gives its back session (anchors.past_door). With no `project` the operator's own project stands in for it, as the keeper of a retired operator always did."""
    op, known = operator_session()
    op = _anc.past_door(op)          # the board's front agent behind the board's `back` field is named by no pick: its back session stands in
    registry = _sr.available()
    if op and (known or not registry) and _usable(op) and (not awake_only or awake(op)[0]):
        return op
    proj = str(project or "").strip()
    if not proj and op:
        try:
            proj = str((_anc.session_roles().get(op) or {}).get("project") or "")
        except Exception:  # noqa: BLE001
            proj = ""
    if proj:
        for pick in (lambda: _telling.page_keeper(proj), lambda: _anc.chore_main(proj)):
            try:
                who = _anc.past_door(str(pick() or "").strip())
            except Exception:  # noqa: BLE001
                who = ""
            if who and _usable(who) and (not awake_only or awake(who)[0]):
                return who
    return "" if awake_only else op


def _agent_state(who: str, now: float) -> Any:
    """The agent-state snapshot's reading of `who` (audit/agent_state.py `state_of`; the name as written, then as the sessions index labels it). Never raises: an unreadable snapshot is "unknown"."""
    _as = _save_hooks().audit_mod("agent_state")
    try:
        label = _sr._session_label(str(who or ""))
    except Exception:  # noqa: BLE001
        label = ""
    return _as.state_of(who, now, _as.snapshot(), (label,) if label else ())


def awake(name: str, now: float | None = None) -> tuple[bool, str]:
    """(True, "") when a wake sent to `name` starts a turn: its pane is in a turn or idle at the prompt. (False, why) when the pane is asleep (the sessions index marks it sleeping, or the agent-state snapshot's pane word
    is `sleeping`), runs only a shell (`NO_PANE`: claude is gone) or the session is retired or gone: a line sent there is queued or lost, not read. The snapshot's `shell` word is not that: it is a pane whose turn is over with a background task
    running (salamander lib/agentstate.py: `no turn (background shell)`), claude is alive there, so it is not `NO_PANE`, and a wake is sent to it and not rerouted. Salamander's contract does not say that a typed line starts a turn there:
    `audit_ticks._pane_idle` counts only the `idle` word as a started turn, and stays stricter than this. A session the snapshot cannot place (stale, torn, not named) is not called asleep: "as before", (True, "")."""
    now = time.time() if now is None else now
    if not str(name or "").strip():
        return False, "no session is named"
    if not _usable(name):
        return False, "the session is retired or its pane is gone"
    if _vm.stands(name):
        return True, ""      # what this board's rows say of its pane is an old machine's
    try:
        idx = _sessions_index()
        byid = idx.get(_sr.resolve(name) or name)
        rows = [r for r in idx.values() if isinstance(r, dict) and r.get("name") == name] + ([byid] if isinstance(byid, dict) else [])
        if rows and not any(_lv.running(r) for r in rows):
            if any(_lv.present(r) for r in rows):
                return True, ""      # being relaunched: the line waits for the new process
            return False, "its pane is gone"
        slept = next((_lv.sleeping(r) for r in rows if _lv.sleeping(r)), "")
        if slept and not any(_lv.running(r) and not _lv.sleeping(r) for r in rows):
            return False, f"its pane is asleep (since {slept})"
        _as = _save_hooks().audit_mod("agent_state")
        st = _agent_state(name, now)
        if st.state == _as.UNKNOWN:
            return (False, "its pane runs a shell, claude is gone") if _as.NO_PANE in st.why else (True, "")
        if st.pane == "sleeping":
            return False, "its pane is asleep"
    except Exception as e:  # noqa: BLE001  — a read that fails calls nothing asleep
        print(f"wake: the pane state of {name} could not be read ({e.__class__.__name__}: {e}); treated as awake", file=sys.stderr, flush=True)
        return True, ""
    return True, ""


def known(name: str) -> bool:
    """Does the registry or a heartbeat know the session `name` names (a cloud session, `cse_…`, is in neither and counts as known). A read that fails knows it."""
    try:
        idx = _sessions_index()
        return name.startswith("cse_") or bool(_sr.resolve(name)) or name in idx or any(isinstance(r, dict) and r.get("name") == name for r in idx.values())
    except Exception:  # noqa: BLE001
        return True


def wake_taker(project: str = "", mover: str = "", now: float | None = None, skip: Callable[[str], str] | None = None) -> tuple[str, list[str]]:
    """Who takes a wake or hand-over meant for `mover` (the item's mover, or the session handed the item): the first of its own session, the board's operator ([fleet] operator_session, fleet_builder), the keeper of `project`
    (page_keeper) and the lead of `project` (anchors.chore_main) that is `awake` (a fallback rung, not the mover, also has to be `known`). A front agent is never on the order, whatever rung names it (the board's front agent behind the board's `back` field too, which may be another board's: front_door.door_for): it is only the person's contact, and work for it does not arrive by fallback
    (the mover itself is asked first, as ever). → (the session, the rungs passed over as "<rung> <name>: <why>"); ("", tried) when none is, and the caller records the wake undelivered. The mover itself comes back when it is awake:
    nothing is rerouted. Each session counts once. `skip(who)`: the caller's own reason to pass a session over ("" for none), asked of every rung, the mover's too."""
    now = time.time() if now is None else now
    proj = str(project or "").strip()
    rungs: list[tuple[str, str]] = [("session", str(mover or "").strip())]
    for rung, pick in (("operator", lambda: operator_session()[0]), ("keeper", lambda: _telling.page_keeper(proj) if proj else ""), ("lead", lambda: _anc.chore_main(proj) if proj else "")):
        try:
            rungs.append((rung, str(pick() or "").strip()))
        except Exception:  # noqa: BLE001
            rungs.append((rung, ""))
    tried: list[str] = []
    seen: set[str] = set()
    for rung, who in rungs:
        if not who:
            continue
        key = _sr.resolve(who) or who.casefold()
        if key in seen:
            continue
        seen.add(key)
        if rung != "session" and (_telling.front_sender(who) or _front_door.door_for(who)):
            tried.append(f"{rung} {_sr.display_name(who) or who}: a front agent takes no work by fallback")
            continue
        ok, why = awake(who, now)
        if ok and rung != "session" and (v := _vm.of(who)) and v.state != "live":
            ok, why = False, "its VM has no report of it"      # a fallback is a receiver that is there
        if ok and rung != "session" and not known(who):
            ok, why = False, "no heartbeat or registry knows it"
        if ok and skip and (why := skip(who)):
            ok = False
        if ok:
            return who, tried
        tried.append(f"{rung} {_sr.display_name(who) or who}: {why}")
    return "", tried


def fleet_builder() -> str:
    """The session a fleet recovery is asked of: the fleet operator ([fleet] operator_session, the session that runs the fleet), or, when that session is retired, renamed away or gone, the keeper of its project, that
    project's lead, and last the operator itself (`fallback_taker`). "" only when no operator is set and no project names one."""
    return fallback_taker("")


def fleet_names() -> dict[str, str]:
    """letter → fleet name, from each machine's live state (a letter with no state stays a letter)."""
    return {L: _fleet.current_name(_fleet.read(L, "machine").get("fleet") or L) for L in _fleet.letters()}
