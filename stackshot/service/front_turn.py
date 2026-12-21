"""front_turn.py: when a notice or a message may start a turn of a front agent.

A front agent is a session the person talks to. An inbound notice (the router's pass, a message with the person's mark) starts a turn of it in two cases only:
  1. it needs his attention and he is talking with that front agent now (`telling.present_fronts`: his last prompt in that pane is within [presence] minutes);
  2. he explicitly asked that front agent to tell him about the notice's subject.
Any other notice never reaches a front agent, not even held: the router sends it to the item's builder when it is about the builder's work, and otherwise logs it (ruling archived); a message that names an item of his, marked for him, is written onto the item (or held for the agent's next turn when no item can take it) and starts no turn.
A message that carries the person's mark but names no open item of his (`his_items`) and none he asked that agent to tell him about (`asked`) is held for the agent's next turn and starts none: the mark is explicit, and an item is what it must point at.
The digest of lines queued for a pane (`messaging.digest_fyi`, from `inbox.take`) is asked the same: a turn only under these two cases, else its lines are filed as fyi lines and start none.
One more case, off until an instance names the agent: `[front] result_turn_agents` lists front agents to which a session that was handed work by them (a message of theirs that reached it within `[front] result_turn_hours`, or an open item the session moves that the agent itself handed it: the item's hand-off record names the agent as the sender and the session as the new mover) may write the result and start a turn, whether or not he is there
(`messaging.handed_to`, `messaging.router_result`; the reader of the three keys is here: `result_turn_agents`, `result_turn_hours`, `result_turn_cap_per_hour`). Such a line is stored with the kind `exempt`, so the digest never files it. It is no case of `warranted`: the message tool and the router decide it before they ask this module.
One more case, off until an instance names the script, decided by the message tool alone: `[front] turn_senders` lists scripts (the bare name they send as) whose message to a front agent starts its turn, marked or not, never an fyi, at most `[front] turn_sender_cap_per_hour` an hour per script and agent (`messaging.script_turn`; the readers are here: `turn_senders`, `turn_sender_cap_per_hour`). Its line is stored with the kind `exempt`.
The reader of one more key is here, off by default and decided by the message tool and the router: `[front] to_background_senders` (`to_background_senders`: front agents whose messages to a front agent go to the project's background agent).

The record of case 2 is the item's own `tell_him` list (the update tool's `tell_him`): a front agent he asked to tell him about an item lists itself there. It is written only by a write that carries his own words (`said`,
checked against the transcript; gates.gate_tell_him), never by a session on its own say, and it is not `observers` (those hear a close or a reopen, and no entry of them is a request to be told). A notice matches the record by its
subject, an item it names, and by nothing else; a closed item no longer matches (but for the notice of its own close, which the item notices' gate asks with `closed`). Reading only: this module writes nothing.

Imports point down only: it reads the store and the model; `telling` is imported where used, because telling's gate reads this module too."""
from __future__ import annotations

import logging
import math
import re
from typing import Iterable

from stackshot.anchors import anchors as _anc
from stackshot.core import config as _cfg
from stackshot.model import model as _model
from stackshot.core import members as _members
from stackshot.model.needs import _tell_him_of, _waits_decision
from stackshot.service.store import _load

log = logging.getLogger(__name__)

_GID = re.compile(r"^[a-z]\d+$")

RESULT_TURN_HOURS = 24         # a message of the front agent to a session counts as a hand-over of work for this long
RESULT_TURN_CAP_PER_HOUR = 6   # the most result turns one session may start in one front agent in an hour


def to_background_senders() -> list[str]:
    """`[front] to_background_senders`: the front agents (case-folded names) that send nothing to a front agent: their messages go to the target project's background agent (service/messaging.py). None by default; a value that is no list of names lists nobody (config.notes() says so)."""
    raw = _cfg.get("front", "to_background_senders", default=[])
    return [str(x).strip().casefold() for x in raw if isinstance(x, str) and str(x).strip()] if isinstance(raw, list) else []


