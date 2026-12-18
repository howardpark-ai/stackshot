"""seams.py: the one file of the board health check that calls the other passes' functions about panes, wakes, hand-overs and the fleet's fallback. Everything else in health/ asks through these; when one of those
passes changes how it tells a pane is awake, how it sends a notice or whom it falls back to, this file is where the check follows it.

  pane(who)                  busy | idle | shell | asleep | gone | none | remote: what the session's pane is doing now
  awake(who)                 the pane is awake and a turn is running or ready for one (busy, idle, or a pane of another machine the heartbeat shows running): a sleeping, shell-only or gone pane is not
  taken(who)                 the pane is working now (busy): a session that is awake but idle has not taken the item
  tell(gid, to, text)        one notice to `to` through the notice path that wakes a sleeping pane → (sent, why)
  keeper(project)            the project's keeper session (the page's keeper)
  lead(project)              the project's lead session
  board_operator()           this board's own [fleet] operator_session, as it is named now
  main_operator()            the main board's operator session, as it is named now
  front_of(meta)             the item's owner front agent
  move(item, gid, frm, to, why, now)   the item-side write of a hand-over to `to` (the audit's orphan hand-over), in place
  msg_rows(floor)            the logged messages since `floor`
  wrote(gid, who, since)     did the session write the item since
  shown(gid)                 the item's id as people read it
"""
from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any


def _status(who: str) -> str:
    from stackshot.service import handoff as _h
    try:
        st = _h.handoff_status(who)
    except Exception:  # noqa: BLE001
        return ""
    return str((st or ("", 0))[0] or "")


def _rows(who: str) -> list[dict[str, Any]]:
    from stackshot.service import handoff as _h
    from stackshot.fleet import sessions_registry as _sr
    idx = _h._sessions_index()
    names = {x for x in (who, _sr.display_name(_sr.resolve(who) or "") if _sr.available() else "") if x}
    return [r for k, r in idx.items() if isinstance(r, dict) and (r.get("name") in names or k == who)]


def pane(who: str) -> str:
    """What the session's pane is doing: busy (a turn is running), idle (awake, waiting at its prompt; this includes a pane whose turn is over with a background task running, which the CLI calls `shell` and which takes a line), shell (the process is a bare shell, claude is gone), asleep (every running row of it sleeps), gone (a retired session
    or a pane that ended), none (no heartbeat row at all), remote (running on another machine: the server cannot see its turn, so it counts as working), or "" for a name that is no session (a person). An unreadable snapshot makes a bare shell read as idle for one look: bounded, because the wake marks the mover tried and the next look reroutes."""
    from stackshot.service import handoff as _h
    from stackshot.fleet import liveness as _lv
    who = str(who or "").strip()
    if not who:
        return ""
    try:
        why = _h.handoff_pane(who)
    except Exception:  # noqa: BLE001
        why = ""
    if why:
        return "none" if "no pane of it is in the heartbeat" in why else "gone"
    st = _status(who)
    if st == "shell":
        # The CLI's word for "turn over, a background task still running": claude waits at the prompt and takes a line. Only a pane whose claude is gone (the wake path's NO_PANE) is a bare shell.
        from stackshot.service import fleet_events as _fe
        return "idle" if _fe.awake(who)[0] else "shell"
    if st in ("busy", "idle"):
        return st
    try:
        run = [r for r in _rows(who) if _lv.running(r)]
    except Exception:  # noqa: BLE001
        run = []
    if run and all(_lv.sleeping(r) for r in run):
        return "asleep"
    return "remote" if run else "none"


def awake(who: str) -> bool:
    # Not fleet_events.awake: a pane that cannot be read counts as not awake here, which is stricter than there, except for a `shell` pane, which pane() decides with fleet_events.awake (an unreadable or stale snapshot counts as awake there).
    return pane(who) in ("busy", "idle", "remote")


def taken(who: str) -> bool:
    return pane(who) in ("busy", "remote")


