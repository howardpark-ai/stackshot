"""autospawn.py: the server asks sala for a scoped engineer on an idle item, once a minute (the runner's `autospawn_tick`). Stage 1 of the plan for engineers on idle items.

An open p1 or p2 item its project's lead moves, with no real progress for [autospawn] idle_minutes (60), while that lead holds more than [autospawn] busy_over (6) STARTED items counted over EVERY board of this
machine (core/boards.py; started is `hand_idle.started_reason`, the balancer's reading), and with no scoped engineer on it, gets one `sala op spawn --auto` request that names the item as `<board>#N`. The server counts the caps first ([autospawn] per_project 3, total 9): over a
cap nothing is asked and a project's lead (of [autospawn] escalate_project, else of the item's project) gets one message with the item and the cap; a message that was not delivered or queued (no lead, or the send or push failed) is a log line `escalation_unsent` and is tried again at the item's next refusal. The rules (progress, the limits, sala's exit codes) are in waits/autospawn.py; the clock is the stalled-item alarm's
(`last_progress`, and the first sight of the item in scope for its mover).

OFF unless `[autospawn] enabled = true`: then the pass does nothing, writes nothing and asks sala nothing. sala's door is off by default as well, so the request FAILS CLOSED: exit 10 leaves a log line and is asked
again in an hour. With [vm_jobs] sala on there is no spawn: the board's back session gets one message naming the project, item and wanted lead, and no cap is read (`_by_hand`). State: <state>/autospawn.json {"seen": {item: {mover, since}}, "items": {item: {code, at, tries, active, told, project, lead, name, lane}}}. Log: <state>/autospawn.log, one JSON object a line
{at, when, event, item, lead, project, name, lane, code, why}; event "spawn" is a spawn, the weekly report counts those (a later stage adds "retire"). The pass writes nothing on the item itself.

Imports point down only: this module imports the domain, core and the services beside it, never web/ and never audit/."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from stackshot.anchors import anchors as _anc
from stackshot.core import vm_jobs as _vmjobs
from stackshot.core import agentbox as _ab
from stackshot.core import board_fields as _bf
from stackshot.core import boards as _boards
from stackshot.core import config as _cfg
from stackshot.core import filecache as _filecache
from stackshot.core.lines import append_record
from stackshot.core import passmemo as _passmemo
from stackshot.core import proc as _proc
from stackshot.core import readonly as _ro
from stackshot.fleet import fleet as _fleet
from stackshot.fleet import liveness as _lv
from stackshot.fleet import sessions_registry as _sr
from stackshot.github import ghsync as _gh
from stackshot.core.store import _item_files, file_is_test
from stackshot.service import handoff as _handoff
from stackshot.service import item_read as _item_read
from stackshot.service import stall as _stallsvc
from stackshot.service import stall_alarm as _alarm_svc
from stackshot.service import audit_ticks as _ticks
from stackshot.service import telling as _telling
from stackshot.service.save_hooks import hooks as _save_hooks
from stackshot.service.stall_hooks import hooks as _hooks
from stackshot.service.store import _load_open
from stackshot.model import last_activity as _la
from stackshot.waits import autospawn as _as
from stackshot.waits import handoff as _ho
from stackshot.waits import stall as _stall
from stackshot.waits import watchers as _watch
from stackshot.model.item import is_open, meta_of
from stackshot.core import atomic as _atomic



def state_path() -> Path:
    return _cfg.state("autospawn.json")


def log_path() -> Path:
    return _cfg.state("autospawn.log")


def enabled() -> bool:
    """[autospawn] enabled (default false): only a true switches the feature on."""
    return _cfg.AUTOSPAWN_ENABLED.value()


def load() -> dict[str, dict[str, Any]]:
    try:
        d = json.loads(state_path().read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        d = {}
    d = d if isinstance(d, dict) else {}
    return {k: (d.get(k) if isinstance(d.get(k), dict) else {}) for k in ("seen", "items")}


def save(d: dict[str, dict[str, Any]]) -> None:
    try:
        p = state_path(); p.parent.mkdir(parents=True, exist_ok=True)
        _atomic.write_text(p, json.dumps(d, indent=1) + "\n", tmp=p.with_suffix(".tmp"))
    except Exception as e:  # noqa: BLE001
        print(f"autospawn: state not saved: {e}", file=sys.stderr, flush=True)


def log_line(now: float, event: str, gid: str, rec: dict[str, Any], why: str = "") -> None:
    """One line of the log the weekly report reads."""
    try:
        when = dt.datetime.fromtimestamp(now, _hooks().zone()).isoformat(timespec="seconds")
        line = {"at": now, "when": when, "event": event, "item": gid, "lead": rec.get("lead", ""), "project": rec.get("project", ""),
                "name": rec.get("name", ""), "lane": rec.get("lane", ""), "code": rec.get("code"), "why": why}
        append_record(log_path(), line)
    except Exception as e:  # noqa: BLE001
        print(f"autospawn: log line not written: {e}", file=sys.stderr, flush=True)


def lead_of(project: str) -> str:
    """The project's lead: its builder (anchors.builder_of), "" when it has none."""
    try:
        b = _anc.builder_of(project)
    except Exception:  # noqa: BLE001
        b = []
    return b[0] if b else ""