def request_item_senders() -> list[str]:
    """`[front] request_item_senders`: the agents (case-folded names) whose handoff message files an item by itself (service/request_item.py). None by default; a value that is no list of names lists nobody (config.notes() says so)."""
    raw = _cfg.get("front", "request_item_senders", default=[])
    return [str(x).strip().casefold() for x in raw if isinstance(x, str) and str(x).strip()] if isinstance(raw, list) else []


def result_turn_agents() -> list[str]:
    """`[front] result_turn_agents`: the front agents a session they handed work to may start a turn of with its result (names, case-folded). [] when the key is missing, is no list, or holds no name: nothing changes for the instance."""
    raw = _cfg.get("front", "result_turn_agents", default=[])
    return [str(x).strip().casefold() for x in raw if isinstance(x, str) and str(x).strip()] if isinstance(raw, list) else []


def result_turn_hours() -> float:
    """`[front] result_turn_hours` (24 by default): how long after a message of the front agent to a session that session's reply may start a turn. A value that is no finite number above 0 (a boolean, a string, nan, inf, an integer too large for a float) reads as 24 (`config.notes` says so)."""
    raw = _cfg.get("front", "result_turn_hours", default=RESULT_TURN_HOURS)
    try:
        v = float(raw) if isinstance(raw, (int, float)) and not isinstance(raw, bool) else 0.0
        return v if math.isfinite(v) and v > 0 else float(RESULT_TURN_HOURS)
    except (TypeError, ValueError, ArithmeticError):      # OverflowError: an integer of hundreds of digits
        return float(RESULT_TURN_HOURS)


def result_turn_cap_per_hour() -> int:
    """`[front] result_turn_cap_per_hour` (6 by default): the most turns one sender may start in one listed front agent in an hour; past it a message is held as it is without the key (the loop stop). 0 turns the case off. A value that is no whole number from 0 reads as 6."""
    raw = _cfg.get("front", "result_turn_cap_per_hour", default=RESULT_TURN_CAP_PER_HOUR)
    return raw if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0 else RESULT_TURN_CAP_PER_HOUR


def turn_senders() -> list[str]:
    """`[front] turn_senders`: the names of scripts whose message to a front agent starts its turn (bare names, case-folded: the name the script sends as, without the label `(a script on <machine>)`). [] when the key is missing, is no list, or holds no name: no script starts a turn and nothing changes for the instance."""
    raw = _cfg.get("front", "turn_senders", default=[])
    return [str(x).strip().casefold() for x in raw if isinstance(x, str) and str(x).strip()] if isinstance(raw, list) else []


def turn_sender_cap_per_hour() -> int:
    """`[front] turn_sender_cap_per_hour` (6 by default): the most turns one listed script may start in one front agent in an hour; past it the message is handled as without the key. 0 turns the case off. A value that is no whole number from 0 reads as 6."""
    raw = _cfg.get("front", "turn_sender_cap_per_hour", default=RESULT_TURN_CAP_PER_HOUR)
    return raw if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0 else RESULT_TURN_CAP_PER_HOUR


def door_back() -> str:
    """`[front] back`: the one back session that stands at the board's front agent's door (the name of a session). "" when the key is missing, is no name or is not set: nothing changes for the instance (a message or notice for the front agent goes to it as before)."""
    raw = _cfg.get("front", "back", default="")
    return raw.strip() if isinstance(raw, str) else ""


def door_alive(back: str) -> bool:
    """Can a line still reach the back session `back`? Its row is in the sessions index under that name or id, is running or gone for less than the grace, is no retired name-line session and its pane is not dead (liveness.pane_dead).
    False on any failure and for a session the index does not know: the door then stays open to the front agent (fail open)."""
    try:
        from stackshot.fleet import liveness as _lv
        from stackshot.fleet import sessions_registry as _sr
        idx = _sr._sessions_index()
        rows = [r for k, r in idx.items() if isinstance(r, dict) and (k == back or str(r.get("name") or "") == back)]
        if not rows:
            return False
        roles = _anc.session_roles()
        held = next((k for k in roles if k.casefold() == back.casefold()), "")
        if held and roles[held].get("retired") and not any(_lv.running(r) for r in rows):
            return False
        return any(_lv.present(r) and not _lv.pane_dead(r) for r in rows)
    except Exception:  # noqa: BLE001
        return False


