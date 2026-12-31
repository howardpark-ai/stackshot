"""telling.py: who is told of a write, and how the notice goes: the senders, the gate in front of a front agent, the holds, the owner's, the observers' and the keeper's notices.

A write that changes an item is told to the sessions it concerns: the mover (`tell_owner`, `tell_owner_change`, `tell_owner_close`), the observers (`tell_observers`), the sessions the item now waits on
(`tell_needed`, `tell_decided`), the front agent a hand-back or a close reaches (`tell_handback`, `tell_close_owner`), the sessions that named a closed item (`tell_close_mentions`) and the keeper of the page when a
page update is owed (`pilot_relay`, `pilot_relay_many`, `writer_charge`). Every one of them ends in `tell_woken`, the one sender: it runs the front gate (`front_gate`: a front agent hears a notice only when the owner is there
for its pane and it touched the item), holds a notice that asks nothing of a background agent (`hold_notice`, waits/held.py), pushes the rest through the delivery script (`PUSH`) and records what came back undelivered.
Notices of stackshot's own that ask a front agent nothing never start its turn. Through the gate as an fyi line or a board line: the stall summaries to -main (tag `stall_summary`), the anchors notice of a completed
item, a script's fyi (the audit's run summary, the server's parked-wait and moved-step lines), a peer's fyi, a machine's check-in told to a front agent for an item that is waiting (on a wake, another item or an outside party:
`event_waits.machine_anchor_poll` sends it as a `progress` notice, one for each item) and a wake that only leaves a front agent's item in its place in the queue (`wakes._front_queue_row`, held kind `queue`). What asks stays a turn: the audit's findings on an item that waits on him (a decision, a step of his; one on an item that waits on nothing of his goes as an fyi), the page-agent and registry lines, a machine's check-in for an item that is its mover's to do now, a balance notice and the busy-stretch stall notice. So do a wake, a watcher's
"is yours now", the line of his board answer that hands an item over when it carries none of his words (a Done with no note; a line with his pick or his note keeps its kind), and the ladder's or the recovery's request to a -main agent, when an item in them waits on his decision or is his step (`carries_for_owner`); where nothing in them
is for him, their sender tells them as `progress` (`tell_own_move`): the notice rides the agent's next turn and starts none. A wake that hands an item to a front agent whose own named step is the item's first open step (or whose
name is on its ask) is a turn all the same: that step is the work (`tell_own_move(named=True)`, `own_step`).
They moved out of server.py as they were: the same texts, the same sessions told, the same order of events. A name that service/create.py, service/update.py, service/gates.py or server.py calls on this module has lost
its leading underscore (`_tell_woken` is `tell_woken`); the helpers beside it keep theirs.

The per-write state the telling keeps on a thread (`CLOSE_WAS`, the item as it stood before the close being saved; `FRONT_HINT`, the kind the sender gives the gate; `MENTIONED`, what the last close told;
`HO_STATE`, the hand-offs the write has just recorded) lives here, and a suite that sets one sets it on this module. What the gates read about a write (the `Marks` record: whose
call it is) lives in service/writes.py.

The telling calls what sits lower itself. It reaches through `Hooks` what sits in web/ (the session id, the page debt's marks, the renderer's word for an outcome, the time zone) and what imports the telling, which
it therefore cannot import (the hand-off record's own functions, the admission pick, the checks, the back agent). The hooks come through `Hooks`, which web/wiring.py fills once with `install` (web/server.py calls it at its import) (this module cannot import server.py: the surface sits above it);
a hook is looked up on its owner module (by web/wiring.py) when a notice is told, so a suite that replaces one there still reaches the telling. A suite that replaces a function of the telling patches it on this module.

Imports point down only: this module imports the domain, core and the write path (service/writes.py, service/store.py), never web/ or audit/."""
from __future__ import annotations

from dataclasses import dataclass
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
from typing import Any, Callable

from fastmcp.exceptions import ToolError

from stackshot import paths as _paths
from stackshot.anchors import anchors as _anc
from stackshot.core import agentbox as _ab, config as _cfg, interp as _interp, lanes as _lanes, members as _members, store as _store, xlock as _xlock
from stackshot.core.instance import NAME
from stackshot.core.store import _item_files
from stackshot.fleet import sessions_registry as _sr
from stackshot.fleet.sessions_registry import _session_label, _sessions_index
from stackshot.github import ghsync as _gh
from stackshot.model import member_gates as _mgates, model as _model, nextlines as _nl, steps as _steps
from stackshot.model.bullet_text import _clip_line
from stackshot.model.ids import _GID, notice_link
from stackshot.model.needs import _needs_kinds, _NEEDS_KINDS, _needs_list, _needs_of, _needs_sessions, _observers_of, _waits_decision
from stackshot.model.said import _owner_words
from stackshot.projects import keeper as _kp
from stackshot.router import router_live as _router_live, routing as _routing
from stackshot.service import owner_ok as _owner_ok
from stackshot.service import agents as _agents, item_read as _item_read, foryou as _fy, foryou_events as _fyev, front_turn as _front_turn, handoff_read as _hread, wake_route as _wake_route, writes as _writes
from stackshot.service.store import _load, _load_open, _path
from stackshot.waits import builderless as _bl, handoff as _ho, held as _held, quiet as _frontq
from stackshot.core import atomic as _atomic
from stackshot.core import proc as _proc
from stackshot.model.item import is_open, meta_of



_title = _anc.notice_title  # the one helper every notice line in this file names an item by (anchors.notice_title): group + bare title, never the raw tag


@dataclass(frozen=True)
class Hooks:
    """What the telling reaches in web/ (the session id, the page debt's marks, the outcome word, the time zone) and in the modules that import the telling (the hand-off's delivery, admission), in the names they
    have there without the leading underscore. web/wiring.py builds one and gives it to `install`. A hook that reads a value is a function with no argument."""
    admission_pick: Callable[..., Any]  # service/admission.py: pick_for (admission reads the telling, so the telling cannot import it)
    debt_mover: Callable[..., Any]  # server._debt_mover
    grace_min: Callable[..., Any]  # server._grace_min
    handoff_pushed: Callable[..., Any]  # service/handoff.py: handoff_pushed
    handoff_told_text: Callable[..., Any]  # service/handoff.py: handoff_told_text
    owed_mark: Callable[..., Any]  # server._owed_mark
    rmod_outcome_word: Callable[..., Any]  # server._rmod.outcome_word
    session_id: Callable[..., Any]  # server._session_id
    shown_needs: Callable[..., Any]  # server._shown_needs
    zone: Callable[[], Any]  # server.ZONE


_hooks_: Hooks | None = None


def install(hooks: Hooks) -> None:
    """Server.py gives the telling what it still reaches there (once, at its import)."""
    global _hooks_
    _hooks_ = hooks


def _hooks() -> Hooks:
    if _hooks_ is None:
        raise RuntimeError("the telling has no hooks installed (web/wiring.py installs them, called from web/server.py at its import)")
    return _hooks_


_FOR_OWNER = _members.for_mark()      # the first member's mark, kept for the suites and the advice texts that name no item; what an item's notice carries is `_mark_of(item)`


def _front_member_name(session: str) -> str:
    """The name of the member a front agent acts as (`[[members]] agents`); the first member's for any other session (the first member on a board of one)."""
    return (_members.agent_member(session) or _members.first()).name


def _mark_of(item: dict[str, Any]) -> str:
    """The mark a message to a front agent about `item` carries on its first line: `[for <member>]` for the item's member (the first member's on a board of one: "[for <owner>]" as it has always been)."""
    return _members.for_mark(_fyev.item_member(item))


def _unmark(text: str) -> str:
    """`text` without any member's mark (the mark is for the pane, not for the board)."""
    for p in _members.members():
        text = text.replace(_members.for_mark(p), " ")
    return text


ON_ITEM = "An answer or result asked for belongs on the item, not only in your own pane."


def on_item(line: str) -> str:
    """What follows the owner's words on a line that takes his comment or note to a session that acts on it: the full stop they lack, then ON_ITEM."""
    return ("" if line.rstrip().endswith((".", "!", "?", ")", "…")) else ".") + " " + ON_ITEM


ON_BRIEF = ("Write the answer or result he asks for in the Answer part of the item's brief (update brief=… with an Answer: line, which replaces the earlier one), "
            "not only in your own pane: the panel shows the brief, not the description.")


def on_brief(line: str) -> str:
    """What follows the owner's words on a line that takes the words he typed (a note, a comment, an answer with no button) to a session that acts on it: the full stop they lack, then ON_BRIEF."""
    return ("" if line.rstrip().endswith((".", "!", "?", ")", "…")) else ".") + " " + ON_BRIEF


# The same ruling on the item's notices: a front agent mover (the mover, or its `then`, or the project's -main agent, never the creator) hears the owner's own answer or comment and nothing else.
# not a move to needs=decision either, since the board's "Waiting on you" (now Need your call (agents)) view is where he reads it. The reply
# line a writer gets when its write would have told the mover.
_FRONT_QUIET = "\n(its {word} {owner} is a front agent: not told; the board shows it)"


def tell_comment(gid: str, item: dict[str, Any], text: str, who: str = "") -> list[str]:
    """the owner's comment on GitHub, one line to the item's mover (holder) and to every session named in its needs, each
    once. `who` is the member who commented (the first member when none). A front agent mover hears it marked for that member (`_members.for_mark`), since it is the member's own words (the mark is for the agent to read; delivery reads the tag, not the mark). The text is clipped
    to one line; the whole comment is on the item and its issue. Each line then says an answer or result belongs on the item (ON_ITEM). → the session ids told."""
    h = _hooks()
    meta = meta_of(item)
    owner, project = holder(item), str(meta.get("project") or "")
    said = _clip_line(text)
    by = _members.person_of(who) or _members.first()
    note = f"[stackshot] {by.name} commented on {_gh.shown(gid)} on GitHub: {said}{on_item(said)} → {notice_link(gid)}"
    told: list[str] = []
    oid = h.session_id(owner) if owner else ""
    if oid:
        tell_woken(gid, oid, f"{_members.for_mark(by)} {note}" if front_keeper(owner, project)[0] else note, tag="comment")
        told.append(oid)
    for s in _needs_sessions(meta):
        sid = h.session_id(s)
        if sid and sid not in told:
            tell_woken(gid, sid, note, tag="comment"); told.append(sid)
    if not told:
        print(f"comment: {gid} has nobody to tell", file=sys.stderr, flush=True)
    return told


def pilot_keeper(project: str) -> tuple[str, str]:
    """Who accounts for a board change on a pilot project: the agent that keeps the item's page when the item sits on a
    sub-page that marks its own keeper (the keeper is neither charged nor told for a page an agent keeps),
    else the mark that reaches a sub-page (anchors.sub_mark: a sub-page that is a project of its own keeps its own debts), else the project's keeper. → (session name, "agent" | "name"); ("", "") outside the pilot or with nobody named."""
    try:
        if not _anc.pilot_root(project):
            return "", ""
        e = _anc.registry().get(project) or {}
        if e.get("role") == "agent" and e.get("session"):
            return str(e["session"]), "agent"
        mark = _anc.sub_mark(project, _anc.registry())
        if mark:
            return mark, "name"
        lead = _kp.named_lead(project, _anc.registry())      # a sub-page of a retired project with no mark of its own: the background agent whose mandate names the page, before the project's front agent
        if lead:
            return lead, "agent"
        stew = _anc.notice_name(project)
        return (stew, "name") if stew else ("", "")
    except Exception:
        return "", ""


def pilot_charge(project: str, writer: str) -> tuple[str, str]:
    """The pilot (stackshot.toml [pilot]): a state-changing board write on a pilot project
    is the page keeper's to account for. → (the keeper's session id, its role) when `writer` is not the keeper, else ("", ""). A script's
    filing (create_item with `by`) charges the keeper this returns and nobody else: no one when it returns none, and no one when the keeper
    is the owner itself (the owner is never charged for what a script filed)."""
    h = _hooks()
    who, role = pilot_keeper(project)
    if who and front_keeper(who, project)[0] and not _router_live.holds(project, who):    # a front agent keeper (a sub-page's own mark) is passed by: the writer owes it, the keeper past the grace; the general -main agent a nameless page's notices are addressed to is the router's, not passed by
        who, role = _anc.notice_name(project), "name"
    sid = h.session_id(who) if who else ""
    return (sid, role) if sid and sid != h.session_id(writer) else ("", "")


# Vocabulary of this file (the router rules every project, and the role the project sessions once had is
# gone): the KEEPER of a project is the session its notices fall to (stand_in_keeper: its builder, else its -main agent; for a page with
# no agent of its own its hub's, else the scope's general -main agent), and a notice that would have gone to a session the project's mark does not name
# is held for the router (router_live.holds). Text a session or the owner reads says keeper, builder or router.
def stand_in_keeper(project: str, reg: dict[str, Any] | None = None) -> str:
    """The keeper of a project: its builder (router_live.builder: the one the roster stores), else its -main agent; for a page with no user-facing agent of its own, its hub's -main agent, else the general
    -main agent of its scope (router_live.stand_in, anchors.general_main). "" for a key that names no page."""
    return _router_live.stand_in(project, reg)


def page_keeper(project: str, reg: dict[str, Any] | None = None) -> str:
    """The keeper an item's project answers to. A project that marks its keeper: that agent. A project whose page or hub lists a user-facing agent: its stand-in (builder, else -main).
    A page with no agent of its own that carries a keeper on its row: that session, not the general -main agent,
    which is for the router's passes alone (the owner). "" when the project has
    none (its mover then hears what a keeper would). With `reg` None, "lists a user-facing agent" and the stand-in are asked of the roster first."""
    try:
        pages = _anc.registry() if reg is None else reg
        marked = _router_live.marked_in(project, pages)      # a project that marks its keeper answers that agent, builder or not (stand_in_keeper reads the same mark first)
        if marked:
            return marked
        if _anc.has_front(project, reg):
            return stand_in_keeper(project, reg)
        root = _anc.pilot_root(project)
        return _anc.keeper_session(root, pages) if root else ""
    except Exception:
        return ""


def project_keeper(project: str, owner: str = "", reg: dict[str, Any] | None = None) -> str:
    """Who hears an item's notices when its needs names no session and nothing else names one (the whole board): the keeper of its page (a
    sub-page's own mark, unless that is a front agent), else the keeper of its pilot root or of its hub, else the project's builder, else its
    -main agent, else, for a mover that is a front agent, that mover's keeper, else the mover itself (`owner` here is the item's mover, never its creator). → a session name or id, "" when none is named.
    `reg` None asks the roster for the builder and the -main agent first (page_keeper); a registry passed in is judged by its pages."""
    try:
        e = (_anc.registry() if reg is None else reg).get(str(project or "").strip().strip("/")) or {}
        if e.get("role") == "agent" and e.get("session") and not front_keeper(str(e["session"]), project)[0]:
            return str(e["session"])
    except Exception:
        reg = None
    return page_keeper(project, reg) or fallback_mover(project) or (front_keeper(owner, project)[1] if owner else "") or owner


FALLBACK_CACHE: dict[str, tuple[int, float, str]] = {}


CLOSE_WAS = threading.local()      # the item as it stood before the close being saved on this thread: a close drops mover and then, and the close is told to the mover


def fallback_mover(project: str) -> str:
    """the session that moves, and hears the notices of, an item nothing else names: the project's builder (the background agent whose mandate builds; for a page
    [handoff.builder_by_page] maps, the mapped builder when the project lists it: _builder_for), else its -main agent, never the item's creator. "" when the project names neither. Cached for a few seconds per project and registry version: the board derives every item's mover."""
    key = str(project or "").strip()
    if not key:
        return ""
    try:
        ver = os.stat(_anc.REGISTRY).st_mtime_ns
    except OSError:
        ver = 0
    now = time.monotonic()
    hit = FALLBACK_CACHE.get(key)
    if hit and hit[0] == ver and now - hit[1] < 20.0:
        return hit[2]
    who = _agents._builder_for(key) or _agents._main_agent(key)
    if not who:
        try:
            who = page_keeper(key)        # a page that lists no -main agent but names its keeper
        except Exception:  # noqa: BLE001
            who = ""
    FALLBACK_CACHE[key] = (ver, now, who)
    return who