def started_counts(now: float | None = None) -> dict[str, int]:
    """{a builder: how many STARTED items it holds}, counted over every board of this machine (this one's store and each board of boards_dir that can be read). An item is the builder's when it is open and its
    metadata names the builder as mover; it is started by the audit's own reading (`hand_idle.started_reason`: a taken hand-off, a step in progress or done, a running subagent, an anchor, a pull request event).
    Names of one session under an old and a new name are one builder."""
    now = time.time() if now is None else now
    try:
        stores = [b.store for b in _boards.listing()[0] if b.store is not None]
    except Exception as e:  # noqa: BLE001
        print(f"autospawn: boards not listed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        stores = [_boards.main_board().store]
    hi = _save_hooks().audit_mod("hand_idle")
    same, anchored = _ticks._same_session(), _ticks._anchored_check()
    out: dict[str, int] = {}
    for store in stores:
        try:
            for d in sorted(store.iterdir()):
                if not (d.is_dir() and len(d.name) == 1 and d.name.isalpha()):
                    continue
                for p in d.glob("*.json"):
                    if p.name.startswith(".") or not p.stem.isdigit() or file_is_test(p):
                        continue
                    try:
                        it = _filecache.read_json_copy(p)
                        meta = it.get("metadata") if isinstance(it, dict) else None
                        mover = str(meta.get("mover") or "").strip() if isinstance(meta, dict) else ""
                        if not mover or not is_open(it):
                            continue
                        key = next((k for k in out if same(k, mover)), mover)
                        out.setdefault(key, 0)
                        if hi.started_reason(it, mover, now, same, lambda x, g=f"{d.name}{p.stem}": anchored(g, x)):
                            out[key] += 1
                    except Exception:  # noqa: BLE001  — an item that cannot be read is not counted
                        continue
        except OSError as e:
            print(f"autospawn: store {store} not read: {e}", file=sys.stderr, flush=True)
    return out


def lead_load(lead: str, now: float | None = None) -> int:
    """How many STARTED items `lead` holds, counted over every board of this machine (`started_counts`)."""
    return sum(n for k, n in started_counts(now).items() if _handoff.ho_same(k, lead))


def counts(now: float | None = None) -> list[dict[str, Any]]:
    """What the server shows per builder: the started items it holds, the cap they are read against, the engineers asked for (pending) and running, with the caps per project and in all. A builder is listed when it holds
    a started item or has an engineer asked for. Off: nothing. In builder order."""
    if not enabled():
        return []
    over = _cfg.AUTOSPAWN_BUSY_OVER.value()
    per_project = _cfg.AUTOSPAWN_PER_PROJECT.value()
    total = _cfg.AUTOSPAWN_TOTAL.value()
    held = started_counts(now)
    recs = [r for r in load()["items"].values() if _as.live(r)]
    names = sorted({*(k for k, n in held.items() if n), *(str(r.get("lead") or "") for r in recs)} - {""}, key=str.casefold)
    rows = []
    for name in names:
        mine = [r for r in recs if _handoff.ho_same(r.get("lead"), name)]
        rows.append({"builder": name, "started": sum(n for k, n in held.items() if _handoff.ho_same(k, name)), "cap": over,
                     "asked": sum(1 for r in mine if _as.asked(r)), "running": sum(1 for r in mine if r.get("active")), "per_project": per_project, "total": total})
    return rows


def counts_line(row: dict[str, Any]) -> str:
    return _as.counts_line(row)


def status(now: float | None = None) -> dict[str, Any]:
    """The counts for the status route and a session: {"enabled", "lines": one `counts_line` per builder, "builders": the rows}."""
    rows = counts(now)
    return {"enabled": enabled(), "lines": [counts_line(r) for r in rows], "builders": rows}


def sala_exe() -> str:
    return _cfg.AUTOSPAWN_SALA.value() or os.environ.get("STACKSHOT_SALA") or shutil.which("sala") or os.path.expanduser("~/.local/bin/sala")


QUEUED = re.compile(r"^queued op \S+: salamander spawn (\S+)", re.M)      # sala's line for a queued spawn: the only place it names the engineer


def session_alive(name: str, lead: str, now: float) -> bool | None:
    """Is the engineer `name` live (present in the sessions index: running, asleep, or gone within the grace)? None when that cannot be told: a machine's sessions file unread, or no
    live row of `lead` on a machine whose puller is checking in (the engineer starts beside its lead, so a silent or unknown box may hold it unseen). A record with no name (saved before the name was read, or one sala
    named none for) matches no row, so the same two conditions decide it."""
    try:
        idx = _sr._sessions_index()
        if idx.unreadable:
            return None
        rows = [r for r in idx.values() if isinstance(r, dict)]
        if name and any(_handoff.ho_same(r.get("name"), name) and _lv.present(r, now) for r in rows):
            return True
        boxes = {str(r.get("machine") or "") for r in rows if _handoff.ho_same(r.get("name"), lead) and _lv.running(r)}
        return False if boxes and all(_lv.machine_online_ok(_fleet.read(b, "machine")) for b in boxes) else None
    except Exception as e:  # noqa: BLE001
        print(f"autospawn: liveness of {name} not read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return None


def ask_sala(gid: str, project: str, lead: str, board: str) -> tuple[int | None, dict[str, Any]]:
    """The one request, sala's own auto-spawn door (docs/stackshot-contracts.md, interface 42): `sala op spawn --auto --item <board>#N --project <page key> --lead NAME --from stackshot-auto`, nothing else
    (no words, name, mandate, lane, kind, reason or role: sala fills them) → (exit code, the JSON object sala printed, {} when none). `board` is the board's name as shown on it (`ghsync.id_prefix`), `gid` the
    item's store id, whose number is the N. The code is None for a call that did not end in [autospawn] sala_timeout seconds (a stuck spawn: `waits.autospawn.STUCK`) and 127 for a sala that cannot be started;
    2 (a defect of this request, sala's own code for a wrong shape) is returned without any call for an option-like word or an id that has no number."""
    limit = _cfg.AUTOSPAWN_SALA_TIMEOUT.value()
    number = str(gid or "")[1:]
    if _as.refusable(gid, project, lead, board) or not board or not number.isdigit() or _gh.is_local(gid):
        return 2, {}        # an option-like word, or an item with no board number, never reaches the command line: read as sala's own wrong-shape code, never asked again
    cmd = [sala_exe(), "op", "spawn", "--auto", "--item", f"{board}#{number}", "--project", project, "--lead", lead, "--from", "stackshot-auto"]
    try:
        r = _proc.run(_ab.argv(cmd, remote_timeout=limit), text=True, timeout=limit, stdin=subprocess.DEVNULL, start_new_session=True)
    except subprocess.TimeoutExpired:
        return None, {}
    except OSError:
        return 127, {}
    out: dict[str, Any] = {}
    for ln in (r.stdout or "").splitlines():
        try:
            v = json.loads(ln)
        except ValueError:
            continue
        if isinstance(v, dict):
            out = v
            break
    queued = QUEUED.search(r.stdout or "")
    if r.returncode == 0 and queued and not out.get("name"):
        out = {**out, "name": queued.group(1)}
    return r.returncode, out


SEND_WAIT = 120.0      # seconds the pass waits for a report's push, above the push's own limit (telling.tell_woken)


def report_to(project: str) -> str:
    """Who hears of a refusal: the lead the roster stores for `project` (its `lead`, else its `builder`, as the router resolves it: anchors.stored_lead); never a front agent; "" when none."""
    try:
        got = _anc.stored_lead(project, lambda: _anc.builder_of(project), "autospawn_report") or _anc.builder_of(project)      # builder_of: the stand-in where the stored builder is retired
    except Exception:  # noqa: BLE001
        got = []
    return got[0] if got else ""


def escalate(gid: str, project: str, text: str) -> str:
    """One message about `gid` to the lead (`report_to`) of [autospawn] escalate_project, else of the item's `project`, waiting for the push's result: nothing resends a notice recorded on an item as undelivered
    (metadata.undelivered), so one that was not pushed is unsent here → "" when it was delivered or queued, else why it was not; it never raises."""
    try:
        proj = _cfg.AUTOSPAWN_ESCALATE_PROJECT.value() or project
        name = report_to(proj)
        if not name:
            print(f"autospawn: no lead to tell about {gid}", file=sys.stderr, flush=True)
            return "no lead to tell"
        said: dict[str, Any] = {}
        sending = _alarm_svc._send(name, proj, gid, text, result=said)
        if sending is not None:
            sending.join(SEND_WAIT)
        if said.get("repeat"):
            return "not sent: another line about the item just went to the session standing in for the lead"
        return "" if said.get("ok") else f"not delivered: {said.get('why') or 'no delivery result'}"
    except Exception as e:  # noqa: BLE001
        print(f"autospawn: the message to the lead about {gid} failed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return f"the send failed: {e.__class__.__name__}"


def _told(now: float, gid: str, rec: dict[str, Any], text: str) -> bool:
    """`escalate`, with a log line for a message that was not sent: the record stays untold, so the item's next refusal tries again."""
    why = escalate(gid, str(rec.get("project") or ""), text)
    if why:
        log_line(now, "escalation_unsent", gid, rec, why)
    return not why


def _said(gid: str, item: dict[str, Any], lead: str, project: str, why: str) -> str:
    return (f"[stackshot] no scoped engineer for {_gh.shown(gid)} \"{_anc.notice_title(item)}\" ({project}, lead {lead}): {why}. "
            f"The item has had no real progress while its lead holds more open p1/p2 items than it can take; the server asked for no engineer.")


def _by_hand(gid: str, item: dict[str, Any], lead: str, project: str) -> str:
    """[vm_jobs] sala: ask the board's back session for the engineer → "" when the message was delivered or queued, else why not; it never raises."""
    try:
        name = _bf.get(_bf.BACK)
        if not name:
            return "the board names no back session"
        text = (f"[stackshot] a scoped engineer is wanted for {_gh.shown(gid)} \"{_anc.notice_title(item)}\": project {project}, wanted lead {lead}. "
                f"The server starts none on this board and does not send this again: start it by hand.")
        said: dict[str, Any] = {}
        sending = _telling.tell_woken(gid, _hooks().session_id(name) or name, text, tag="autospawn", result=said)
        if sending is not None:
            sending.join(SEND_WAIT)
        return "" if said.get("ok") else f"not delivered: {said.get('why') or 'no delivery result'}"
    except Exception as e:  # noqa: BLE001
        return f"the send failed: {e.__class__.__name__}"


def autospawn_tick(now: float | None = None) -> list[str]:
    """The pass (the runner calls it every 60 s): the items sala spawned an engineer for in this pass, by gid. Roles and session rows are worked out once per pass."""
    with _passmemo.scope():
        return _pass(time.time() if now is None else now)


def _pass(now: float) -> list[str]:
    if not enabled() or _ab.closed() or _watch.holding() or _ro.is_read_only() or not _stallsvc.stall_on(now):
        return []
    mins = _cfg.AUTOSPAWN_IDLE_MINUTES.value()
    over = _cfg.AUTOSPAWN_BUSY_OVER.value()
    per_project = _cfg.AUTOSPAWN_PER_PROJECT.value()
    total = _cfg.AUTOSPAWN_TOTAL.value()
    per_pass = _cfg.AUTOSPAWN_PER_PASS.value()
    st = load()
    seen, recs = st["seen"], st["items"]
    keep_seen: dict[str, dict[str, Any]] = {}
    open_gids: set[str] = set()
    cand: list[tuple[float, str, dict[str, Any], str, str, str]] = []       # (idle since, gid, item, project, lead, mover)
    for gid, _p in _item_files():
        try:
            it = _load_open(gid)
            if it is None:
                continue
            open_gids.add(gid)
            meta = meta_of(it)
            if str(meta.get("priority") or "").strip().lower() not in _as.PRIORITIES or (recs.get(gid) or {}).get("active"):
                continue
            if _stall.not_due(it, now, lambda i_: _item_read._after_open(meta_of(i_))) or _alarm_svc.owner_waits(meta):
                continue
            who = _stallsvc.stall_mover(gid, it)
            project = str(meta.get("project") or "")
            if not who or not _ho.is_session_name(who) or not project:
                continue
            lead = lead_of(project)
            if not lead or not _handoff.ho_same(who, lead):
                continue
            rec = seen.get(gid) or {}
            since = float(rec.get("since") or 0) if rec.get("since") and _handoff.ho_same(rec.get("mover"), who) else now
            keep_seen[gid] = {"mover": who, "since": since}
            prog = _la.progress(it, now)
            old = recs.get(gid)
            moved = bool(old) and old.get("code") == _as.HANDED and not _handoff.ho_same(old.get("lead"), lead)      # another lead is wanted now
            if _as.idle(prog["at"] if prog else 0.0, since, now, mins) and (moved or _as.due(old, now)):
                cand.append((max(prog["at"] if prog else 0.0, since), gid, it, project, lead, who))
        except Exception as e:  # noqa: BLE001  — one item's failure never stops the rest
            print(f"autospawn: {gid} not looked at: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    for gid, r in recs.items():
        if gid in open_gids and r.get("active") and _as.no_session(r, session_alive(str(r.get("name") or ""), str(r.get("lead") or ""), now), now):
            r.update(active=False, ended="no_session")
            log_line(now, "no_session", gid, r, "no live session of the engineer")
    for gid in [g for g, r in recs.items() if (_as.live(r) or r.get("ended")) and g not in open_gids]:
        recs.pop(gid)       # the item closed: its engineer no longer counts toward the caps (a later stage retires it)
    st["seen"] = keep_seen
    out: list[str] = []
    loads: dict[str, int] = {}
    asked = 0
    board = _gh.id_prefix()
    by_hand = _vmjobs.sala_enabled()
    for _since, gid, it, project, lead, _who in sorted(cand, key=lambda c: (c[0], c[1])):
        try:
            if lead not in loads:
                loads[lead] = lead_load(lead, now)
            if not _as.busy(loads[lead], over):
                continue
            rec = {**(recs.get(gid) or {}), "project": project, "lead": lead}
            if by_hand:
                if asked >= per_pass:
                    break
                asked += 1
                why = _by_hand(gid, it, lead, project)
                rec.update(code=10 if why else _as.HANDED, at=now, active=False, capped=False)      # unsent: tried again as a closed door is, in an hour
                recs[gid] = rec
                log_line(now, "handover_unsent" if why else "handed_over", gid, rec, why)
                save(st)
                continue
            active = [r for g, r in recs.items() if g != gid and _as.live(r)]
            hit = _as.cap_hit(sum(1 for r in active if r.get("project") == project), len(active), per_project, total)
            if hit:
                rec.update(code=11, at=now, active=False, tries=int(rec.get("tries") or 0))
                if not rec.get("told"):
                    rec["told"] = _told(now, gid, rec, _said(gid, it, lead, project, hit))
                if not (recs.get(gid) or {}).get("capped"):
                    log_line(now, "cap_reached", gid, rec, hit)
                rec["capped"] = True
                recs[gid] = rec
                continue
            if asked >= per_pass:
                break       # the rest are still due: the next pass asks about them
            asked += 1
            code, got = ask_sala(gid, project, lead, board)
            eff = _as.STUCK if code is None else code
            o = _as.outcome(eff)
            rec.update(code=eff, at=now, tries=int(rec.get("tries") or 0) + 1, active=o.active, capped=False)
            if got.get("name"):
                rec["name"] = str(got["name"])[:80]
            if got.get("lane"):
                rec["lane"] = str(got["lane"])[:80]
            final_stuck = o.kind == "pending" and rec["tries"] >= 2
            if rec.get("last_kind") != o.kind or o.kind in ("spawned", "exists") or final_stuck:
                log_line(now, "spawn" if o.kind == "spawned" else o.kind, gid, rec, "sala exit " + ("timeout" if code is None else str(code)))
            rec["last_kind"] = o.kind
            if (o.escalate or final_stuck) and not rec.get("told"):
                rec["told"] = _told(now, gid, rec, _said(gid, it, lead, project, "sala " + ("could not take the request" if o.kind == "refused" else "reached its own cap" if o.kind == "cap_reached"
                                                                                              else "did not answer twice")))
            recs[gid] = rec
            save(st)        # per request: a crash later in the pass never loses a spawn already asked for
            if o.kind == "spawned":
                out.append(gid)
        except Exception as e:  # noqa: BLE001
            print(f"autospawn: {gid} not asked: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    save(st)
    return out