def tell(gid: str, to: str, text: str) -> tuple[bool, str]:
    """One notice to `to` about `gid`: a wake the front gate lets through (kind exempt), sent in the background and waited for. → (it was delivered or queued, the failure in words)."""
    from stackshot.service import telling as _t
    res: dict[str, Any] = {}
    try:
        th = _t.tell_kind("exempt", gid, to, text, tag="health", result=res)
        if th is not None:
            th.join(timeout=120)
    except Exception as e:  # noqa: BLE001
        return False, f"{e.__class__.__name__}: {e}"
    return bool(res.get("ok")), str(res.get("why") or ("" if res.get("ok") else "not sent"))


def keeper(project: str) -> str:
    from stackshot.service import telling as _t
    try:
        return str(_t.page_keeper(project) or "").strip() if project else ""
    except Exception:  # noqa: BLE001
        return ""


def lead(project: str) -> str:
    from stackshot.anchors import anchors as _anc
    try:
        return str(_anc.chore_main(project) or "").strip() if project else ""
    except Exception:  # noqa: BLE001
        return ""


def board_operator() -> str:
    from stackshot.service import fleet_events as _fe
    try:
        return str(_fe.operator_session()[0] or "")
    except Exception:  # noqa: BLE001
        return ""


def usable(name: str) -> bool:
    """Is the session one a call can be made to: not retired, its pane not gone."""
    from stackshot.service import fleet_events as _fe
    try:
        return bool(name) and bool(_fe._usable(name))
    except Exception:  # noqa: BLE001
        return False


def main_operator() -> str:
    """The main board's `[fleet] operator_session` as the session it names now. A board other than the main one asks the main board's config (STACKSHOT_MAIN_CONFIG, set by the registry run), since
    its own config may name no operator; a renamed session is followed to its present name. "" when none is set."""
    from stackshot.core import config as _cfg
    from stackshot.fleet import sessions_registry as _sr
    op = ""
    cfg = os.environ.get("STACKSHOT_MAIN_CONFIG", "").strip()
    if cfg and Path(cfg).is_file():
        try:
            op = str((tomllib.loads(Path(cfg).read_text(encoding="utf-8")).get("fleet") or {}).get("operator_session") or "").strip()
        except (OSError, ValueError):
            op = ""
    if not op:
        op = str(_cfg.get("fleet", "operator_session") or "").strip()
    if not op:
        return ""
    try:
        sid = _sr.resolve(op)
        if sid:
            return _sr.display_name(sid) or op
    except Exception:  # noqa: BLE001
        pass
    return op


def front_of(meta: dict[str, Any]) -> str:
    """The item's owner front agent: its contact, else [stall] alarm_contact."""
    from stackshot.service import stall_alarm as _sa
    try:
        return str(_sa.contact_of(meta) or "")
    except Exception:  # noqa: BLE001
        return ""


def move(item: dict[str, Any], gid: str, frm: str, to: str, why: str, now: float) -> None:
    """The item-side write of a hand-over from `frm` to `to` (needs, the stored mover, the hand-off record and a History line), as the audit's hand-over to the closest live agent makes it. The caller saves."""
    from stackshot.service import handoff as _h
    from stackshot.waits import handoff as _ho
    _h.handoff_write_move(item, _ho.Step("move", gid, why, frm=frm, to=to, via="orphan"), now)


def msg_rows(floor: float) -> list[dict[str, Any]]:
    from stackshot.service import messaging as _m
    try:
        return _m._read_log(floor)[0]
    except Exception:  # noqa: BLE001
        return []


def wrote(gid: str, who: str, since: float) -> bool:
    from stackshot.service import telling as _t
    try:
        return bool(_t.touched(gid, who, since))
    except Exception:  # noqa: BLE001
        return False


def shown(gid: str) -> str:
    from stackshot.github import ghsync as _gh
    return _gh.shown(gid)