def held_by(item: dict[str, Any], was: dict[str, Any] | None = None) -> tuple[str, str]:
    """the one session an item's notices go to, and the word for why → (session, "mover" | "then"): the item's mover; when its mover is the owner, its `then`; when it has neither,
    the project's builder, else its -main agent (which the model already names as the default mover). A closed item has no mover left (a close drops it), so `was`, the item as it stood
    before the close, is read instead. The creator (metadata.owner) is a fact of the History and holds no part here. ("", "mover") when no session can be named."""
    if was is None and not is_open(item):
        w0 = getattr(CLOSE_WAS, "item", None)
        if isinstance(w0, dict) and str(w0.get("id") or "") == str(item.get("id") or "x"):
            was = w0
    src = was if (was is not None and not is_open(item)) else item
    meta = meta_of(src)
    cands: list[tuple[str, str]] = []
    try:
        if is_open(src):
            mod = _item_read._model_of({**src, "gid": src.get("gid") or src.get("id") or ""})
            if mod.state == _model.ALIVE:
                cands = [(mod.mover, "mover"), (mod.then, "then")]
            elif mod.wait:      # a waiting item: the stored mover / `then` (it relays), else the model's default for who takes it after the wait.
                # The order is the one the writers that store a wait's picker (_decision_hand_over, release_after in service/wakes.py) use, so the reader finds the same session.
                cands = [(_model.stored_picker(meta), "mover"), (_model.norm_who(meta.get("mover")), "mover"), (_model.norm_who(meta.get("then")), "then"), (mod.wait.mover, "then")]
    except Exception:  # noqa: BLE001  — a notice's addressee is never worth failing a write over
        cands = []
    cands += [(_model.norm_who(meta.get("mover")), "mover"), (_model.norm_who(meta.get("then")), "then")]      # a stored mover or `then` still holds an item that waits on someone outside (it relays; it is told when the wait ends)
    for who, word in cands:
        if who and not _members.is_member(who):
            return who, word
    return fallback_mover(str(meta.get("project") or "")), "mover"


def holder(item: dict[str, Any], was: dict[str, Any] | None = None) -> str:
    """The session an item's notices go to (held_by): "" when none can be named."""
    return held_by(item, was)[0]


def quiet_line(item: dict[str, Any], owner: str = "") -> str:
    """The reply line that says a front agent holding the item (its mover, else its `then`) is not told: the board shows it. `owner` = the session when the caller has it."""
    who, word = held_by(item)
    return _FRONT_QUIET.format(word=word, owner=_session_label(owner or who))


_HELD_LINE = re.compile(r"\n\(its (?:mover|then) ")


def _then_who(item: dict[str, Any]) -> tuple[str, str]:
    """(who, word) for the session a notice names beside the item's owner: an alive item's `then` and the `then` beside the user as a waiting item's picker are worded "then"; an agent
    that picks a waiting item up when the wait ends is worded "mover" (it is the item's mover, not a `then`). ("", "") when the item names none or it is the owner."""
    try:
        mod = _item_read._model_of({**item, "gid": item.get("gid") or item.get("id") or ""})
        if mod.state == _model.ALIVE:
            who, word = mod.then, "then"
        elif mod.wait:
            who, word = (mod.then, "then") if _members.is_member(mod.wait.mover) else (mod.wait.mover, "mover")
        else:
            who, word = "", ""
    except Exception:  # noqa: BLE001
        who, word = _model.norm_who((meta_of(item)).get("then")), "then"
    return ("", "") if (not who or _members.is_member(who)) else (who, word)


def then_label(item: dict[str, Any]) -> str:
    """The session beside the owner a notice names (an alive item's `then`, a waiting item's picker) as a session label; "" when it has none or it is the owner."""
    who, _word = _then_who(item)
    return (_session_label(who) or who) if who else ""


def then_part(item: dict[str, Any], to: str = "") -> str:
    """", then <session>" (or ", mover <session>" for an agent that picks a waiting item up) for a notice that names who takes the item beside its owner; "" when it names none (the notice names no
    creator), or when it is `to`, the session the notice goes to (the notice already names its recipient)."""
    who, word = _then_who(item)
    if not who or (to and _hooks().session_id(who) == _hooks().session_id(to)):
        return ""
    return f", {word} {_session_label(who) or who}"


def keeper_words(project: str, keeper: str) -> str:
    """How a notice names the keeper's standing: "the keeper of projects/alpha" when it keeps the item's project, else
    "the keeper of its page (projects/alpha/sub)"."""
    try:
        nm = _anc.names()
        if _anc.canonical(keeper, nm) == _anc.canonical(page_keeper(project), nm):
            return f"the keeper of {project}"
        roles = _anc.session_roles()
        r = roles.get(keeper) or roles.get(_session_label(keeper)) or roles.get(_anc.canonical(keeper, nm)) or {}
    except Exception:
        r = {}
    if r.get("keeper"):                              # a marked agent keeps the project(s) that mark it, which may not be the project it has its best role on
        return f"the keeper of {' and '.join(_anc.keeper_pages(keeper) or [r.get('project') or project])}"
    return f"the keeper of its page ({project})"


def notice_to(meta: dict[str, Any]) -> list[tuple[str, str]]:
    """The sessions an item's notices go to → [(session id, why)]: the sessions named in its needs, else its mover or its `then` or, with neither, the project's builder, else its
    -main agent (holder: never the creator). `why` is the words for the notice: "as a session named in its needs" | "as its mover" | "as its then"."""
    h = _hooks()
    out: list[tuple[str, str]] = []
    for s in _needs_sessions(meta):
        sid = h.session_id(s)
        if sid and sid not in [x for x, _w in out]:
            out.append((sid, "as a session named in its needs"))
    if out:
        return out
    who, word = held_by({"status": "open", "metadata": meta})
    kid = h.session_id(who) if who else ""
    return [(kid, f"as its {word}")] if kid else []


def front_keeper(who: str, project: str = "", strict: bool = False, unread_front: bool = False) -> tuple[bool, str]:
    """is `who` (a name or a transcript id) a front agent, by anchors.session_roles() (which roles.json builds on)? → (True, the
    keeper of `project`, else of the project it is front in: notice_name or keeper, as _gate_front finds it; "" when none),
    or (False, "") for a back agent, a keeper or a session with no role, and for the keeper of `project` itself even when
    session_roles ranks it front for another page. `strict` (the queue rule's: model/queued.py) answers (True, "") for any session whose role is front, the keeper of `project` included, and when the roles cannot be read, where the default answers False.
    `unread_front` (the hourly audit's: audit/hourly.py) keeps the default's answers for a role map that was read, and answers (True, "") when it was not (an error, or no role at all: the registry reads {} when its file cannot be read), so an unreadable registry is no proof that the session is a builder."""
    h = _hooks()
    try:
        roles = _anc.session_roles()
        if unread_front and not roles:
            return True, ""
        name = _sr._role_name(roles, who)
        if not name or roles[name]["role"] != "front":
            return False, ""
        if strict:
            return True, ""        # the queue rule asks only whether the session is a front agent: the keeper of the project is one too
        root = _anc.pilot_root(project) if project else ""
        own = (_anc.keeper_session(root) if root else _anc.keeper_session(project)) if project else ""      # the page's own keeper row only (a sub-page's own mark is its keeper, never the project's): the fallback -main agent a nameless page's notices go to is no keeper, and it is front
        mk = _router_live.marked_in(project, _anc.registry()) if project else ""        # the agent the project marks: a front agent of its own map though the page's name line answers it (a mark takes the line's place), so it is front and tells nobody about its own
        if own and h.session_id(own) == h.session_id(who) and not (mk and h.session_id(mk) == h.session_id(who)):     # the keeper of this item's project is its keeper here, front elsewhere or not
            return False, ""
        for p in (project, roles[name]["project"]):
            stew = (page_keeper(p) or _anc.keeper_session(p)) if p else ""     # the page's keeper (page_keeper: the stand-in of a page that lists agents, a one-session page's own session), not the retired name-line session
            if stew and h.session_id(stew) == h.session_id(who):
                return True, ""        # the stand-in is this front agent itself: it tells nobody about its own
            if stew:
                return True, stew
        return True, ""
    except Exception:
        return (True, "") if (strict or unread_front) else (False, "")


def front_sender(who: str) -> bool:
    """Is `who` (a name or a transcript id) a front agent by anchors.session_roles(), the test the message tool's front gate uses (_gate_front)? A session
    no page lists, a background agent and the owner are not: the watch rule fails open (one stderr line when the check itself fails)."""
    who = str(who or "").strip()
    if not who or _members.is_member(who):
        return False
    try:
        roles = _anc.session_roles()
        name = _sr._role_name(roles, who)
        return bool(name) and roles[name]["role"] == "front"
    except Exception as e:  # noqa: BLE001  — the rule is an extra: a failure in it lets the write through
        print(f"watch rule: front test of {who} failed ({e.__class__.__name__}: {e}); the write passes", file=sys.stderr, flush=True)
        return False


def front_name(who: str, project: str = "") -> str:
    """The name the roles list `who` under when it is a front agent, as `front_sender` reads it but in any letter case too (`own_step` reads a step's name that way): `who` as a name in any case or as an id; "" for any
    other session, the owner and a failing read. `project`: only a live front agent of that project's page (waits.builderless.front_of: its page or one above it) counts, so a front agent of another project, or a retired one, is ""."""
    who = str(who or "").strip()
    if not who or _members.is_member(who):
        return ""
    try:
        roles = _anc.session_roles()
        name = _sr._role_name(roles, who) or next((k for k in roles if _anc.same_session(k, who)), "")
        if not name or roles[name]["role"] != "front":
            return ""
        return name if not project or _bl.front_of(roles[name], project) else ""
    except Exception as e:  # noqa: BLE001  — an extra: a failing read names no front agent
        print(f"front name: {who} not read ({e.__class__.__name__}: {e})", file=sys.stderr, flush=True)
        return ""


def front_role(who: str) -> bool | None:
    """`front_sender` for a caller that must not fail open: True for a front agent, False for any other session and for him, None when the roles could not be read (the caller then
    treats the session as a front agent, so a notice that must never start a turn does not start one on a failed read)."""
    who = str(who or "").strip()
    if not who or _members.is_member(who):
        return False
    try:
        roles = _anc.session_roles()
        name = _sr._role_name(roles, who)
        return bool(name) and roles[name]["role"] == "front"
    except Exception as e:  # noqa: BLE001
        print(f"front role: {who} not read ({e.__class__.__name__}: {e})", file=sys.stderr, flush=True)
        return None


# ---- a front agent is no channel to the owner for an item's moves
# Two rules. (1) A return or fallback that stackshot makes itself (the hand-off ladder's return to the sender, the cold call's pick, the fallback mover a stepped answer or an
# ended wait lands on) never goes to a front agent: the item goes to the project's builder; a project without one keeps the item with its current mover. What
# The owner or a session sets explicitly (a mover, a `then`) is left as written. (2) A notice about an item reaches a front agent only when the owner is there for that pane (he typed in
# it within [presence] minutes: a stamp file the prompt hook writes) AND the agent touched the item in its current conversation; a progress notice then rides his next turn (fyi),
# a close or a stuck item is told as a turn (a notice for the agent's own move carries no [for <owner>] mark, and the mark exempts nothing where one is carried), everything else is held and logged. Messages a session sends on
# purpose through the message tool are not touched, except an fyi to a front agent (front_fyi): it rides the agent's next turn and starts none.
PRESENCE_MINUTES = _cfg.PRESENCE_MINUTES.default


FRONT_TAG_KIND = {"answer": "exempt", "handoff": "exempt", "migration": "exempt", "recycle": "exempt", "needs": "exempt",
                   "wake": "exempt", "watch": "exempt", "idle": "exempt", "wait": "exempt", "comment": "exempt", "stall": "exempt", "hold_pr": "exempt", "release": "exempt", "ask": "exempt", "balance": "exempt",      # these ask the mover to act (its own timer fired, a wait ended, the owner commented): held, the item would sit unmoved. A sender of the own-move ones (wake, watch, the answer line that hands an item over with none of his words (a Done with no note), the stall request to a -main agent) tells a front agent the kind "progress" instead when no item in the notice holds something for the owner (tell_own_move); the tag stays, it names the sender. A wake or watch notice that hands an item to a front agent whose own named step is the item's first open step stays a turn: that step is the work (tell_own_move named=True)
                   "close": "close", "check": "close",      # a notice's tag names its kind unless the sender passes one
                   "owner": "progress", "observer": "progress",
                   "stall_summary": "progress",
                   "message": "message"}      # an fyi sent to a front agent (the message tool's, or the router passing one): it asks nothing, so it rides his next turn (front_fyi). The -main summary of idle or balanced items ("Nothing is asked of you") is news; the busy-stretch and quiet-mover notices keep "stall" (they ask for action). A new, unmapped tag is a decision the tag-coverage test catches


FRONT_HINT = threading.local()      # the kind the sender gives the gate for the one notice it is telling (see tell_kind)


def tell_kind(kind: str, *args: Any, **kw: Any) -> "threading.Thread | None":
    """tell_woken for a sender that knows what kind of notice it tells a front agent (progress | close | stuck | exempt); the hint lasts for this call only, so
    tell_woken keeps its signature (the tests replace it)."""
    old = getattr(FRONT_HINT, "kind", "")
    FRONT_HINT.kind = kind
    FRONT_HINT.result = ("", "")
    try:
        return tell_woken(*args, **kw)
    finally:
        FRONT_HINT.kind = old


def tell_news(news: "dict[str, str]", *args: Any, **kw: Any) -> "threading.Thread | None":
    """tell_woken for one notice about several items (gids comma-separated) whose text is a summary of all of them: `news` is {item id: that item's own line}. The gate writes each item's
    board line from its own entry, never the whole summary on every item (it would read as another item's news, clipped); an item with no entry gets the notice text. The hint lasts for
    this call only, as tell_kind's does."""
    old = getattr(FRONT_HINT, "news", None)
    FRONT_HINT.news = dict(news or {})
    try:
        return tell_woken(*args, **kw)
    finally:
        FRONT_HINT.news = old


def carries_for_owner(gid: str, item: "dict[str, Any] | None" = None) -> bool:
    """Does the item hold something for him: it waits on his decision (`needs.hold decision`, the test the owner mark and his queue use: model/needs.py `_waits_decision`), or the board reads the move as his (his step:
    service/foryou_events.py `_owner_moves`, the reading that sorts an item into Your move)? `item` is the caller's copy when it has one, else the store's. An item that is not open, or cannot be read, counts as holding
    something: the notice keeps its tag."""
    try:
        it = item if item is not None else _load(gid)
        if not is_open(it):
            return True
        return _waits_decision(meta_of(it)) or _fyev._owner_moves(gid, it, unread=True)
    except Exception:  # noqa: BLE001  — an unreadable item is not shown to be free of him
        return True


def own_step(meta: dict[str, Any], who: str, past_his: bool = False) -> bool:
    """Is the item's open step (the first one that names someone: a step with no `<name>:` opener is skipped) or its ask addressed to `who`, a session's name or id, in any letter case (anchors.same_session)?
    Then the step is only that session's to take. `past_his`: the owner's own open lines are not counted, so the first step is the first one a session holds (a Done still has his lines open while the item is handed on)."""
    named = [s["text"] for s in _steps.open_in_line_order(_steps.view(meta)) if _steps.opener(s["text"]) and not (past_his and _steps.is_his(s["text"], unnamed_is_his=False))]
    return any((nm := _steps.opener(t)) and _anc.same_session(nm, who) for t in named[:1] + [meta.get("ask")])


def step_holder_at(meta: dict[str, Any], past_his: bool = True) -> "tuple[str, int]":
    """(the name that opens the item's first open named step, that step's position on the checklist, 0-based as the step numbers of a write count it less one); ("", -1) when there is none. A step with no `<name>:` opener is
    skipped; `past_his`: the owner's own open lines are not counted, as in own_step. The ask is not read."""
    cl = _steps.view(meta)
    for i in _steps.open_order(cl):
        s = cl[i]
        if _steps.opener(s["text"]) and not (past_his and _steps.is_his(s["text"], unnamed_is_his=False)):
            return str(_steps.opener(s["text"])), i
    return "", -1


def step_holder(meta: dict[str, Any], past_his: bool = True) -> str:
    """The name that opens the item's first open named step (`step_holder_at`), "" when there is none."""
    return step_holder_at(meta, past_his)[0]


def _own_named(gid: str, item: "dict[str, Any] | None", who: str, past_his: bool = False) -> bool:
    """Is the item's first open named step, or its ask, `who`'s own (`own_step`; `past_his` as there)? An item that cannot be read is not shown to be."""
    try:
        it = item if item is not None else _load(gid)
        return is_open(it) and own_step(meta_of(it), who, past_his=past_his)
    except Exception:  # noqa: BLE001  — an unreadable item is not shown to be anyone's step
        return False