def _door_front() -> str:
    """The front agent the door guards: the one front agent anchors.sole_front resolves, else, with `[front] back` set, the name `[front] agent` (or the board's record) gives as it stands, so a board whose roster has no entry for the configured name still guards its door. "" with no `back`."""
    if not door_back():
        return ""
    return _anc.sole_front() or _anc.front_value()


def door_for(agent: str) -> str:
    """The back session a message or notice for `agent` goes to instead, when `agent` is the board's front agent (anchors.sole_front, else the name `[front] agent` or the board's record gives: `_door_front`) and `[front] back` names a back session that is alive (`door_alive`); else "".
    "" for any other agent, for the back session itself, with no `back` key and on any failure: today's routing stands."""
    try:
        back = door_back()
        if not back or not str(agent or "").strip():
            return ""
        front = _door_front()
        if not front or not _anc.same_session(agent, front) or _anc.same_session(agent, back):
            return ""
        return back if door_alive(back) else ""
    except Exception as exc:  # noqa: BLE001
        log.warning("front door: door_for gave no door after %s; the message goes where it was addressed", type(exc).__name__)
        return ""


def front_for(to: str) -> tuple[str, str]:
    """The other direction of the door: (the front agent as it is called now, what `to` was) when `to` is an address a message for the front agent must not stay at: "back" (the back session `[front] back`, alive), "old name" (a name the front agent
    used to go by, from the sessions registry's names of it, not its current one) or "project" (the page key of the project the front agent is listed on). ("", "") for the front agent's own name or id, for any other address, with no `back`, with a back session that
    cannot take a line, when the back session and the front agent are one, and on any failure (today's routing stands). Reading only: the caller tests the sender, the mark and the item."""
    try:
        back = door_back()
        t = str(to or "").strip()
        front = _door_front()
        if not back or not t or not front or not door_alive(back):
            return "", ""
        from stackshot.fleet import sessions_registry as _sr
        cur = _sr.display_name(front) or front
        if _anc.same_session(back, cur) or _anc.same_session(back, front):
            return "", ""
        if _anc.same_session(t, back):
            return cur, "back"
        if t.casefold() != cur.casefold() and t.casefold() in {n.casefold() for n in _sr.names_of(front)}:
            return cur, "old name"
        if _anc.same_session(t, cur) or _anc.same_session(t, front):
            return "", ""
        roles = _anc.session_roles()
        project = str((roles.get(_sr._role_name(roles, front)) or {}).get("project") or "")
        if project and t.rstrip("/").removesuffix(".md") == project:
            return cur, "project"
        return "", ""
    except Exception as exc:  # noqa: BLE001
        log.warning("front door: front_for found no front agent after %s; the message goes where it was addressed", type(exc).__name__)
        return "", ""


def install_door() -> None:
    """Hand the page and board verbs (projects/project_verbs.py, which may not import service/) the door's refusal text. Every process that can reach them calls this once where it starts: the server through service/projects.py,
    the command line through tools/project.py and tools/roles_migrate.py. Without it those verbs refuse the front agent nothing (tests/front_door_pages_scenario.py lists the entry points)."""
    from stackshot.projects import project_verbs as _pv
    _pv.DOOR_REFUSAL = door_refusal


