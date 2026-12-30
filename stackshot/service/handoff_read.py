"""handoff_read.py: what a hand-off is, read and worded, with nothing sent: whether the machinery is on, its minutes, whether two names are one session, the session's pane on this box, the project's builder, the peer case and the notice's text.

service/handoff.py records, delivers and clocks a hand-off, and sends its notices through service/telling.py. The telling reads the hand-off too, so what it reads stands here, below both: this module imports
neither of them. The session ids come through the hand-off's hooks (service/handoff_hooks.py).

Imports point down only: the domain, core and the hooks."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from stackshot.anchors import anchors as _anc
from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.fleet import liveness as _lv
from stackshot.fleet import sessions_registry as _sr
from stackshot.fleet.sessions_registry import _session_label, _sessions_index
from stackshot.github import ghsync as _gh
from stackshot.model import holders as _holders
from stackshot.model import model as _model
from stackshot.model import steps as _steps
from stackshot.model.bullet_text import _clip_line
from stackshot.model.ids import notice_link
from stackshot.model.item import meta_of
from stackshot.service.handoff_hooks import hooks as _hooks
from stackshot.waits import handoff as _ho

CLI_SESSIONS = Path.home() / ".claude" / "sessions"    # the CLI's own registry of its panes on this box (push.py reads it too): status busy | idle | shell and when it changed


def handoff_on() -> bool:
    """[model] handoff (default true): the hand-off machinery. false: no record is written, no clock runs, no gone mover is looked for, no hand-off is refused for a dead pane."""
    return bool(_cfg.get("model", "handoff", default=True))


def handoff_num(key: str, default: float) -> float:
    try:
        v = float(_cfg.get("model", key, default=default))
        return v if v > 0 else default
    except (TypeError, ValueError):
        return default


def ho_same(a: Any, b: Any) -> bool:
    """Two references are one session: the same text, the same registry session, or the same canonical id (as the guards resolve sessions); the owner only with himself."""
    a, b = str(a or "").strip(), str(b or "").strip()
    if not a or not b:
        return False
    if a.casefold() == b.casefold():
        return True
    if _members.is_member(a) or _members.is_member(b):
        return _members.is_member(a) and _members.is_member(b)
    try:
        s = _sr.same(a, b)
        if s is not None:
            return bool(s)
    except Exception:  # noqa: BLE001
        pass
    return _hooks().session_id(a) == _hooks().session_id(b)


def handoff_registered(who: str, idx: dict[str, Any] | None = None) -> bool:
    """Is there a row in the CLI's registry on this box for the session `who`, of any kind and of a live process (`liveness.registered`)? The names and ids are `handoff_pane_row`'s."""
    w = str(who or "").strip()
    idx = _sessions_index() if idx is None else idx
    names = {x for x in (w, _session_label(w)) if x}
    ids = {w, _hooks().session_id(w)} | {k for k, r in dict.items(idx) if isinstance(r, dict) and r.get("name") in names}
    return _lv.registered(names, ids, CLI_SESSIONS)


def handoff_pane_row(who: str, idx: dict[str, Any] | None = None) -> tuple[float, dict[str, Any]] | None:
    """(the epoch second its status last changed, the row) of a pane on this box, from the CLI's own registry (~/.claude/sessions/<pid>.json; push.py reads the same): None for a
    session this box does not run. Only an interactive pane's row counts (`kind` == "interactive": a headless `claude -p` of the same session is no pane that holds a notice), its
    process must be alive, and the most recently updated row wins. The one place both `handoff_status` and `handoff_started` read, so the two never disagree about which row is the pane."""
    w = str(who or "").strip()
    idx = _sessions_index() if idx is None else idx
    names = {x for x in (w, _session_label(w)) if x}
    ids = {w, _hooks().session_id(w)} | {k for k, r in dict.items(idx) if isinstance(r, dict) and r.get("name") in names}
    return _lv.pane_row(names, ids, CLI_SESSIONS)       # the shared engine reads the registry; CLI_SESSIONS is read at call time


def handoff_builder(project: str) -> list[str]:
    """Where a hand-off nobody took falls first: the project's BUILDER alone (anchors.builder_of, which front_only reads too: the builder the roster stores for the
    project or its hub; not every background agent on the page). A list of one, or none."""
    return _anc.builder_of(project)


def handoff_peer(item: dict[str, Any], who: str) -> bool:
    """Is the open hand-off of `item` to the front agent `who` a peer's (front_handed_by_peer: a session some page lists handed the item to a live front agent of the item's own front-only project, so a project that lists a
    background agent, another project's front agent, a sender no page lists and the owner never are), and does `who` have someone above it to ask? The project's -main agent does not (nor does a project with none): the ladder's last rung asks the -main agent, and
    with none or with the quiet one being it the request would fall to the fleet's builder, so a hand-off there stays unclocked as before. The hander is never told anything; only `who` and, at the ladder's end, the -main agent are."""
    try:
        proj = str((meta_of(item)).get("project") or "")
        r = _ho.record_of(item)
        if not r or r.get("taken_at") or not (ho_same(r.get("to"), who) or ho_same(r.get("to_id"), who)) or not front_handed_by_peer(r, who, proj):
            return False      # a taken hand-off is no one's to watch (the stall pass treats the item as any quiet one)
        main = _anc.own_main(proj)      # the project's front/-main agent itself, not its back session: a front agent that is its own project's -main has no one above it (the ladder's last rung asks anchors.chore_main instead, pane_recovery._recovery_target: in a project with a background agent and no front that is its lead, which this does not count as someone above)
        return bool(main) and not (ho_same(main, who) or _hooks().session_id(main) == (_hooks().session_id(who) or who))
    except Exception:  # noqa: BLE001  — an extra: a failed read keeps the exemption
        return False


def handoff_minutes() -> float:
    return handoff_num("handoff_minutes", _ho.MINUTES)


def handoff_text(gid: str, item: dict[str, Any], r: dict[str, Any], again: bool = False) -> str:
    """The notice a hand-off sends. `again`: the second one, after the pane was relaunched before the item was written to; it says so. A record whose mover was reminded
    (`reminded_at`) words it as the reminder: the item was handed over, no work on it has started, start its subagent alongside the current work."""
    meta = meta_of(item)
    nxt = _clip_line((_steps.shown(meta.get("next")).strip().splitlines() or [""])[0], 160)
    by = _session_label(str(r.get("from") or "")) or "a session"      # the sender as its current name, whatever the record holds (a permanent id, an old name)
    if float(r.get("reminded_at") or 0) > float(r.get("resent_at") or 0):      # the later of the two is what this notice is (a reminder's retry stays a reminder; a resend after it is a resend)
        if handoff_peer(item, str(r.get("to") or "")):      # a front agent has no subagent to start: it takes the item by working it, or hands it back
            return (f"[stackshot] reminder: {_gh.shown(gid)} was handed to you by {by} and no work on it has started in {handoff_minutes():g} min: {_anc.notice_title(item)} ({meta.get('project') or ''})"
                    + (f"; next: {nxt}" if nxt else "")
                    + f". Take it by marking a step done, or by writing a work line set to in progress or done (a note does not count), or hand it back (sender={by!r}). → {notice_link(gid)}")
        return (f"[stackshot] reminder: {_gh.shown(gid)} was handed to you by {by} and no work on it has started in {handoff_minutes():g} min: {_anc.notice_title(item)} ({meta.get('project') or ''})"
                + (f"; next: {nxt}" if nxt else "")
                + f". Start its subagent alongside the current work (or hand it back, sender={by!r}); starting work on it (a step marked done, a step status in progress) counts as taking it; a note does not. → {notice_link(gid)}")
    words = _clip_line(str(r.get("words") or ""), 240)      # a front agent's hand-off to a sibling carries the owner's words that allowed it
    return (f"[stackshot] {_gh.shown(gid)} is handed to you by {by}" + (f", on {_model.member_word()}'s words: \"{words}\"" if words else "") + (" (sent again: your pane restarted before the item was written to)" if again else "")
            + f": {_anc.notice_title(item)} ({meta.get('project') or ''})" + (f"; next: {nxt}" if nxt else "")
            + f". Do your part and close it or hand it back (sender={by!r}); starting work on it (a step marked done, a step status in progress) counts as taking it; a note does not. → {notice_link(gid)}")


def front_handed_by_peer(rec: dict[str, Any], to: str, project: str) -> bool:
    """Is the hand-off `rec` (to the front agent `to`) one a session that some project page lists made to a front agent of a front-only project (anchors.front_only; the case gates.fix_front_mover lets through)?"""
    try:
        _roles, key = _holders._role_of(to)
        return bool(key) and _holders._front_handover_ok(str(rec.get("from") or ""), key, project)
    except Exception:  # noqa: BLE001
        return False