def own_move_kind(owner: str, gids: str, items: "dict[str, dict[str, Any]] | None" = None, named: bool = False, past_his: bool = False) -> str:
    """The kind a notice about `gids` (one id or several, comma-separated) is told to `owner` in when it asks the agent to act on its own move and nothing in it is for him: "progress" when `owner` is a front agent and
    no item named holds anything for him (`carries_for_owner`), so the notice rides the agent's next turn and starts none; "" otherwise (the tag's own kind stands: a background agent, a session whose role cannot be
    read, an item that waits on his decision or is his step, one that cannot be read, `[router] hold_notices = false`). `items`: the caller's copies by id, read from the store where it has none.
    `named`: the notice is a wake's (a wait that ended or came due), which hands the item over to be worked: when the first open named step of an item in it, or its ask, is `owner`'s own (`own_step`), that step is the
    agent's work and the notice is a turn, "" as for an item that holds something for him; a step of another session or one with no name leaves the notice progress. `past_his`: the owner's own open lines are not counted
    (a hand-back's: the front agent's step is the first one past his lines)."""
    ids = [g for g in re.split(r"[,\s]+", str(gids or "")) if _GID.match(g)]
    if not ids or not _held.enabled() or not front_sender(owner):      # [router] hold_notices = false: every notice is delivered as before
        return ""
    have = items or {}
    if named and any(_own_named(g, have.get(g), owner, past_his) for g in ids):
        return ""
    return "" if any(carries_for_owner(g, have.get(g)) for g in ids) else "progress"


def tell_own_move(gid: str, owner: str, note: str, tag: str = "wake", result: "dict[str, Any] | None" = None, items: "dict[str, dict[str, Any]] | None" = None, named: bool = False) -> "threading.Thread | None":
    """tell_woken for a notice that asks its agent to act on its own move (a wake or a wait that ended, his answer relayed, a stall request): told to a front agent as a progress notice (`own_move_kind`) when nothing in it
    is for him, so it rides the agent's next turn and starts none; the tag, which names the sender in the logs, is the caller's. For any other recipient, or an item that holds something for him, it is tell_woken as ever.
    `named`: see `own_move_kind`; a wake's senders pass it, so a front agent whose own named step is the item's work is given a turn."""
    return tell_kind(own_move_kind(owner, gid, items, named), gid, owner, note, tag=tag, **({} if result is None else {"result": result}))


def gate_result() -> tuple[str, str]:
    """what the gate did with the last notice tell_kind told on this thread: ("", "") sent as ever (or a recipient that is no front agent), ("fyi", "") filed to ride his next
    turn, ("held", why) nobody is told. A sender words its reply line from it, so a line never says "told" of a notice the gate held. (tell_woken returns None for a held notice, but a
    test's stand-in returns None too, so the verdict is read here.)"""
    return getattr(FRONT_HINT, "result", ("", ""))


def no_front(who: str, project: str, admit: bool = False, stamp: bool = False) -> str:
    """`who` unless it is a front agent, then the project's builder (service/handoff.py `handoff_builder`: a list of one, or none), "" when the project has none. With `admit` the builder is the one admission picks
    (service/admission.py: the least-loaded of the project, the lead one among equals) rather than the first, and a `who` that is only the derived default builder (the project's first, nobody's choice) gives way to it too;
    `stamp` records that the builder was handed the item (a caller that only asks whether a builder could take it leaves it off)."""
    h = _hooks()
    if not who:
        return who
    if not front_sender(who):
        if admit and who == _agents._builder_for(project):
            return h.admission_pick(project, write=stamp) or who
        return who
    if admit:
        return h.admission_pick(project, write=stamp)
    b = _hread.handoff_builder(project)
    return b[0] if b else ""


def auto_mover(who: str, project: str, admit: bool = False, stamp: bool = False) -> str:
    """a mover stackshot picks by itself (a fallback, never one a session or the owner wrote): `who`, moved to the project's builder when `who` is a front agent (with `admit`, to the builder admission picks:
    see no_front). A project with no builder keeps `who`: the item (his answer, an ended wait) has no other holder to stay with, and it is the item model's own default."""
    return no_front(who, project, admit, stamp) or who


def presence_minutes() -> float:
    return _cfg.PRESENCE_MINUTES.value()      # a value that is no number above 0 reads as 30; config.notes() says so (start, reload)


def presence_here(who: str, now: float | None = None, idx: dict[str, Any] | None = None) -> bool:
    """is the owner there for this pane: the stamp file <state>/prompts/<session id> (written by the prompt hook of the config repo; stackshot only reads it; with [agents_box] ssh set, a copy of the one on that box) holds epoch seconds
    within [presence] minutes. The pane's session id comes from the CLI registry (service/handoff.py `handoff_pane_row`: ~/.claude/sessions/<pid>.json). A pane this box does not run, a missing, empty or
    unreadable file, a stamp from the future or an old one: not there."""
    try:
        row = _hread.handoff_pane_row(who, idx)
        sid = str((row[1] if row else {}).get("sessionId") or "")
        if not sid or "/" in sid or sid.startswith("."):
            return False
        ts = float((_ab.prompts_dir() / sid).read_text(encoding="utf-8").strip().split()[0])
        now = time.time() if now is None else now
        return 0 <= now - ts <= presence_minutes() * 60.0
    except Exception:  # noqa: BLE001  — no stamp, no presence
        return False


def present_fronts(now: float | None = None, idx: dict[str, Any] | None = None) -> list[str]:
    """The front agents he is in conversation with now: a pane whose stamp file (the prompt hook's, read by `presence_here`, so the one window of [presence] minutes) is fresh and whose session is a front agent by
    anchors.session_roles(). The stamp files name a pane by its transcript id; the fleet's index gives its name. → the names, in the order of the stamp files; [] when the folder or the index cannot be read. Never raises."""
    out: list[str] = []
    try:
        idx = _sessions_index() if idx is None else idx
        names = sorted(f.name for f in _ab.prompts_dir().iterdir() if f.is_file())
    except Exception:  # noqa: BLE001  — no stamp folder, no conversation
        return out
    for sid in names:
        try:
            row = idx.get(sid)
            name = str(row.get("name") or "") if isinstance(row, dict) else ""
            if name and name not in out and front_sender(name) and presence_here(name, now, idx):
                out.append(name)
        except Exception:  # noqa: BLE001  — one unreadable row leaves that pane out
            continue
    return out


def _stamped_at(v: dict[str, Any]) -> float:
    """When a revision's writer stamp (`written_by`, `written_by_id`) was written: `written_at`, which only a write by a session or the owner sets (`writes.record_writer`); a revision from before
    that field has `updated`. A server save with no writer moves `updated` and leaves the stamp (and `written_at`) as the last real writer left them, so it is never a touch."""
    try:
        return float(v.get("written_at") or v.get("updated") or 0)
    except (TypeError, ValueError):
        return 0.0


def _writers_read(gid: str, since: float) -> tuple[list[tuple[str, str]], bool]:
    """The (name, id) every revision of the item whose writer stamp (`written_by`, `written_by_id`) was written at or after `since` (_stamped_at; a git revision committed after `since` that
    only carries an older stamp, a server save, does not count): the file on disk, then the store's git revisions (one `git log` and one `git cat-file --batch`, as render.item_versions
    reads them; a store outside git adds none). The second value says whether the history was read in full: False when the file or the store's history could not be read (a store outside git, a failed
    command), or when more than 60 revisions are newer than `since` (only the newest 60 are read). Writes inside one debounce window of the store's commits (web/publish.py) are one revision, so the
    stamp of a write that a later write overwrote before the commit is in no revision: that gap is not seen."""
    out: list[tuple[str, str]] = []
    full = True
    try:
        it = _load(gid)
        if _stamped_at(it) >= since:
            out.append((str(it.get("written_by") or ""), str(it.get("written_by_id") or "")))
    except Exception:  # noqa: BLE001
        full = False
    try:
        p = _path(gid)
        lg = _proc.git(_store.STORE, "log", f"--since={int(since)}", "--name-only", "--format=%x01%H", "--", str(p), timeout=10)
        if lg.returncode:
            return out, False
        want = []
        for chunk in lg.stdout.decode("utf-8", "replace").split("\x01")[1:]:
            head, _, rest = chunk.partition("\n")
            path = next((x.strip() for x in rest.splitlines() if x.strip()), "")
            if head.strip() and path:
                want.append(f"{head.strip()}:{path}\n")
        if not want:
            return out, full
        if len(want) > 60:
            full = False
        buf = _proc.git(_store.STORE, "cat-file", "--batch", input="".join(want[:60]).encode(), timeout=10).stdout
        i = 0
        read = 0
        while i < len(buf):
            nl = buf.find(b"\n", i)
            if nl < 0:
                break
            hdr = buf[i:nl].split()
            i = nl + 1
            if len(hdr) < 3 or hdr[1] != b"blob":
                continue
            n = int(hdr[2])
            try:
                v = json.loads(buf[i:i + n].decode("utf-8", "replace"))
                read += 1
                if _stamped_at(v) >= since:
                    out.append((str(v.get("written_by") or ""), str(v.get("written_by_id") or "")))
            except Exception:  # noqa: BLE001
                pass
            i += n + 1
        if read < min(len(want), 60):
            full = False
    except Exception:  # noqa: BLE001
        full = False
    return out, full


def writers_since(gid: str, since: float) -> list[tuple[str, str]]:
    """The (name, id) every revision of the item whose writer stamp was written at or after `since`: the file on disk, then the newest 60 of the store's git revisions (`_writers_read`)."""
    return _writers_read(gid, since)[0]


def touched(gid: str, who: str, since: float) -> bool:
    """did this session write the item in its current conversation: one of the item's revisions since the pane's process started (the CLI registry's startedAt, which a
    relaunch, a resume or a recycle moves) names it as the writer, as the item's History shows it. `gid` may name several items (a batched notice): any one counts. No start time
    (`since` of 0 or less) is never a touch: every write since the epoch would count, so it fails closed, as presence does."""
    if not since or since <= 0:
        return False
    for g in [x for x in re.split(r"[,\s]+", str(gid or "")) if _GID.match(x)]:
        for name, wid in writers_since(g, since):
            if (wid and _sr._same_sess(wid, who)) or (name and _sr._same_sess(name, who)):
                return True
    return False


def touched_or_unknown(gid: str, who: str, since: float) -> bool:
    """`touched` for a caller that must lean toward saying nothing: True also when the item's history could not be read in full (`_writers_read`), since a session's write may be in the part that was not read. No
    start time (`since` of 0 or less) is a touch here too: with nothing to compare the answer's time against, nothing is claimed."""
    if not since or since <= 0:
        return True
    for g in [x for x in re.split(r"[,\s]+", str(gid or "")) if _GID.match(x)]:
        names, full = _writers_read(g, since)
        if not full:
            return True
        for name, wid in names:
            if (wid and _sr._same_sess(wid, who)) or (name and _sr._same_sess(name, who)):
                return True
    return False


def front_verdict(gid: str, owner: str, kind: str) -> tuple[str, str]:
    """what a notice about an item does when it is for a front agent: ("send", "") as ever, ("fyi", "") rides its next turn, ("hold", why) nobody is told (logged).
    A `message` (a peer's fyi, sent on purpose to this agent) always rides its next turn: it needs no presence stamp and no touch of an item, since it starts no turn and was addressed to it."""
    if kind == "message":
        return "fyi", ""
    if _front_turn.asked(owner, gid, closed=True):
        return "send", ""      # he asked this agent to tell him about the item (it is in the item's tell_him): a turn, with or without him there; a close too, the item is already saved as completed
    idx = _sessions_index()
    row = _hread.handoff_pane_row(owner, idx)
    if not row:
        return "hold", "its pane is not on this box"
    if not presence_here(owner, idx=idx):
        return "hold", f"{_front_member_name(owner)} is not there for its pane ({presence_minutes():g} min)"
    try:
        since = float(row[1].get("startedAt") or 0) / 1000.0
    except (TypeError, ValueError):
        since = 0.0
    if since <= 0:
        return "hold", "its start time is not on record, so what it touched cannot be told"      # fails closed, like presence
    if not touched(gid, owner, since):
        return "hold", "it did not touch the item in this conversation"
    return ("send", "") if kind in ("close", "stuck") else ("fyi", "")