def door_refusal(field: str, names: Iterable[str]) -> str:
    """The refusal line of a new write that puts the board's front agent in `field` (observers, then, needs or mover) while `[front] back` is set: "" when no name in `names` is the front agent or no `back` is set."""
    try:
        back = door_back()
        front = _door_front() if back else ""
        if not back or not front or not any(_anc.same_session(n, front) for n in names if str(n or "").strip()):
            return ""
        return (f"{front} is the board's front agent and takes no part in `{field}`: its one direct door is its back session, {back}. Name {back} instead (or leave the field out); "
                f"what only the person can decide reaches him on the board, and {back} passes on to {front} what he must hear.")
    except Exception as exc:  # noqa: BLE001
        log.warning("front door: door_refusal(%s) gave no refusal after %s; the write is not guarded", field, type(exc).__name__)
        return ""


def _gids(subject: Iterable[str] | str) -> list[str]:
    """The item ids of a subject (a list, or a comma or space separated string): only the store's own spelling, a letter and digits."""
    parts = re.split(r"[,\s]+", subject) if isinstance(subject, str) else [str(x) for x in subject]
    return [p for p in parts if _GID.match(p)]


def present(agent: str) -> bool:
    """Case 1's half: is he talking with this front agent now (telling.present_fronts)? False on any failure: no presence, no turn."""
    try:
        from stackshot.service import telling as _telling
        return any(_anc.same_session(agent, name) for name in _telling.present_fronts())
    except Exception:  # noqa: BLE001
        return False


def asked(agent: str, subject: Iterable[str] | str, closed: bool = False) -> bool:
    """Case 2: did he ask this front agent to tell him about the subject: is the agent listed in the `tell_him` of an open item the subject names? A completed item no longer matches, unless `closed`: the
    notice is about that item's own close (it is saved as completed before its observers are told). False on any failure."""
    for gid in _gids(subject):
        try:
            it = _load(gid)
            if it.get("status") == "completed" and not closed:
                continue
            if any(_anc.same_session(agent, ob) for ob in _tell_him_of(it.get("metadata") or {})):
                return True
        except Exception:  # noqa: BLE001  — an unreadable item records no ask
            continue
    return False


def warranted(agent: str, subject: Iterable[str] | str = (), needs: bool = True) -> bool:
    """May a notice about `subject` start a turn of the front agent `agent`: case 2 (asked), or case 1 (`needs` him and he is there: present)? `needs` is the caller's own test of whether the notice needs him."""
    return asked(agent, subject) or (bool(needs) and present(agent))


def his_items(subject: Iterable[str] | str) -> list[str]:
    """The open items the subject names that are his to act on: needs holds `decision` (read first, from the item alone), or the model reads him as the one who moves the item (your-call, your-step) or, on a parked one,
    picks it up when the wait ends (a park with him as the mover). The model's mover decides, not needs alone: an item whose needs lost `decision` but whose mover is still him counts. [] when none. Fails closed: an item
    that cannot be read counts as none (an exception never reaches the caller), so a notice that depends on this finds nothing and is held, never delivered on a guess. A model that cannot be derived hides no plain
    `needs: decision` item."""
    out: list[str] = []
    for gid in _gids(subject):
        try:
            it = _load(gid)
            if it.get("status") != "open":
                continue
            if _waits_decision(it.get("metadata") or {}):
                out.append(gid)
                continue
        except Exception:  # noqa: BLE001  — an unreadable item is no item of his
            continue
        try:
            from stackshot.service import item_read as _item_read
            mod = _item_read._model_of({**it, "gid": gid})
            if mod.owner_moves or (mod.state == _model.WAITING and mod.wait is not None and _members.is_member(mod.picker)):
                out.append(gid)
        except Exception:  # noqa: BLE001  — a model that cannot be derived: no step of his is found, the decision test above stood alone
            continue
    return out


def names_his(agent: str, subject: Iterable[str] | str) -> bool:
    """Does the subject name an item a marked message to the front agent `agent` may point at: an open item of his (`his_items`), or one he asked that agent to tell him about (`asked`: the agent is in its `tell_him`, though
    the item is moved by a builder and waits on no decision of his)? False on any failure: nothing is named on a guess."""
    try:
        gids = _gids(subject)
        return bool(his_items(gids) or asked(agent, gids))
    except Exception:  # noqa: BLE001
        return False