def _front_board_line(gid: str, owner: str, told: bool, why: str, note: str) -> list[str]:
    """The news of a progress notice for a front agent goes onto the
    item in the same pass, whether the notice is passed on or held: one History line (`metadata.front_quiet.log`, quiet.py), written by the server (no writer, no clock moves, nothing
    posted to the issue). A close and a stuck mark need none: the close is the item's own revision, and a stuck mark (metadata.wait_failed, a wait that can no longer end) is
    written before its notice is told. A closed item gets none (its close is the record). → the ids written. Never raises."""
    out: list[str] = []
    try:
        label = _session_label(owner) or str(owner)
        own = getattr(FRONT_HINT, "news", None) or {}      # tell_news: an item's own line, not the summary of them all
        for g in [x for x in re.split(r"[,\s]+", str(gid or "")) if _GID.match(x)][:5]:
            text = _frontq.line(label, told, why, _unmark(str(own.get(g) or note)))      # the member's mark is for the pane, not for the board
            with _writes.ITEM_LOCK:
                it = _load(g)
                if not is_open(it):
                    continue
                meta = dict(meta_of(it))
                if _frontq.note(meta, time.time(), text):
                    it["metadata"] = meta
                    _writes.save(g, it, note="a front agent's notice: " + ("told on his next turn" if told else "not told"))
                    out.append(g)
    except Exception as e:  # noqa: BLE001  — the line is a record; the gate's verdict stands without it
        print(f"front gate: {gid} board line not written: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return out


def front_trace(front: str, back: str, note: str, gid: str, retired: bool = False) -> None:
    """A message rerouted from the front agent `front` to the background agent `back` (`[front] to_background_senders`) leaves on each open item it names (`gid`, comma-separated) the History
    line that holding it for `front` leaves (`_front_board_line`). Nothing is sent or filed for `front`, and no need or mover changes. `retired`: `back` turned out retired. Never raises."""
    _front_board_line(gid, front, False, f"{back} turned out retired" if retired else f"it went to {back}, the project's background agent", note)


def _front_held_log(gid: str, owner: str, kind: str, reason: str, note: str, filed: bool = False) -> None:
    """the routing-log line (by stackshot (auto)) for a notice a front agent was not told: ruled `held` when it was filed for the agent's next turn (`filed`), `archived` when nothing
    was filed and it only stands in the log and on the item's History. Never raises."""
    try:
        proj = _hold_project(owner, gid)
        if proj:
            _routing.record_auto(proj, "held" if filed else "archived", reason, next_turn=(kind or "fyi") if filed else "", kind="board", label=f"{kind} {gid}".strip(), who=NAME, text=note,
                                 target="for " + (_session_label(owner) or str(owner)), pilot=bool(_anc.pilot_root(proj)))
    except Exception as e:  # noqa: BLE001  — the log line is a record
        print(f"front gate: {gid} not logged: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)


def front_gate(gid: str, owner: str, note: str, tag: str, kind: str, nid: str = "", log: bool = True, held_kind: str = "fyi", board: bool = True, whole: bool = False) -> bool:
    """the one gate every item notice passes in tell_woken. → True when the notice was handled here (held, or filed as an fyi line) and must not be pushed. False: send it as ever.
    Not gated: a recipient that is no front agent, a kind of "exempt" (his board answer relayed, a hand-off, a migration, a recycle, a notice that asks the mover to act and holds something for him: a notice that asks the agent to act on
    its own move and holds nothing for him is told by its sender as "progress", `tell_own_move`, and is gated like any progress notice). The [for <owner>]
    mark does not exempt a notice: a close or a stuck notice stackshot itself sends carries it, and takes a turn of its own only under presence plus touched. A message a session sends
    on purpose goes through the message tool, which passes here only when it is an fyi to a front agent (kind `message`, front_fyi); one that asks something does not.
    A tag the map does not know is a progress notice (held when he is away); tests/front_quiet_scenario.py fails on a tag passed to the gate that the map lacks.
    `nid`: the router notice this is the pass of, so a pass retried after its ruling failed to write holds the line once (held.add is idempotent on it).
    `log`: False when the caller writes the routing-log line itself (the router's own ruling), so one notice leaves one line there.
    `held_kind`: the kind the held line is filed under (held.KINDS): an fyi, or a page-owed notice the router passes.
    `board`: False leaves the item's History line out (only the routing-log line is written), for a notice to a front agent the item is not about.
    `whole`: the note is a session's message, held with all its words and line breaks (held.add whole=True); False is a status notice, one line cut at held.LINE_MAX."""
    kind = kind or FRONT_TAG_KIND.get(tag, "progress")
    FRONT_HINT.result = ("", "")
    if kind == "exempt" or not front_sender(owner):
        return False
    try:
        verdict, why = front_verdict(gid, owner, kind)
        if verdict == "send":
            return False
        fyi_ok = verdict == "fyi" and _held.enabled() and _held.can_fetch(owner)
        if fyi_ok:
            fyi_ok = _held.add(_held.key_of(owner), held_kind, note, sender=NAME, gid=gid, nid=nid, whole=whole)
        if verdict == "fyi" and not fyi_ok:
            why = "its hook cannot fetch held lines, and a new turn is not worth it"
        reason = f"held: front agent, rides {_front_member_name(owner)}'s next turn (fyi, {kind})" if fyi_ok else f"archived: front agent, {why} ({kind})"
        FRONT_HINT.result = ("fyi", "") if fyi_ok else ("held", why)
        if board and kind in ("progress", "message"):
            _front_board_line(gid, owner, fyi_ok, why, note)      # the board keeps the news whether or not the pane hears it
        if log:
            _front_held_log(gid, owner, kind, reason, note, filed=fyi_ok)
        return True
    except Exception as e:  # noqa: BLE001  — the gate is an extra: a failure in it sends the notice as before
        print(f"front gate: {gid} notice to {owner} sent as before: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return False


def front_fyi(agent: str, note: str, gid: str = "", nid: str = "", log: bool = True, held_kind: str = "fyi", board: bool = True, whole: bool = False) -> tuple[str, str]:
    """An fyi for a front agent (a message its sender marked as asking nothing, sent through the message tool or passed by the router) through the front gate, the one path a notice
    for a front agent takes: it rides the agent's next turn and starts none, or is held when its hook cannot fetch held lines. `gid`: the items the message names (comma-separated), each
    of which gets its board line. → ("fyi", "") filed for its next turn, ("held", why) nobody is told (logged `archived`), ("", "") the gate did not handle it (a recipient that is no front agent, or the
    gate failed): the caller does what it did before. `held_kind`: "page-owed" for a page-owed notice the router passes (same gate, same path; the line is filed under that kind). `board`, `whole`: see `front_gate` (`whole` is True for a session's message, False for a status line the server wrote)."""
    if not front_gate(gid, agent, note, "message", "message", nid, log, held_kind, board, whole):
        return "", ""
    return gate_result()


def tell_close_owner(gid: str, item: dict[str, Any], owner: str, project: str, writer: str, by: str = "") -> str:
    """A close with his own words on the item (_owner_words) was the one close a front agent mover was told,
    in one line. It is a row on his For you list now, instead of a message to a front
    agent, which cost that agent a turn and him a place in a chat. The row is made when the close is saved (_foryou_on_save, which
    also holds the unwatched rule), so nothing is delivered here; this only says whether the row exists, for the writer's
    reply line. The front agent mover is told of any close by another session all the same, in its own
    message (tell_owner_close), so it need not set a far wake and wait; the row for his words is unchanged. The router's `close-words` rule stays for a notice recorded before this change (it rules it merged). → what shows his
    words ("" = no row: no words on the item)."""
    signal = _owner_words(item)
    if not signal:
        return ""
    key = _fyev._foryou_key(gid, "closed", item)
    if _fy.has_key(key):
        return signal
    if key in _fyev._FORYOU_FAILED:           # the row could not be written (the list's file, the disk): the close must still reach someone
        _fyev._FORYOU_FAILED.discard(key)
        if close_owner_notice(gid, item, owner, project, writer, by, signal):
            _FORYOU_FELL.add(key)
            if len(_FORYOU_FELL) > 500:
                _FORYOU_FELL.clear()
            return signal
    return ""


_FORYOU_FELL: set[str] = set()          # keys of closes told to the mover the old way because their row could not be written


def close_owner_notice(gid: str, item: dict[str, Any], owner: str, project: str, writer: str, by: str, signal: str) -> bool:
    """The way a close with his words was told to a front agent mover before the For you list, kept as the fallback for a row that could
    not be written. It is delivered at once with the mark (the member's mark), router live or not: the router's close-words rule now rules a
    recorded close merged, so a notice left to the router would reach nobody. → True when it was sent."""
    h = _hooks()
    meta = meta_of(item)
    who, olabel, subject = by or _session_label(writer) or "a session", _session_label(owner), _title(item)
    outcome, sup, reason = str(meta.get("outcome") or "done"), str(meta.get("superseded_by") or ""), _clip_line(meta.get("reason"), 240)
    line = (f"[stackshot] {_gh.shown(gid)} closed by {who} ({outcome}{' by ' + _gh.shown(sup) if sup else ''}): {subject}"
            + (f" — {reason}" if reason else "") + f" → {notice_link(gid)}")
    try:
        tell_kind("close", gid, h.session_id(owner), f"{_mark_of(item)} {line}", tag="owner")      # a close takes a turn only under presence plus touched; held, its news is the close revision
        return True
    except Exception as e:  # noqa: BLE001
        print(f"for-you: {gid} fallback notice to {olabel} failed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return False


def tell_owner(gid: str, item: dict[str, Any], what: str, writer: str, decision: bool = False, heard: list[str] | None = None, close: bool = False, to: str = "") -> str:
    """on a pilot project, the item's mover (its mover, else its `then`, else the project's builder, else its -main agent; never the creator; `to` names it when the caller knows who it was before the write) hears what another session did to its item that it must know: a move to
    needs=decision (with the ask and its options), a completion, a reopen. a mover that is a front agent hears none of
    these itself; a completion or a reopen goes unmarked to the project's keeper instead, which passes it on only if it needs
    the owner. One the keeper made itself is told to nobody (an earlier rule used to tell
    the mover plainly, which woke its pane for nothing he had to do); the board shows it. A move to
    decision (`decision`) is told to nobody either, neither the front agent mover (it used to hear it marked with the member's mark)
    nor its keeper: the board's "Waiting on you" (now Need your call (agents)) view is where he reads it. `heard`, when given, gets the mover's id appended
    when the mover itself was told (not its keeper instead), and when a front agent mover is passed by on a move to decision,
    so a "now needs you" or quiet line in the same write does not double it. → the writer's reply line, or "" (no mover, or the
    mover wrote it). A close (`close`) with his own words on the item (_owner_words) was the one thing
    a front agent mover was told; it is a row on his For you list instead (tell_close_owner says so in the
    reply line); its keeper is told as before. This function still tells a front agent mover nothing itself;
    the mover's own line for a close by another session (with his words or not) is tell_owner_close's."""
    h = _hooks()
    if _writes.terminal_row():      # a terminal-prompt row (a script's notification of its own) tells no session
        return ""
    meta = meta_of(item)
    owner, project = to or holder(item), str(meta.get("project") or "")
    word = held_by(item)[1]
    if not owner or not _anc.pilot_root(project) or h.session_id(owner) == h.session_id(writer):
        return ""
    who = _session_label(writer) or "a session"
    note = f"[stackshot] {_gh.shown(gid)} {what} by {who}: {_title(item)} → {notice_link(gid)}"
    front, stew = front_keeper(owner, project)
    if front and decision:                 # the board shows it; nobody is told
        if heard is not None:
            heard.append(h.session_id(owner))   # its quiet line is this one: tell_needed leaves the mover out of the same write
        return quiet_line(item, owner)
    if front:
        words = tell_close_owner(gid, item, owner, project, writer) if close else ""       # a close with his words on it is the one thing a front agent mover hears
        row_note = f"{_fyev.item_member(item).name}'s words are on it ({words}), so it is a row on his For you list"     # no "not told;" in it: the mover's part is settled (owner_reached); the mover itself is told by tell_owner_close
        if words and _fyev._foryou_key(gid, "closed", item) in _FORYOU_FELL:
            row_note = f"{_fyev.item_member(item).name}'s words are on it ({words}), but the For you list could not be written, so the old notice marked {_mark_of(item)} was sent to {_session_label(owner)} instead"
        if not stew or h.session_id(stew) == h.session_id(writer):
            return f"\n(its {word} {_session_label(owner)} is a front agent: {row_note})" if words else quiet_line(item, owner)
        tell_kind("close" if close else "progress", gid, h.session_id(stew), f"[stackshot] {_gh.shown(gid)} ({word} {_session_label(owner)}, a front agent) {what} by {who}: {_title(item)} → {notice_link(gid)}", tag="owner")
        res, why = gate_result()      # the gate may have held it, or filed it for his next turn there: the reply says what became of it
        klabel = _session_label(stew)
        tail = (f"its keeper {klabel} was not told ({why}); the board carries it" if res == "held" else f"its keeper {klabel} hears of it on his next turn" if res == "fyi"
                else f"its keeper {klabel} has been told {'too' if words else 'instead'}")
        return f"\n(its {word} {_session_label(owner)} is a front agent: " + (f"{row_note}; " if words else "") + tail + ")"
    else:
        tell_or_hold(gid, h.session_id(owner), note, "closed" if _done_close(what) and not _owner_words(item) else "", tag="owner")      # a plain completion asks a background mover nothing; a dropped or superseded one tells it to stop
    if heard is not None:
        heard.append(h.session_id(owner))
    return f"\n(its {word} {_session_label(owner)} has been told)"


def tell_observers(gid: str, item: dict[str, Any], what: str, writer: str) -> str:
    """an item's observers hear a close or a reopen, one line each, unmarked; a front agent observer hears it through its
    project's keeper. Neither the writer nor the item's mover (told by tell_owner) is told here. → the writer's reply line, or ""."""
    h = _hooks()
    if _writes.terminal_row():      # a terminal-prompt row (a script's notification of its own) tells no session
        return ""
    meta = meta_of(item)
    owner, project = holder(item), str(meta.get("project") or "")
    wid, oid = h.session_id(writer), h.session_id(owner) if owner else ""
    who = _session_label(writer) or "a session"
    told, sent = [], set()
    try:
        roles = _anc.session_roles()
    except Exception:
        roles = {}
    for ob in _observers_of(meta):
        sid = h.session_id(ob)
        if not sid or sid in (wid, oid) or sid in sent:
            continue
        r = roles.get(_sr._role_name(roles, ob)) or {}
        front = r.get("role") == "front"
        stew = page_keeper(str(r.get("project") or project)) if front else ""   # its own project's keeper (the spec's words), not the item's
        if front:
            if not stew or h.session_id(stew) in (wid, sent):
                continue
            sent.add(h.session_id(stew))
            tell_kind("close" if str(what).startswith("was completed") else "progress", gid, h.session_id(stew), f"[stackshot] {_gh.shown(gid)} (observer {_session_label(ob)}, a front agent) {what} by {who}: {_title(item)} "
                                                f"→ {notice_link(gid)} — pass it on only if it needs {_session_label(ob)}", tag="observer")
            if gate_result()[0] != "held":      # held by the gate: not told
                told.append(f"{_session_label(stew)} for {_session_label(ob)}")
        else:
            sent.add(sid)
            tell_or_hold(gid, sid, f"[stackshot] {_gh.shown(gid)} {what} by {who}: {_title(item)} → {notice_link(gid)} (you observe it)",
                          "closed" if _done_close(what) and not _owner_words(item) else "", tag="observer")
            told.append(_session_label(ob))
    return f"\n(observers told: {', '.join(told)})" if told else ""


# The mover hears what another session changed (a defect fix: a builder set `next` on an item another session moved,
# and a session other than its mover closed one, and the mover learned of it only at the audit). One short notice per item per mover per window; the
# window is kept in memory (a restart forgets it, at worst one extra notice), and a close is never held back by it.
OWNER_HEARD: dict[tuple[str, str], float] = {}


_OWNER_HEARD_WINDOW = 600.0


def tell_owner_on() -> bool:
    """[board] tell_owner: whether the mover is told of another session's change (true when unset). Read where used (live)."""
    v = _cfg.get("board", "tell_owner")
    return v if isinstance(v, bool) else True


def _owner_is_session(owner: str) -> bool:
    """Is the item's mover a session that can be told: an id (cse_… or a transcript uuid), or a name the fleet or a page's roles know.
    the owner (the instance owner, as _sender_not_owner reads the name), an outside party's name and an empty mover are not."""
    o = str(owner or "").strip()
    if not o:
        return False
    norm = lambda x: re.sub(r"[^0-9a-z]+", " ", str(x or "").lower()).strip()
    if any(norm(o) in {norm(w), norm(w) + " board"} for p in _members.members() for w in (p.name, *p.aliases)):
        return False
    if _anc.is_id(o):
        return True
    try:
        return o in set(_anc.names().values()) or o in _anc.session_roles()
    except Exception:
        return False


def owner_reached(text: str, relayed: bool) -> bool:
    """Did a reply line of tell_owner (or of _auto_name, which carries it) say the mover was reached this write? Its "not told; the board
    shows it" line for a front agent mover counts only when the write also went to the project's keeper or router (`relayed`: pilot_relay),
    where the mover's part is ruled; otherwise nobody got it and tell_owner_change hands it to the page key."""
    return bool(_HELD_LINE.search(text)) and ("not told;" not in text or relayed)


def tell_owner_change(gid: str, item: dict[str, Any], before: dict[str, Any], writer: str, closing: bool, handled: bool, relayed: bool = False, reopening: bool = False) -> str:
    """The mover hears one short line when another session closes its item or changes its next, needs, check or after (a filing edit
    sends nothing). A session mover is pushed to through tell_woken like the other board notices. A front agent mover
    is not messaged itself (the mark is for what the owner has to do) and the router rules a project's notices, so the line goes to the item's project
    page key as a message, where the router rules it like any inbound (the stand-in), saying the mover may need to act. One event makes one inbound there: nothing goes to the page key when the
    write already reached the project's keeper or router (`relayed`, pilot_relay), when the writer is itself the project's keeper,
    keeper or stand-in, when the project has none of them (quietly), or when the routing record cannot be written (logged); the page
    key's delivery is built here, not through _message, which would name the stand-in builder in the item's needs. Not when the mover
    is the owner or not a session, when the writer is the mover, or when `handled` (tell_owner, the server's naming of the writer, or a
    needs notice already told it this write, or tell_owner_close, which tells a front agent mover of a close by another session, the owner).
    Otherwise a front agent is never pushed to by this notice: when the page key's target is a front agent (the
    stand-in of a project is its -main agent) or the mover itself, and when the write moves a front agent
    mover's item to needs=decision (the board shows it), nothing is pushed and the reply says so. At most one
    per item per mover per _OWNER_HEARD_WINDOW: a later change inside it is dropped (the item holds the newest state); a close and a
    reopen are always sent. → the writer's reply line, or "" (nobody told)."""
    h = _hooks()
    if _writes.terminal_row():      # a terminal-prompt row (a script's notification of its own) tells no session
        return ""
    if handled or not tell_owner_on():
        return ""
    meta = meta_of(item)
    owner, word = held_by(item)
    if not _owner_is_session(owner):
        return ""
    oid, wid = h.session_id(owner), h.session_id(writer)
    if not wid or wid == oid:
        return ""
    parts: list[str] = []
    if reopening:
        parts.append("reopened it")
    if closing:
        reason = _clip_line(meta.get("reason"), 120)
        parts.append(f"closed it: {meta.get('outcome') or 'done'}" + (f" ({reason})" if reason else ""))
    else:
        if (meta.get("next") or "") != (before.get("next") or ""):
            was_ln = [ln.strip() for ln in str(before.get("next") or "").splitlines() if ln.strip()]      # the line this write set, never the head of lines other sessions wrote
            now_ln = [ln.strip() for ln in str(meta.get("next") or "").splitlines() if ln.strip()]
            added = [ln for ln in now_ln if ln not in set(was_ln)]      # a line identical to one already there (another session's) is not a line this write set
            gone = [ln for ln in was_ln if ln not in set(now_ln)]
            if added:
                parts.append("set next: " + _clip_line(added[0], 120))
            elif gone:
                parts.append("removed their next lines")
        if set(_needs_of(meta)) != set(_needs_list(before.get("needs"))):
            parts.append("changed needs: " + (", ".join(h.shown_needs(_needs_of(meta))) or "cleared"))
        if _lanes.check_changed(meta.get("check"), before.get("check")):
            parts.append("changed check: " + (_clip_line(_lanes.check_lane_shown(meta.get("check") or ""), 120) or "cleared"))
        if meta.get("after") != before.get("after"):
            parts.append("changed after: " + (", ".join(_gh.shown(x) for x in meta["after"]) if isinstance(meta.get("after"), list) and meta["after"] else "cleared"))
    if not parts:
        return ""
    now = time.time()
    for k in [k for k, t in OWNER_HEARD.items() if now - t >= _OWNER_HEARD_WINDOW]:
        OWNER_HEARD.pop(k, None)
    if not (closing or reopening) and (gid, oid) in OWNER_HEARD:
        return ""
    project, who, olabel = str(meta.get("project") or ""), _session_label(writer) or "a session", _session_label(owner)
    front = front_keeper(owner, project)[0]
    subject = _title(item)
    line = f"[board] {_gh.shown(gid)} {subject}: {who} {'; '.join(parts)}" + (f" ({word} {olabel} may need to act)" if front else "") + f" → {notice_link(gid)}"
    if not front:
        OWNER_HEARD[(gid, oid)] = now
        hk = "" if reopening else (("" if _owner_words(item) or (meta.get("outcome") or "done") != "done" else "closed") if closing else ("" if _asks_of(gid, item, oid) else "changed"))     # a close, or a change to an item it neither moves nor is asked on, asks a background mover nothing
        tell_or_hold(gid, oid, line, hk, tag="owner")
        return f"\n(its {word} {olabel} has been told)"
    quiet = quiet_line(item, owner)
    if "decision" in _needs_kinds(meta) and "decision" not in [str(x).lower() for x in _needs_list(before.get("needs"))]:
        return quiet                   # a move to decision is told to nobody, a front agent mover's item in or out of the pilot: the board shows it
    if relayed:
        return ""                      # the keeper or the router already has this write (pilot_relay) and rules it: one event, one inbound
    key = project.strip().rstrip("/")
    try:
        reg = _anc.registry()
        stew = (_anc.notice_name(key) or _anc.keeper_session(key, reg)) if key in reg else ""      # the names the router will hold the notice by (router_live.holds), so asked as it asks them
        kept = stand_in_keeper(key) if key in reg else ""
        keepers = {h.session_id(x) for x in (stew, kept, page_keeper(key), front_keeper(owner, key)[1], project_keeper(key)) if x}      # the router asks the roster too, so these are the agents it would pass the notice to
    except Exception:  # noqa: BLE001
        return ""
    if not (stew or kept) or wid in keepers:
        return ""                      # no page key with someone behind it, or the writer is that someone: the board shows it
    pilot = bool(_anc.pilot_root(key))
    live = pilot                       # the router rules it (a page of the registry always has a pilot root)
    to = h.session_id(kept or stew)
    if not live and (to == oid or front_keeper(kept or stew, key)[0]):
        return quiet                   # a front agent is never pushed to unmarked: the board shows it
    try:
        nid = _routing.record(key, kind="message", to="" if live else to, label=f"message to {key}", who=NAME, text=line, target="project-wide", pilot=pilot, live=live)
    except Exception as e:  # noqa: BLE001
        print(f"owner: {gid} notice to {key} not recorded, so not sent: {e}", file=sys.stderr, flush=True)
        return ""
    OWNER_HEARD[(gid, oid)] = now
    stamp = dt.datetime.now(h.zone()).strftime("%Y-%m-%d %H:%M %Z")
    if live and nid:
        _router_live.stash(nid, f"[stackshot message] from {NAME} · {stamp} · to {key}\n{line}")
    else:
        tell_kind("progress", gid, kept or stew, f"[stackshot message] from {NAME} · {stamp} · to {key}\n{line}", tag="owner")      # the notice could not be recorded for the router: told at once, never lost
    return f"\n(its {word} {olabel} is a front agent: the notice went to {key}, where the router rules it)"


def next_head(meta: dict[str, Any], writer: str = "") -> str:
    """The line of next a notice quotes: the first line the writer wrote when it wrote one (next is kept by writer, so the head of the list may be another session's line), else the head."""
    h = _hooks()
    own = _nl.text_of(meta, h.session_id(writer), str(meta.get("owner") or ""), _hread.ho_same) if str(writer or "").strip() else ""      # a line stored with no writer belongs to the creator: a fact of the History
    return ((own or str(meta.get("next") or "")).strip().splitlines() or [""])[0]


def tell_needed(gid: str, item: dict[str, Any], added: list[str], writer: str, heard: list[str] | None = None) -> str:
    """a session newly named in an item's needs gets one notice, never the writer. The item's mover (holder) named by another session is told
    like any other, unless `heard` shows this same write already told it as mover (a move to decision, a reopen) or passed a front agent mover by on a move
    to decision, so it hears the write once and the reply says so once. → the reply line, or ""."""
    hk = _hooks()
    meta = meta_of(item)
    owner, project = holder(item), str(meta.get("project") or "")
    wid = hk.session_id(writer)
    skip = {wid, *(hk.session_id(h) for h in (heard or []))}
    who = _session_label(writer) or "a session"
    told, quiet = [], ""
    for s in added:
        sid = hk.session_id(s)
        if not sid or sid in skip:
            continue
        skip.add(sid)
        if owner and sid == hk.session_id(owner) and front_keeper(owner, project)[0]:   # no item notice wakes a front agent mover
            quiet = quiet_line(item, owner); continue
        nxt = next_head(meta, writer)[:160]
        thn = then_part(item, to=sid)
        tell_woken(gid, sid, f"[stackshot] {_gh.shown(gid)} now needs you (named in its needs by {who}): {_title(item)} ({project}){thn}"
                              + (f"; next: {nxt}" if nxt else "") + f". Do your part and close it or hand it back (sender={_session_label(s)!r}); "
                              f"Your turn-end board check asks about it until then. → {notice_link(gid)}", tag="needs")
        told.append(_session_label(s))
        if heard is not None and owner and sid == hk.session_id(owner):
            heard.append(sid)     # the mover has heard this write: a later notice in it (tell_decided) leaves it out
    return (f"\n({', '.join(told)} {'has' if len(told) == 1 else 'have'} been told the item needs {'it' if len(told) == 1 else 'them'})" if told else "") + quiet


def tell_decided(gid: str, item: dict[str, Any], sessions: list[str], writer: str, heard: list[str] | None = None) -> str:
    """(if something can be done without the owner, he is pinged after it is done, and the other
    way round): when `decision` leaves an item's needs, the sessions still named in it are told at once that the move is theirs,
    never the writer. The item's mover named by another session is told like any other (a mover that wrote it is the writer), unless
    `heard` shows this same write already reached it as mover, so it hears the write once. → the reply line, or ""."""
    hk = _hooks()
    meta = meta_of(item)
    owner, project = holder(item), str(meta.get("project") or "")
    skip = {hk.session_id(writer), *(hk.session_id(h) for h in (heard or []))}
    thn = then_part(item)
    nxt = next_head(meta, writer)[:160]
    told, quiet = [], ""
    for s in sessions:
        sid = hk.session_id(s)
        if not sid or sid in skip or sid in [hk.session_id(x) for x in told]:
            continue
        if owner and sid == hk.session_id(owner) and front_keeper(owner, project)[0]:   # no item notice wakes a front agent mover
            quiet = quiet_line(item, owner); continue
        tell_woken(gid, sid, f"[stackshot] {_gh.shown(gid)}: {_mgates.asked_member(meta)} has decided (decision left its needs, by {_session_label(writer) or 'a session'}), so the move is yours "
                              f"as named in its needs: {_title(item)} ({project}){thn}" + (f"; next: {nxt}" if nxt else "")
                              + f". Read its next for his call, do your part and close it or hand it back (sender={_session_label(s)!r}). → {notice_link(gid)}", tag="needs")
        told.append(s)
        if heard is not None and owner and sid == hk.session_id(owner):
            heard.append(sid)     # the mover has heard this write, as tell_needed records it: tell_owner_change leaves it out
    return (f"\n({', '.join(_session_label(s) for s in told)} {'has' if len(told) == 1 else 'have'} been told the move is {'its' if len(told) == 1 else 'theirs'} now that the decision is in)" if told else "") + quiet


def tell_handback(gid: str, item: dict[str, Any], was_needs: list[str], writer: str, heard: list[str] | None = None) -> str:
    """A front agent mover is not woken by most item notices, so an item a builder hands back
    sat with it until its next turn. This is the first exception (a close by another session, tell_owner_close,
    skips a mover this function told; this is the one line a front agent
    mover hears of an open item's needs, only when back with it): a write by a session other than the mover that leaves the
    item's needs naming the mover alone (the sessions in it; `decision` still in it is his, not a hand-back, and `external` is ignored),
    when before the write they named someone else or others beside it (`was_needs`: nothing named before is no hand-back, the older
    silence), tells that front agent mover one short line, with the first line of `next`. Not on a close or a reopen, not when the mover
    wrote it, not when [board] tell_owner is off. A project the router is live for records it for the router, whose hand-back rule
    passes it straight to the mover (router.py), marked as every delivery to a front agent is; any other project delivers it at once with
    the mark (the member's mark), as tell_close_owner does. The mover is added to `heard` and to OWNER_HEARD, so the write's other notices
    (tell_needed, tell_decided, tell_owner_change) leave it out: it hears the write once. There is no pilot gate, on purpose: a project outside the pilot gets the marked push.
    A front-only project (anchors.front_only) lists no builder to tell instead, so there the front mover itself is told, marked (handback_send); a project that lists a builder is as above. → the writer's reply line, or ""."""
    h = _hooks()
    meta = meta_of(item)
    owner, project = holder(item), str(meta.get("project") or "")
    if not is_open(item) or not owner or not tell_owner_on():
        return ""
    oid, wid = h.session_id(owner), h.session_id(writer)
    if not oid or not wid or wid == oid or "decision" in _needs_kinds(meta):
        return ""
    after = {h.session_id(x) for x in _needs_sessions(meta)}
    before = {h.session_id(x) for x in _needs_list(was_needs) if x.lower() not in _NEEDS_KINDS}
    if after != {oid} or not before or before == {oid} or not front_keeper(owner, project)[0]:
        return ""
    who, olabel, subject = _session_label(writer) or "a session", _session_label(owner), _title(item)
    nxt = _clip_line((str(meta.get("next") or "").strip().splitlines() or [""])[0], 160)
    line = f"[stackshot] {_gh.shown(gid)} is back with you alone (handed back by {who}): {subject}" + (f"; next: {nxt}" if nxt else "") + f" → {notice_link(gid)}"
    rec = {"gid": gid, "oid": oid, "olabel": olabel, "project": project, "who": who, "wid": wid, "subject": subject, "line": line, **({"mark": _mark_of(item)} if _mark_of(item) != _members.for_mark() else {})}      # the mark is kept only when it is not the first member's
    hold = handback_hold_s()
    dest = no_front(oid, project) if front_sender(oid) else oid      # a front agent mover is not handed the item by stackshot: its builder is told, else nobody (except a front-only project: no builder to tell instead, so its front mover is told itself, below)
    if not dest and front_sender(oid) and _anc.front_only(project):
        dest = oid         # a front-only project has no builder to tell instead: the front mover is the one who can act, so it is told itself (marked, handback_send); a project that lists a builder keeps its rule
    if dest and dest != oid and h.session_id(dest) == wid:              # ... and the builder that wrote the hand-back itself needs no line about its own write
        told = "nobody is told: a front agent is not handed an item on stackshot's own motion, so the board shows it (your own write; the project's builder is you)"
        dest = ""
    elif dest and dest != oid:
        if _held.can_fetch(dest):      # the builder's hook fetches held lines: the line rides its next turn (tell_or_hold); else it is pushed as a message
            told = f"its builder {_session_label(dest)} is passed a note that it is back with them alone, not them (a note for its next turn, not a wake-up): a front agent is not handed an item on stackshot's own motion"
        else:
            told = f"its builder {_session_label(dest)} is told it is back with them alone, not them: a front agent is not handed an item on stackshot's own motion"
    elif dest:
        told = "told it is back with them alone"
    else:
        told = "nobody is told: a front agent is not handed an item on stackshot's own motion, so it stays with them and the board shows it"
    if hold > 0 and dest:
        if _handback_hold(rec, hold):     # held for a few minutes; a close of the item inside the window sends the keeper only the close line
            tail = f"{told}, in {_handback_minutes(hold)} unless you close {_gh.shown(gid)} first (then it is told only that it was closed)"
        else:                             # the held line could not be written: sent at once, never lost
            if not handback_send(rec):
                told = "nobody is told: the board shows it"
            tail = told
    else:
        if dest and not handback_send(rec):
            told = "nobody is told: a front agent is not handed an item on stackshot's own motion, so the board shows it"
        elif not dest:
            handback_send(rec)      # nobody to tell: records the board line and the routing log line
        tail = told
    if heard is not None:
        heard.append(oid)
    OWNER_HEARD[(gid, oid)] = time.time()
    return f"\n(its {held_by(item)[1]} {olabel} is a front agent: {tail})"


# A builder that hands an item back to its front agent keeper and then closes the same
# item soon after woke the keeper twice. The hand-back line is now held for [board] handback_hold_seconds (default 180; 0 = sent at once, as before). A close of the item
# inside the window (any close: `writes.save` sees it) drops the held line, so the keeper hears only "closed by …" (tell_owner_close); a second hand-back
# of the same item inside the window replaces the first (one line, the latest `next`, the original due time). When the window ends the line is sent
# if the item is still open and its needs still name the keeper alone; if the item moved on, it is dropped. The held lines are kept in
# <state>/handback-held.json, so a restart loses none: the runner's fleet tick (every 60 s) sends what is due.
HANDBACK_HOLD_S = 180.0


_HANDBACK_LOCK = _xlock.XLock("handback-held")


def handback_hold_s() -> float:
    """[board] handback_hold_seconds: how long a hand-back line to a front agent keeper is held for a close to cancel it (default 180; 0 = no hold). Read where used (live)."""
    v = _cfg.get("board", "handback_hold_seconds")
    try:
        return max(0.0, float(v)) if v is not None and not isinstance(v, bool) else HANDBACK_HOLD_S
    except (TypeError, ValueError):
        return HANDBACK_HOLD_S


def _handback_minutes(seconds: float) -> str:
    m = max(1, int(round(seconds / 60.0)))
    return f"{m} minute" + ("" if m == 1 else "s")


def _handback_file() -> Path:
    return _cfg.state("handback-held.json")


def handback_read() -> dict[str, dict[str, Any]]:
    try:
        d = json.loads(_handback_file().read_text(encoding="utf-8"))
        return {str(k): v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def handback_write(d: dict[str, dict[str, Any]]) -> bool:
    """Write the held lines whole (an empty set removes the file) → True when written."""
    p = _handback_file()
    try:
        if not d:
            p.unlink(missing_ok=True)
            return True
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f".{p.name}.tmp")
        _atomic.write_text(p, json.dumps(d, ensure_ascii=False), tmp=tmp)
        return True
    except OSError as e:
        print(f"hand-back: held lines not written: {e}", file=sys.stderr, flush=True)
        return False


def _handback_hold(rec: dict[str, Any], hold: float, now: float | None = None) -> bool:
    """Hold the hand-back line `rec` (gid, oid, olabel, project, who, subject, line) for `hold` seconds. One per item and keeper: a second one inside the window replaces the line and keeps the first due time. → False when the line could not be kept (the caller sends it at once)."""
    now = time.time() if now is None else now
    key = f"{rec['gid']}|{rec['oid']}"
    with _HANDBACK_LOCK:
        d = handback_read()
        d[key] = {**rec, "due": float((d.get(key) or {}).get("due") or (now + hold))}
        return handback_write(d)


def handback_drop(gid: str, why: str = "") -> int:
    """The item closed (or is no longer handed back): its held hand-back lines are dropped → how many."""
    with _HANDBACK_LOCK:
        d = handback_read()
        gone = [k for k, v in d.items() if v.get("gid") == gid]
        if gone:
            for k in gone:
                d.pop(k, None)
            handback_write(d)
    if gone:
        print(f"hand-back: {gid}: {len(gone)} held line(s) dropped{(' (' + why + ')') if why else ''}", file=sys.stderr, flush=True)
    return len(gone)


def handback_send(rec: dict[str, Any]) -> bool:
    """Deliver one hand-back line: recorded for the router when the project's is live (its hand-back rule passes it, marked), else pushed at once with the mark; a record that cannot be written is pushed (never lost).
    for a front agent mover the line goes to the project's builder instead (tell_or_hold: it asks the builder nothing, so it rides the builder's next turn), or to nobody; in a front-only project (no builder to tell instead) the front mover itself is told, marked, as any mover is below. → True when
    a line was passed to someone, False when nobody was told (the board and the routing log hold it)."""
    h = _hooks()
    gid, oid, project, who, olabel = rec["gid"], rec["oid"], rec["project"], rec["who"], rec["olabel"]
    direct = front_sender(oid) and not no_front(oid, project) and _anc.front_only(project)      # a front-only project: no builder to tell instead, so the front mover is told itself (below), marked
    if front_sender(oid) and not direct:      # "back with you alone" is stackshot handing an item to a front agent by itself: it goes to the project's builder, or nowhere (the item stays with its mover)
        dest = no_front(oid, project)
        wid = str(rec.get("wid") or "")      # a record held before this release has no writer on file: unknown, so the builder may be the writer, and is not told about its own write
        if dest and wid and h.session_id(dest) != wid:
            tell_or_hold(gid, dest, str(rec["line"]).replace("is back with you alone", f"is back with {olabel}, a front agent, alone", 1)
                          + f" — told to you, not to {olabel}: an item is not handed to a front agent on stackshot's own motion", "changed", tag="owner")
            return True
        # no builder to tell, or the builder wrote the hand-back itself (or may have): the board holds it (the item's needs and History), the routing log says it was held
        why = "the project lists no builder to tell instead" if not dest else "the builder wrote the hand-back itself" if wid else "who wrote the hand-back is not on record, so the builder may have"
        _front_board_line(gid, oid, False, f"{why}, and an item is not handed to a front agent on stackshot's own motion", str(rec["line"]))
        _front_held_log(gid, oid, "progress", f"archived: front agent, {why} (hand-back)", str(rec["line"]))
        return False
    delivered = False
    if _router_live.is_live(project):
        try:
            nid = _routing.record(project, kind="board", to="", label=f"hand-back {_gh.shown(gid)}", who=who, text=f"handed back by {who}: {rec['subject']}",
                                  url=notice_link(gid), target="for " + olabel, pilot=True, live=True, handback=True)
            _router_live.stash(nid, rec["line"])
            delivered = True
        except Exception:
            pass       # not recorded: told at once below, never lost
    if not delivered:
        tell_kind("exempt", gid, oid, f"{rec.get('mark') or _members.for_mark()} {rec['line']}", tag="owner")      # exempt: "it is back with you" asks its mover to act, so a front agent of a front-only project is not held by the presence gate (as a hand-off notice is not)
    return True


def handback_tick(now: float | None = None) -> list[str]:
    """The fleet tick: send every held hand-back line whose window ended, if the item is still open and its needs still name the keeper alone; drop
    the rest. **At least once:** a line is sent first and removed from the file after, so a crash between the two (or a failed write of the file)
    sends it again at the next tick rather than never; a line whose send raises is tried at the next ticks and given up after 3 tries. → the gids sent."""
    h = _hooks()
    now = time.time() if now is None else now
    with _HANDBACK_LOCK:
        due = {k: v for k, v in handback_read().items() if float(v.get("due") or 0) <= now}
    sent: list[str] = []
    for key, rec in due.items():
        done = True
        try:
            item = _load(rec["gid"])
            meta = meta_of(item)
            if not is_open(item) or {h.session_id(x) for x in _needs_sessions(meta)} != {rec["oid"]} or "decision" in _needs_kinds(meta):
                print(f"hand-back: {rec['gid']} moved on while held, not sent", file=sys.stderr, flush=True)
            else:
                handback_send(rec)
                sent.append(rec["gid"])
        except Exception as e:  # noqa: BLE001
            print(f"hand-back: {rec.get('gid')} not sent: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
            tries = int(rec.get("tries") or 0) + 1
            done = tries >= 3
            if not done:
                with _HANDBACK_LOCK:
                    d = handback_read()
                    if key in d:
                        d[key]["tries"] = tries
                        handback_write(d)
        if done:
            with _HANDBACK_LOCK:
                d = handback_read()
                if d.pop(key, None) is not None:
                    handback_write(d)
    return sent


def _closed_by(item: dict[str, Any], who: str) -> str:
    """The words of a close in the mover's line: "closed by <who>: done (<reason>)", with "by <id>" after a superseded outcome."""
    meta = meta_of(item)
    sup, reason = str(meta.get("superseded_by") or ""), _clip_line(meta.get("reason"), 120)
    return f"closed by {who}: {meta.get('outcome') or 'done'}{' by ' + _gh.shown(sup) if sup else ''}" + (f" ({reason})" if reason else "")


def tell_owner_check_closed(gid: str, item: dict[str, Any], told: list[str]) -> bool:
    """The server's own close on a done check (a merged pull request) tells
    a front agent mover at once too, in the line tell_owner_close sends for a close by a session, with "stackshot's done check" as the
    closer. The same rules: not when [board] tell_owner is off, the mover is not a session or not a front agent, the mover is already among `told` (it keeps the page, so the keeper's line reached it), or its For you row failed and
    the old notice went to it (_FORYOU_FELL). → True when sent."""
    h = _hooks()
    meta = meta_of(item)
    owner, project = holder(item), str(meta.get("project") or "")
    if not tell_owner_on() or not _owner_is_session(owner):
        return False
    oid = h.session_id(owner)
    if not oid or oid in {h.session_id(t) for t in told} or not front_keeper(owner, project)[0] \
            or _fyev._foryou_key(gid, "closed", item) in _FORYOU_FELL:
        return False
    by = "stackshot's done check"
    tell_kind("close", gid, oid, f"[stackshot] {_gh.shown(gid)} {_title(item)}: {_closed_by(item, by)} \u2192 {notice_link(gid)}", tag="owner")      
    OWNER_HEARD[(gid, oid)] = time.time()
    return gate_result()[0] != "held"      # False when the gate held it: the caller does not count the mover as told


def tell_owner_close(gid: str, item: dict[str, Any], writer: str, closing: bool, heard: list[str]) -> str:
    """A session other than the mover closes the item, and the front agent that
    moves it is told at once, by one line without the owner's mark (any close, not only one with his words on it: that close is also a row on his For you
    list, which stays as it is, _foryou_on_save): the owner has nothing to do on a close, so it is not marked. It is delivered at once, router live or not, and
    by its kind (a close: a turn under presence plus touched), not by its first line: the server's own delivery to the mover is what reaches a front agent, and the gate reads
    the tag and kind, never the mark. There is no pilot gate, as for tell_handback. Not when the
    mover wrote it or is the owner or not a session, not when [board] tell_owner is off, not
    when the mover is not a front agent (it already hears a close through tell_owner), not when this write already told the mover
    (`heard`), not when the close's For you row failed and was told the old way (_FORYOU_FELL). This function once also told the mover of a builder's step, when a session the
    item's needs named took itself out of needs or finished its last step by a status done. That line is gone: a front agent mover hears of an
    item only when it is closed (here) or back with it alone (tell_handback); a builder's step stays on the item's History (one line a change)
    and, for a state-changing write, the page debt it leaves (_owed_mark). The mover is added to `heard` and to OWNER_HEARD so the write's other notices leave it out.
    → the writer's reply line, or "" (nobody told)."""
    hk = _hooks()
    if _writes.terminal_row():      # a terminal-prompt row (a script's notification of its own) tells no session
        return ""
    if not closing:
        return ""
    meta = meta_of(item)
    owner, project = holder(item), str(meta.get("project") or "")
    if not tell_owner_on() or not _owner_is_session(owner):
        return ""
    oid, wid = hk.session_id(owner), hk.session_id(writer)
    if not oid or not wid or wid == oid or oid in {hk.session_id(h) for h in heard}:
        return ""
    if not front_keeper(owner, project)[0] or _fyev._foryou_key(gid, "closed", item) in _FORYOU_FELL:
        return ""
    who, olabel, subject = _session_label(writer) or "a session", _session_label(owner), _title(item)
    tell_kind("close", gid, oid, f"[stackshot] {_gh.shown(gid)} {subject}: {_closed_by(item, who)} \u2192 {notice_link(gid)}", tag="owner")      
    res, why = gate_result()      # the gate may have held it: the reply says what became of it
    heard.append(oid)
    OWNER_HEARD[(gid, oid)] = time.time()
    return f"\n(its {held_by(item)[1]} {olabel} is a front agent: " + (f"not told that it was closed ({why}); the close is on the board)" if res == "held" else "told at once that it was closed)")


def live_pass(project: str, nid: str, to: str) -> None:
    """A notice delivered at once to an agent of a project the router is live for (not the keeper): ruled passed by the router's name,
    so it does not sit unruled (there is no keeper to chase it, and the board flags the unruled ones)."""
    if nid and _router_live.is_live(project):
        try:
            _routing.rule(nid, "passed", to=to, reason="delivered at once to the agent it is for", by=_router_live.BY)
        except Exception:
            pass


def pilot_relay(project: str, gid: str, item: dict[str, Any], what: str, writer: str, keeper: str, role: str = "name", tail: str = "") -> str:
    """Tell the page's keeper what another session changed on the board (one routing-log line, one notice). → a line for the writer's reply.
    tail replaces "the page update is yours" (the fallback after the writer left it undone, or a close told for its anchors)."""
    if _owner_ok.held(gid):      # waits for the owner's OK: no keeper or router acts on it yet
        return ""
    if front_keeper(keeper, project)[0] and not _router_live.holds(project, keeper):      # a front agent gets no page-owed notice; the charge already passed it by (pilot_charge); one that is only the address of a nameless page's notices is the router's
        return ""
    who = _session_label(writer) or "a session"
    subject = _title(item)
    tail = tail or f"the page update is yours as {'its agent' if role == 'agent' else 'its keeper'}"
    live = _router_live.holds(project, keeper, stand_in_too=(role != "agent"))      # a live project: the router rules this notice, the keeper (or the stand-in standing in for it) is not told; a page's own agent is told directly
    ask = "yours as" in tail          # "…so it is yours as its keeper" (the fallback after the writer left it undone) and "the page update is yours as its keeper" hand the debt to the keeper: an ask, delivered
    if not live and not ask and hold_notice(keeper, f"[board] {_gh.shown(gid)} {what} by {who} — {subject} ({project}) → {notice_link(gid)} — {tail}", "page-owed", gid=gid, project=project, sender=who):
        return f"\n(pilot project: this change is charged to the {'agent' if role == 'agent' else 'keeper'} {_session_label(keeper)}, who keeps the page; it reads this at its next turn, it was not woken for it)"      
    try:
        nid = _routing.record(project, kind="board", to="" if live else keeper, label=f"board {_gh.shown(gid)}", who=who, text=f"{what}: {subject}",
                              url=notice_link(gid), target="for " + who, pilot=True, live=live, hold="page-owed" if live and not ask else "")
    except Exception:
        nid = ""
    if live and nid:
        _router_live.stash(nid, f"[board] {_gh.shown(gid)} {what} by {who} — {subject} ({project}) → {notice_link(gid)} — "
                                + tail.replace("so it is yours as its keeper", "so the page update is owed").replace("the page update is yours as its keeper", "the page update is owed"))
        return ("\n(pilot project: this change is charged to the router, which passes the page update to the agent that keeps the page)")
    live_pass(project, nid, keeper)
    note = (f"[board] {_gh.shown(gid)} {what} by {who} — {subject} ({project}) → {notice_link(gid)}"
            + (f" — {tail} · notice {nid}" if nid else ""))
    _ho_told(gid, keeper)          # step 2: a hand-off to the keeper in this same write is not told a second time
    threading.Thread(target=_relay_push, args=(gid, keeper, note), daemon=True).start()
    return f"\n(pilot project: this change is charged to the {'agent' if role == 'agent' else 'keeper'} {_session_label(keeper)}, who keeps the page and has been told; write your own page or the hub's timeline as usual)"


def _ho_told(gid: str, who: str) -> None:
    """This write has told `who` about `gid` (a notice, a relay, a charge): its hand-off notice leaves it out, so nobody hears one write twice."""
    h = _hooks()
    try:
        told = getattr(HO_STATE, "told", None)
        if told is not None and who:
            told.add((gid, h.session_id(who)))
    except Exception:  # noqa: BLE001
        pass


def push_noted(to: str, note: str) -> None:
    """One notice to a session through push.py, on a thread of its own, for a notice path that names items in its text (the keeper's page-owed batch, the anchors prompt): the outcome is
    recorded on the open hand-off of any item the text names to that session (service/handoff.py `handoff_told_text`). A failure is a stderr line, as these senders always had it. Never raises."""
    h = _hooks()
    try:
        r = _proc.run([*_interp.resilient(PUSH), "--from", NAME, to, note], text=True, timeout=110, env={**os.environ, "ANCHOR_PUSH_SOURCE": "msg"})
        h.handoff_told_text(to, note, (r.stdout.strip().splitlines() or [""])[-1], link_only=True)
    except Exception as e:  # noqa: BLE001
        print(f"push: notice to {to} failed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)


def _relay_push(gid: str, keeper: str, note: str) -> None:
    """The keeper's page-owed notice, pushed on a thread of its own; a hand-off to the keeper that this push stands for is delivered (or not) by its outcome."""
    h = _hooks()
    try:
        r = _proc.run([*_interp.resilient(PUSH), "--from", NAME, keeper, note], text=True, timeout=110, env={**os.environ, "ANCHOR_PUSH_SOURCE": "msg"})
        out = (r.stdout.strip().splitlines() or [""])[-1]
        h.handoff_pushed(gid, keeper, out or "failed", (r.stderr.strip().splitlines() or [""])[-1])
    except Exception as e:  # noqa: BLE001
        h.handoff_pushed(gid, keeper, "failed", str(e))


def writer_charge(project: str, gid: str, writer: str, keeper: str, what: str, loose: bool) -> str:
    """charge a pilot board write to its writer, with the keeper as the fallback (_pilot_fallback_tick). → the writer's reply line."""
    h = _hooks()
    _ho_told(gid, writer)         # step 2: the writer hears this write in the reply
    h.owed_mark(project, writer, gid, settle="any" if loose else "ct", moves=keeper, what=what)
    which = ("any page write, a timeline line included, since only next or the park changed" if loose
             else "its Current state, since the item's state changed")
    return (f"\n(pilot project: the page update is yours in this turn: {project}, {which}. If it is still missing after "
            f"{h.grace_min()} min, it moves to {h.debt_mover(project, keeper)}.)")


def pilot_relay_many(keeper: str, rows: list[tuple[str, str, dict[str, Any], str, str]], head: str = "") -> list[str]:
    """Several debts moved to one keeper in one tick (the turn rule's fourth build: each relay cost the
    keeper a turn): one message listing them, rows = [(project, gid, item, what, writer)]. Each debt still gets its own
    routing-log line, as pilot_relay writes it, the lines sharing one `batch` id so a count of the turns notices cost counts
    the message once. `head` = another first line (the page-debt call's fallback to the -main agent, page_debt_fallback in service/page_debt.py)."""
    h = _hooks()
    batch = os.urandom(3).hex(); nids: list[str] = []
    rows = [r for r in rows if not _owner_ok.held(r[1])]
    if not rows:
        return nids
    held = [] if head else [r for r in rows if _router_live.holds(r[0], keeper, stand_in_too=True)]       # a live project: the router rules these, the keeper (or its stand-in) is not told; a caller that names its recipient (head: the page-debt fallback to the page's agent or -main) is delivered to
    if held:
        for project, gid, item, what, writer in held:
            who = _session_label(writer) or "a session"; subject = _title(item)
            try:
                nid = _routing.record(project, kind="board", to="", label=f"board {_gh.shown(gid)}", who=who, text=f"{what}: {subject}",
                                      url=notice_link(gid), target="for " + who, pilot=True, live=True)
            except Exception:
                continue          # not recorded: it stays in `rows` below and goes out as before, never lost
            _router_live.stash(nid, f"[board] {_gh.shown(gid)} {what} by {who} — {subject} ({project}) → {notice_link(gid)} — {who} left its page update undone past {h.grace_min()} min, so the page update is owed")
            nids.append(nid)
            rows = [r for r in rows if not (r[0] == project and r[1] == gid and r[3] == what and r[4] == writer)]
        if not rows:
            return nids
    lines = [head or f"[board] {len(rows)} page updates are yours as its keeper: their writers left them undone past {h.grace_min()} min."]
    for project, gid, item, what, writer in rows:
        who = _session_label(writer) or "a session"
        subject = _title(item)
        try:
            nid = _routing.record(project, kind="board", to=keeper, label=f"board {_gh.shown(gid)}", who=who, text=f"{what}: {subject}",
                                  url=notice_link(gid), target="for " + who, pilot=True, batch=batch)
        except Exception:
            nid = ""
        if nid:
            nids.append(nid); live_pass(project, nid, keeper)
        lines.append(f"- {_gh.shown(gid)} {what} by {who} — {subject} ({project}) → {notice_link(gid)}" + (f" · notice {nid}" if nid else ""))
    note = "\n".join(lines)
    threading.Thread(target=push_noted, args=(keeper, note), daemon=True).start()
    return nids


PUSH = [sys.executable, _paths.program("fleet", "push")]   # the delivery script (push.py since an earlier change); each call runs it through _interp.resilient


def _mentions_ref(gid: str) -> "re.Pattern[str]":
    """The id of a store id as a whole id in a text, in every form the board reads (board#N and <board name>#N, ghsync.forms_rx): not board#N0 (a longer number), not glued to a word or a `#` before it."""
    return re.compile(r"(?<![\w#/&-])" + _gh.forms_rx(_gh.shown(gid)) + r"(?!\d)", re.I)


_MENTION_LINES_MAX = 8          # the items a close notice lists (the rest as a count): a very long list once overran MSG_MAX


MENTIONED = threading.local()      # what the last close of this thread told (tell_close_mentions): ([item ids that named it], [the movers told]); the close's reply says it once


def mentions_reply(gid: str) -> str:
    """The reply line of a close for the notice to the movers of the items that name it, and forget it. "" when none named it."""
    got = getattr(MENTIONED, "got", None)
    MENTIONED.got = None
    if not got or got[0] != gid or not got[1]:
        return ""
    items, movers = got[1], got[2]
    return (f"\n({len(items)} other open item{'s' if len(items) != 1 else ''} name{'' if len(items) != 1 else 's'} {_gh.shown(gid)} in next or description ({', '.join(_gh.shown(x) for x in items[:6])}"
            f"{', …' if len(items) > 6 else ''}); {', '.join(movers) if movers else 'nobody'} {'has' if len(movers) == 1 else 'have'} been told)")


def _close_cause(gid: str, closed: dict[str, Any], outcome: str, reason: str, writer: str) -> str:
    """The words a close notice opens with: the closed item, how it ended and why, and who closed it (a superseded item names its replacement)."""
    cm = meta_of(closed)
    sup = str(cm.get("superseded_by") or "")
    how = f"{_hooks().rmod_outcome_word(cm.get('outcome') or outcome or 'done')}" + (f" by {_gh.shown(sup)}" if sup else "")
    why = _clip_line(cm.get("reason") or reason, 160)
    return f"{_gh.shown(gid)} {_clip_line(_title(closed), 100)} closed ({how}" + (f": {why}" if why else "") + f"){' by ' + _session_label(writer) if writer else ''}"


def _close_notices(by_sid: "dict[str, list[tuple[str, dict[str, Any]]]]", me: str, cause: str, verb: str, where: "Callable[[str, dict[str, Any]], str]",
                   intro: "Callable[[int], str]", tail: str) -> list[str]:
    """The sending half of a close's notice to the movers of open items (tell_close_mentions: the items that name the closed one; close_names.tell: the items it names): `by_sid` is
    {session: [(gid, item)]}, one batched notice per session, naming `cause` (the closed item, how it ended and why) and each item with `where(gid, item)`; `intro(n)` opens the list and `tail` ends it; `verb` is the
    router's line ("names it"). A recipient the router holds the project for gets the notice through the routing log (the path of wake_tell in service/wakes.py). → the sessions told."""
    h = _hooks()
    told: list[str] = []
    for sid, rows in by_sid.items():
        keep: list[tuple[str, dict[str, Any]]] = []
        for g, it in rows:
            m_ = meta_of(it)
            project, owner = str(m_.get("project") or ""), holder(it)
            if not _router_live.holds(project, sid):      # the recipient is the item's mover, so there is no "its own item" to tell directly
                keep.append((g, it)); continue
            thn = then_part(it, to=sid)
            try:
                nid = _routing.record(project, kind="board", to="", label=f"close {me}", who="stackshot", text=f"{cause}; {_gh.shown(g)} {verb}{thn}: {_title(it)}",
                                      url=notice_link(g), target="for " + _session_label(sid), pilot=True, live=True)
            except Exception:
                keep.append((g, it)); continue      # not recorded: told as before, never lost
            _router_live.stash(nid, f"[stackshot] {cause}. {_gh.shown(g)} {_title(it)} ({project}){thn}, {verb} → {notice_link(g)}")
        if keep != rows or not keep:
            told.append(sid)
        if not keep:
            continue
        batch = os.urandom(3).hex() if len(keep) > 1 else ""
        lines = []
        for g, it in keep[:_MENTION_LINES_MAX]:
            m_ = meta_of(it)
            project, owner = str(m_.get("project") or ""), holder(it)
            thn = then_part(it, to=sid)
            nid = ""
            if _anc.pilot_root(project) and sid != (h.session_id(owner) if owner else ""):
                try:
                    nid = _routing.record(project, kind="board", to=sid, label=f"close {me}", who="stackshot", text=f"{cause}; {_gh.shown(g)} {verb}{thn}: {_title(it)}",
                                          url=notice_link(g), target="for " + _session_label(sid), pilot=True, batch=batch)
                except Exception:
                    nid = ""
                live_pass(project, nid, sid)
            lines.append(f"- {_gh.shown(g)} {_clip_line(_title(it), 100)} ({where(g, it)}) → {notice_link(g)}" + (f" · notice {nid}" if nid else ""))
        if len(keep) > _MENTION_LINES_MAX:
            lines.append(f"- … and {len(keep) - _MENTION_LINES_MAX} more")
        body = f"[stackshot] {cause}." + intro(len(keep)) + "\n".join(lines) + tail
        tell_kind("close", ",".join(g for g, _i in keep), sid, body, tag="close")      # a front keeper hears a close only under presence plus touched
        if sid not in told and gate_result()[0] != "held":      # a front keeper the gate held was not told: the reply line must not say it was
            told.append(sid)
    return told


def tell_close_mentions(gid: str, outcome: str, reason: str, writer: str, skip: "set[str] | None" = None) -> list[str]:
    """(a next that says "after Sam's review" with no `after` can be left asleep after the item it named closed):
    a close tells the mover of every other open item whose next or description names the closed item, one batched notice per mover, naming the closed item, how it ended and why, and the
    items that named it. Left out: the closer itself (the session that wrote the close), the closed item, and the items in `skip` (the ones with the closed item in `after`: the wake they get
    is their notice). The mover is the item's mover as the model reads it; when that is the owner, or no session, the sessions its notices go to (notice_to) hear it instead. A superseded
    item names its replacement. → the session ids told."""
    h = _hooks()
    try:
        closed = _load(gid)
    except ToolError:
        return []
    cm = meta_of(closed)
    rx = _mentions_ref(gid)
    wid = h.session_id(writer) if writer else ""
    by_sid: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for g, _p in _item_files():
        if g == gid or g in (skip or set()):
            continue
        try:
            it = _load_open(g)
        except Exception:  # noqa: BLE001
            continue
        if it is None:
            continue
        m = meta_of(it)
        if not (rx.search(str(m.get("next") or "")) or rx.search(str(it.get("description") or ""))):
            continue
        try:
            mover = _item_read._model_of({**it, "gid": g}).mover
        except Exception:  # noqa: BLE001
            mover = ""
        sids = [h.session_id(mover)] if mover and not _members.is_member(mover) else [s for s, _w in notice_to(m)]
        for sid in dict.fromkeys(x for x in sids if x):
            if sid != wid:
                by_sid.setdefault(sid, []).append((g, it))
    me = _gh.shown(gid)
    cause = _close_cause(gid, closed, outcome, reason, writer)
    told = _close_notices(
        by_sid, me, cause, "names it",
        lambda g, it: f"its {'next' if rx.search(str((meta_of(it)).get('next') or '')) else 'description'} names {me}",
        lambda n: " An open item you move names it:\n" if n == 1 else f" {n} open items you move name it:\n",
        f"\nIf one of them waited on {me}, it can go on now: refresh its next and set after= for any wait that is left.")
    MENTIONED.got = (gid, list(dict.fromkeys(g for rows in by_sid.values() for g, _i in rows)), [_session_label(x) or x for x in told])
    return told


_NAMED_MAX = 5                  # the open items a close tells about because the closed item names them (the rest as one log line)
_NAMED_KEEP = 2000              # the closed items whose told pairs the state file keeps (the oldest go first)
# A line of the closed item's text that only points at an item says no fact about it: an id that stands in such lines alone tells nobody. The rule is strict on purpose (a missed real notice is worse than a
# false one; the rest is the later model check's): a line is a pointer line only when nothing is left of it once URLs, link targets, ids, connector words, one pointer phrase or list heading and punctuation
# are out. Any other word on the line tells.
_NAMED_POINTER = re.compile(
    r"(?<!\w)(?:(?:related )?(?:prs?|pull requests?|issues?|(?:open )?items?|links?)\s*:|parent:"
    r"|same as|duplicates? of|dup of|superseded by|supersedes|rides? on|waits? at|(?:also )?reworded(?: my open items?)?|follow-?up of|part of|fixes|closes|depends on|blocked by"
    r"|related to|related|relates to|continues|see|tracking|refs?"
    r"|\uad00\ub828 \uc774\uc288|\uc911\ubcf5|\uad00\ub828|\ucc38\uace0|\ucc38\uc870|\ub3d9\uc77c|\ub300\uccb4)(?!\w)",          # the Korean ones as whole tokens
    re.I)
_NAMED_ID = re.compile(r"(?:\w[\w-]*)?#\d+")
_NAMED_CONN = r"(?:(?<!\w)(?:and|\ubc0f|\uc640|\uacfc)(?!\w))"            # connector words between ids


def _pointer_line(ln: str) -> bool:
    """True when nothing is left of the line but ids, URLs, link targets, connector words, one pointer phrase and punctuation (rule above)."""
    t = re.sub(r"https?://\S+|\]\([^)]*\)", " ", ln)
    t = _NAMED_POINTER.sub(" ", _NAMED_ID.sub(" ", t), count=1)
    return not re.sub(r"[\W_]", "", re.sub(_NAMED_CONN, " ", t))


_NAMED_ASK = "Check whether a step or premise of this item changed; if one did, update its next steps; if not, no action. Nothing was changed on it."


def _named_state() -> Path:
    return _cfg.state("close-names-told.json")


def _named_claim(gid: str, wanted: list[str]) -> list[str]:
    """The open items of `wanted` that this closed item has not told yet, recorded as told now (one lock, the state file replaced whole): the same pair is told once, whatever re-closes the item. → those."""
    p = _named_state()
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p.with_suffix(".lock"), "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        d = d if isinstance(d, dict) else {}
        old = d.pop(gid, [])
        old = old if isinstance(old, list) else []
        fresh = [g for g in wanted if g not in old]
        d[gid] = [*old, *fresh]
        while len(d) > _NAMED_KEEP:
            d.pop(next(iter(d)))
        tmp = p.with_suffix(".tmp")
        _atomic.write_text(p, json.dumps(d), tmp=tmp)
    return fresh


def tell_close_names(gid: str, outcome: str, reason: str, writer: str, skip: "set[str] | None" = None, told_by_mentions: "set[str] | None" = None) -> list[str]:
    """The other direction of tell_close_mentions (a closed item can make the step of an open item it names moot): a close finds the open items its description, outcome text and reason name (the same
    reference reader: <board name>#N, the whole number) and tells the mover of each, one batched notice per mover, to check whether a step or premise changed. It changes nothing on those items, wakes none and
    needs no model. Left out: the closed item, an item that is not open, the closer's own, the items in `skip` (an `after` link or a wait on it: its wake is the notice) and in `told_by_mentions` (it named the closed
    item and was just told), a pair told before, and an id that stands only in pointer lines (_pointer_line). At most _NAMED_MAX items; the rest are one log line. The recipient is a session as in tell_close_mentions (a member's item goes to the sessions its notices
    go to); an item with none is one log line. → the session ids told."""
    h = _hooks()
    try:
        closed = _load(gid)
    except ToolError:
        return []
    cm = meta_of(closed)
    texts = [("description", closed.get("description")), ("outcome text", cm.get("outcome_text")), ("reason", cm.get("reason") or reason)]
    left = set(skip or ()) | set(told_by_mentions or ()) | {gid}
    named: list[tuple[str, str]] = []                  # (item id, the text that names it): every number of the text is a candidate id, and _mentions_ref (the forward reader) says which are named, in a line that is not only a pointer
    for where_, text in texts:
        for n in dict.fromkeys(re.findall(r"\d{1,9}", str(text or ""))[:500]):
            g = f"{_gh.letter()}{n}"
            if g in left or g in [x for x, _w in named]:
                continue
            rx = _mentions_ref(g)
            lines = [ln for ln in str(text).splitlines() if rx.search(ln)]
            if lines and not all(_pointer_line(ln) for ln in lines):      # a mention in a line of a changed fact still tells
                named.append((g, where_))
    wid = h.session_id(writer) if writer else ""
    picked: list[tuple[str, dict[str, Any], str]] = []
    for g, where_ in named:
        try:
            it = _load(g)
        except Exception:  # noqa: BLE001
            continue
        if is_open(it):
            picked.append((g, it, where_))
    if len(picked) > _NAMED_MAX:
        print(f"close: {gid} names {len(picked)} open items, {len(picked) - _NAMED_MAX} not told (the limit is {_NAMED_MAX})", file=sys.stderr, flush=True)
        picked = picked[:_NAMED_MAX]
    by_sid: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    wheres = {g: w for g, _i, w in picked}
    sids_of: dict[str, list[str]] = {}
    for g, it, _w in picked:
        m = meta_of(it)
        try:
            mover = _item_read._model_of({**it, "gid": g}).mover
        except Exception:  # noqa: BLE001
            mover = ""
        sids = [h.session_id(mover)] if mover and not _members.is_member(mover) else [s for s, _w2 in notice_to(m)]
        sids_of[g] = [x for x in dict.fromkeys(sids) if x]
        if not sids_of[g]:
            print(f"close: {gid} names {g}, which has no session to tell", file=sys.stderr, flush=True)
    fresh = set(_named_claim(gid, [g for g, _i, _w in picked if sids_of[g]]))
    for g, it, _w in picked:
        if g in fresh:
            for sid in sids_of[g]:
                if sid != wid:
                    by_sid.setdefault(sid, []).append((g, it))
    me = _gh.shown(gid)
    return _close_notices(
        by_sid, me, _close_cause(gid, closed, outcome, reason, writer), "is named by it",
        lambda g, it: f"named in its {wheres.get(g, 'text')}",
        lambda n: " An open item you move is named in it:\n" if n == 1 else f" {n} open items you move are named in it:\n",
        f"\n{_NAMED_ASK}")


def tell_wait_failed(gid: str, item: dict[str, Any], what: str, why: str, skip: list[str] | None = None) -> str:
    """A wait that can no longer end (a check whose pull request was closed unmerged) is told at once to the keeper of the item's
    page (project_keeper: its builder or -main agent): the item stays open, and the keeper
    decides what it waits on now. (An `after` item that is dropped or closed undone is not one: the item is released with the wake
    notice, which says so.) `skip` = session ids already
    told of the same event. → the session id told, "" when nobody."""
    h = _hooks()
    meta = meta_of(item)
    project = str(meta.get("project") or "")
    k = project_keeper(project)
    kid = h.session_id(k) if k else ""
    if not kid or kid in (skip or []):
        if not kid:
            print(f"waiting: {gid} wait failed ({why}); no keeper to tell", file=sys.stderr, flush=True)
        return ""
    tell_kind("stuck", gid, kid, f"[stackshot] {_gh.shown(gid)} \"{_title(item)}\" ({project}){then_part(item, to=kid)}: its wait ({what}) can no longer end: {why}. "
                          f"The item stays open. As {keeper_words(project, k)}: see that its mover or the session doing the work "
                          f"gives it what it waits on now (a new check, a wake, an item to wait after) or closes it. → {notice_link(gid)}", tag="wait")
    return kid


_UNDELIVERED_KEEP = 5       # the last this many failed deliveries stay on an item (metadata.undelivered); a state change drops them


def record_undelivered(gids: str, to: str, tag: str, why: str) -> list[str]:
    """A notice that could not be delivered is recorded on the item it was about (the owner's one rule: a failed delivery was a log
    line nobody read), as `metadata.undelivered` = [{to, tag, at, why}], the last _UNDELIVERED_KEEP. A filing record: no clock
    moves; the server's note goes to the History (nothing is posted to the issue). The item shows it in `get`, and the brief and
    board.md count the open items that carry one. `gids` = one store id or several, comma-separated (a batched
    notice). A state change by a session drops the record: the item has moved since. The same failure (same session, tag and reason) within an hour of its record is not written again: a send that
    fails on every pass leaves one record and one History line an hour, never one per tick. → the gids recorded."""
    out = []
    for g in [x for x in re.split(r"[,\s]+", str(gids or "")) if _GID.match(x)]:
        with _writes.ITEM_LOCK:                       # re-read under the lock: an update that landed meanwhile is kept
            try:
                it = _load(g)
                meta = dict(meta_of(it))
                rows = [x for x in (meta.get("undelivered") if isinstance(meta.get("undelivered"), list) else []) if isinstance(x, dict)]
                who, why200, now = _session_label(to) or str(to), _clip_line(why, 200), time.time()
                if any(x.get("to") == who and x.get("tag") == tag and x.get("why") == why200 and now - float(x.get("at") or 0) < 3600 for x in rows):
                    continue      # the same failure again (a tick that tells the same thing, a pane that stays unreachable): one record, so a failing send writes the item once an hour at most
                rows.append({"to": who, "tag": tag, "at": now, "why": why200})
                meta["undelivered"] = rows[-_UNDELIVERED_KEEP:]
                it["metadata"] = meta
                _writes.save(g, it, note=f"a notice ({tag}) to {_session_label(to) or to} was not delivered: {_clip_line(why, 160)}")
                out.append(g)
            except Exception as e:  # noqa: BLE001  — the record never fails the pass that told
                print(f"{tag}: {g} undelivered notice not recorded: {e}", file=sys.stderr, flush=True)
    return out


def _hold_project(target: str, gid: str = "") -> str:
    """The project page a held notice is logged under: the item's (the first of `gid`), else the page that lists the target."""
    for g in [x for x in re.split(r"[,\s]+", str(gid or "")) if _GID.match(x)][:1]:
        try:
            pr = str((meta_of(_load(g))).get("project") or "")
            if pr:
                return pr
        except Exception:  # noqa: BLE001
            pass
    try:
        roles = _anc.session_roles()
        return str((roles.get(_sr._role_name(roles, target)) or {}).get("project") or "")
    except Exception:  # noqa: BLE001
        return ""


def hold_notice(target: str, text: str, kind: str, *, gid: str = "", project: str = "", sender: str = "", asks: bool = False, owner_words: bool = False, whole: bool = False, report: bool = False) -> bool:
    """THE decision point for a notice this server delivers itself. A notice to a BACKGROUND agent that asks nothing of it
    is not pushed as a new turn: it is held (held.py, server-side) and handed over with the agent's next turn, and the routing log says so with the reason
    "held: asks nothing (kind)". The sender names the kind (held.KINDS) and what it knows: `asks` (the agent is named in needs, moves the item, is handed it, its wait
    ends), `owner_words` (the notice carries his words); held.decide answers, and anything unsure is delivered. A front agent, a kind the code does not know, a
    notice marked for the owner and a failure here all deliver as before. `whole`: the text is a session's message (the message tool's fyi), held with all its words and line breaks
    (held.add whole=True); False is a status notice, one line cut at held.LINE_MAX. `report`: a plain report, pushed by held_due_tick when no turn takes it in time. → True when the notice was held (the caller sends nothing). Never raises."""
    if gid and _owner_ok.held(gid):      # not kept for a later turn either
        return True
    try:
        if not kind or not target or not _held.decide(kind, is_background=bool(_agents._back_agent(target)), text=text, owner_words=owner_words, asks=asks, target=target):
            return False
        if not _held.add(_held.key_of(target), kind, text, sender=sender or NAME, gid=gid, whole=whole, to=target if report else ""):
            return False
        try:
            proj = project or _hold_project(target, gid)
            if proj:
                _routing.record_auto(proj, "held", _held.reason(kind), next_turn=kind, kind="board", label=f"{kind} {gid}".strip(), who=sender or NAME, text=text,
                                     target="for " + (_session_label(target) or str(target)), pilot=bool(_anc.pilot_root(proj)))
        except Exception as e:  # noqa: BLE001  — the log line is a record; the hold stands without it
            print(f"held: {kind} notice for {target} not logged: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return True
    except Exception as e:  # noqa: BLE001
        print(f"held: {kind} notice for {target} not held, delivered as before: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return False


def held_due_tick() -> "list[threading.Thread]":
    """The minute set's step: the plain reports no turn has taken in time are pushed, each receiver's together, in their own words; one that is not taken stays held. → the sending threads (a test joins them)."""
    def run(key: str, to: str, ids: list[str], texts: list[str]) -> None:
        try:
            r = _proc.run([*_interp.resilient(PUSH), "--from", NAME, to, "\n\n".join(texts)], text=True, timeout=110,
                          env={**os.environ, "ANCHOR_PUSH_SOURCE": "msg", "ANCHOR_PUSH_DOOR": "open"})
            out = (r.stdout.strip().splitlines() or [""])[-1]
        except Exception as e:  # noqa: BLE001
            out = f"{e.__class__.__name__}: {e}"
        if out.startswith(("delivered", "queued", "inbox")):
            _held.ack(key, ids=ids, shown=True)
        else:
            print(f"held: {len(ids)} report(s) for {to} not pushed, kept: {out or 'no result'}", file=sys.stderr, flush=True)
            _held.defer(key, ids)
    threads = [threading.Thread(target=run, args=due, daemon=True) for due in (_held.take_due() if _held.enabled() else [])]
    for t in threads:
        t.start()
    return threads


def _done_close(what: str) -> bool:
    """Is this notice's `what` a close with the outcome done (`was completed (done…`)? Only that asks a background agent nothing: a dropped or superseded item tells a builder to stop. False when unsure."""
    return str(what or "").startswith("was completed (done")


def _asks_of(gid: str, item: dict[str, Any], sid: str) -> bool:
    """Does the item put something to this session: it is named in its needs, or it is the item's mover as the model reads it (a change to it may be an instruction)? True when unsure."""
    h = _hooks()
    try:
        meta = meta_of(item)
        if any(h.session_id(x) == sid for x in _needs_sessions(meta)):
            return True
        mover = _item_read._model_of({**item, "gid": gid}).mover
        return bool(mover) and h.session_id(mover) == sid
    except Exception:  # noqa: BLE001
        return True


def tell_or_hold(gid: str, owner: str, note: str, hold: str, tag: str = "wake") -> "threading.Thread | None":
    """The notice senders' one entry for a notice of a kind that asks nothing (`hold` is a held.KINDS kind): held for a background agent's next turn
    when hold_notice says so (before anything is recorded as told, so a hand-off notice is not suppressed by it), else tell_woken as ever. → the sending thread, None when held."""
    if hold and hold_notice(owner, note, hold, gid=gid):
        return None
    return tell_woken(gid, owner, note, tag=tag)


def door_target(owner: str, gid: str = "", tag: str = "") -> str:
    """The back session a notice for `owner` goes to instead (the board's `back` field, front_turn.door_for), when `owner` is the board's front agent and one is named; else "" (the notice goes to `owner` as before: no `back`, or another recipient; a back
    session that cannot take it now keeps it waiting). The one exception is the person's board answer (`tag` answer): it goes to the front agent when he asked it to tell him about the item (the item's `tell_him`, front_turn.asked), the case he opened it at the front agent for."""
    back = _front_turn.door_for(owner)
    if back and tag == "answer" and _front_turn.asked(owner, gid):
        return ""
    return back


NOTICE_STAND_IN: "Callable[..., Any] | None" = None      # a test's sender for tell_woken (tests/_env.notices); None in a running server


def tell_woken(gid: str, owner: str, note: str, tag: str = "wake", result: "dict[str, Any] | None" = None) -> "threading.Thread | None":
    """The wake pass's one line to the item's mover, through push.py in the background (as the keeper relay sends). A
    failure is a stderr line and, since the owner's one rule, a record on the item (record_undelivered), never an exception: the
    pass has already saved the item. `gid` may name several items (a batched notice, comma-separated). `tag` names the sender in
    those lines (the recycle pass sends through here too). `result`, when given, is filled in by the thread: {"ok": bool, "why": str}, plus "repeat" when the taker just had a line about these items and this one was not pushed (the migration's send_wake waits for it).
    a notice for a front agent first passes front_gate (its kind: progress | close | stuck | exempt, from tell_kind's hint, else from the tag); a held one returns None like "no owner".
    A notice that asks nothing of a background agent goes through tell_or_hold instead. A stall or hand-over notice (`wake_route.WAKE_TAGS`) is taken only by a pane that is awake and working (`wake_route.route`): for one that is asleep
    or runs only a shell it goes to the next awake session of the fallback order, as a line that says whom it was meant for, and the item records the wake undelivered to its mover (the hand-off counts as not delivered; it moves on only when the mover's pane is gone);
    with none awake the item records it undelivered and nobody is pushed (a front agent is never on the order). A notice for a session that is retired reaches a taker the same way (fleet/retired_recipient.py). → the sending thread (a test joins it), None with no owner."""
    if _owner_ok.held(gid):      # no agent hears of an item that waits for the owner's OK
        return None
    if NOTICE_STAND_IN is not None:
        return NOTICE_STAND_IN(gid, owner, note, tag=tag, **({} if result is None else {"result": result}))
    h = _hooks()
    if not owner:
        print(f"{tag}: {gid} has no owner to tell", file=sys.stderr, flush=True)
        return None
    doored = bool(back := door_target(owner, gid, tag))
    if doored:      # the board's front agent has one door, its back session (the board's `back` field): the notice goes there, and the front gate below sees no front agent
        owner = back
    if front_gate(gid, owner, note, tag, getattr(FRONT_HINT, "kind", "")):
        return None
    kind = getattr(FRONT_HINT, "kind", "") or FRONT_TAG_KIND.get(tag, "progress")      # the gate's own kind, read here: the push thread below has no hint of its own
    try:
        told = getattr(HO_STATE, "told", None)      # step 2: what this write has told, so its hand-off notice does not double it
        if told is not None:
            told.update((g, h.session_id(owner)) for g in re.split(r"[,\s]+", str(gid)) if g)
    except Exception:  # noqa: BLE001
        pass
    def push(to: str, text: str) -> tuple[str, str]:
        r = _proc.run([*_interp.resilient(PUSH), "--from", NAME, to, text], text=True, timeout=110,
                      env={**os.environ, "ANCHOR_PUSH_SOURCE": "msg", "ANCHOR_PUSH_KIND": kind, "ANCHOR_PUSH_DOOR": "open", "ANCHOR_PUSH_TAKER": _wake_route.vm_taker(gid, to, tag, lambda: _hold_project(to, gid))})      # the door was applied above (door_target); push.py stores the kind on the queued line: the "N queued earlier" digest never files an exempt one
        return (r.stdout.strip().splitlines() or [""])[-1], (r.stderr.strip().splitlines() or [""])[-1]
    def run() -> None:
        try:
            to, text = owner, note
            rt = None if doored else _wake_route.route(gid, owner, tag, _hold_project(owner, gid))      # a line the door moved waits for the back session: it is rerouted to no one else
            taker, tried = (rt.to, rt.tried) if rt else (owner, [])
            if taker != owner:
                why = "; ".join(tried) or "no session is awake"
                label = _session_label(owner) or owner
                if not taker:
                    why = f"{label} is not awake and no one on the fallback order is ({why})"
                    print(f"{tag}: {gid} wake for {owner} not taken: {why}", file=sys.stderr, flush=True)
                    record_undelivered(gid, owner, tag, why)
                    if result is not None:
                        result.update(ok=False, why=why)
                    h.handoff_pushed(gid, owner, "failed", why)
                    return
                record_undelivered(gid, owner, tag, f"{label} is not awake; sent to {_session_label(taker) or taker} instead ({why})")
                to, text = taker, f"[stackshot] This was meant for {label}, whose pane is not awake ({why}); you are the next on the fallback order.\n{note}"
                if not rt.fresh:      # the hand-off's one retry meets the same asleep pane: the taker has the line already
                    if result is not None:
                        result.update(ok=True, why="", repeat=True)      # ok for the hand-off's retry; `repeat`: this text was not pushed
                    h.handoff_pushed(gid, owner, "failed", f"{label} is not awake")
                    return
            out, err = push(to, text)
            if result is not None:
                result.update(ok=out.startswith(("delivered", "queued", "inbox")), why="" if out.startswith(("delivered", "queued", "inbox")) else f"{out or 'no result'}{(' — ' + err) if err else ''}")
            if not out.startswith(("delivered", "queued", "inbox")):
                why = f"{out or 'no result'}{(' — ' + err) if err else ''}"
                print(f"{tag}: {gid} notice to {to} not delivered: {why}", file=sys.stderr, flush=True)
                record_undelivered(gid, to, tag, why)
            if to != owner:
                h.handoff_pushed(gid, owner, "failed", f"{_session_label(owner) or owner} is not awake")      # the notice reached a taker, not the session handed the item: the hand-off is not taken
            else:
                h.handoff_pushed(gid, owner, out or "failed", err)     # step 2: a hand-off to this session is delivered, waiting or failed by this push
        except Exception as e:  # noqa: BLE001
            if result is not None:
                result.update(ok=False, why=f"failed: {e}")
            print(f"{tag}: {gid} notice to {owner} failed: {e}", file=sys.stderr, flush=True)
            record_undelivered(gid, owner, tag, f"failed: {e}")
            h.handoff_pushed(gid, owner, "failed", str(e))
    th = threading.Thread(target=run, daemon=True)
    th.start()
    return th


def tell_check_closed(gid: str, item: dict[str, Any], label: str) -> list[str]:
    """The server closed `gid` itself on its done check: its mover is told in one line (holder, the mover as it stood before the close; a close is told to the mover alone,
    never to its `then` or its creator). A front agent mover hears it as a close by another session does, in one line without the owner's mark (tell_owner_check_closed). A close with the owner's own words on the item
    is also a row on his For you list, made when the close is saved (_foryou_on_save). → the session ids told."""
    h = _hooks()
    meta = meta_of(item)
    project = str(meta.get("project") or "")
    owner = holder(item)
    told: list[str] = []
    oid = h.session_id(owner) if owner else ""
    front = bool(owner) and front_keeper(owner, project)[0]
    if oid and not front:
        tell_woken(gid, oid, f"[stackshot] {_gh.shown(gid)} closed itself: its done check passed ({label}): {_title(item)} ({project}){then_part(item, to=oid)} → {notice_link(gid)}", tag="check")
        told.append(oid)
    elif not oid:
        print(f"check: {gid} closed, and nobody moves it to tell", file=sys.stderr, flush=True)
    if front and _fyev._foryou_key(gid, "closed", item) in _fyev._FORYOU_FAILED:       # the row could not be written: the old notice, so the close still reaches someone
        if tell_close_owner(gid, item, owner, project, "", by=f"stackshot's done check ({label})"):
            told.append(oid)
    try:
        if tell_owner_check_closed(gid, item, told):
            told.append(oid)
    except Exception as e:  # noqa: BLE001  — the close is saved; a notice that fails is a stderr line
        print(f"check: {gid} closed but its mover was not told: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return told


HO_STATE = threading.local()      # per write: the hand-offs it has just recorded ({gid: to}), the (gid, session) pairs it has already told, and the front agents its gate kept as a hand-back (`handback`, set by gates.fix_front_mover, cleared by the update tool)


def handoff_notify(gid: str, item: dict[str, Any]) -> str:
    """At the tail of a create or update: the hand-off this write just recorded is told to its new mover when no notice of the write has told it already (a change of `mover` or
    `then` names no one in needs, so tell_needed said nothing). Not the owner, not a front agent (an item notice wakes none of them). → the reply line, or ""."""
    h = _hooks()
    try:
        to, at = (getattr(HO_STATE, "fresh", None) or {}).pop(gid, ("", None))
        r = _ho.record_of(item)
        if not to or not r or r.get("at") != at or not _hread.handoff_on() or _members.is_member(to):
            return ""
        told = getattr(HO_STATE, "told", set())
        tid = h.session_id(to)
        if any(g == gid and (s == tid or _hread.ho_same(s, to)) for g, s in told):
            return ""
        proj = str((meta_of(item)).get("project") or "")
        if front_keeper(to, proj)[0] and not _hread.front_handed_by_peer(r, to, proj) and not r.get("words"):      # a front agent is told only of a hand-off from a session some project page lists when the item's project is front-only, or of one a sibling front agent made on the owner's words (the record keeps them)
            kept = any(_anc.same_session(v, to) for v in getattr(HO_STATE, "handback", None) or ())      # …or of a hand-back: this very write's gate kept the mover as sent because the front agent holds the item's first open named step (gates.handed_back); a mover another session
            if not kept or not own_step(meta_of(item), to, past_his=True):      # sent again after the swap (the mover's no) is no hand-back, and the step must still stand after the write for the notice to start a turn
                return ""
            tell_kind(own_move_kind(to, gid, {gid: item}, named=True, past_his=True), gid, tid or to, _hread.handoff_text(gid, item, r), tag="handoff")      # the kind is read for the name the item stores (a step line's own letter case matches it), the push goes to the id
            return f"\n({_session_label(to)} has been told it is handed {_gh.shown(gid)} back)"
        tell_woken(gid, tid or to, _hread.handoff_text(gid, item, r), tag="handoff")
        return f"\n({_session_label(to)} has been told it is handed {_gh.shown(gid)})"
    except Exception as e:  # noqa: BLE001
        print(f"handoff: {gid} not told: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return ""
