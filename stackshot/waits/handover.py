"""handover.py: a finished step reaches the session the next step names, by the system, not by whoever remembers.

A step is done (ticked by its proof, or marked by hand) and the next open step opens with another session: the item's mover becomes that session and it is told, with the step's text. The notice of
a ticked step goes to the item's mover; the session named on the next step is told by this module. This module decides; the item is written and the session told by the server
(`proofs.handover` (service/proofs.py), called by `proofs.proof_item` and by `update` when it marks a step done), and the audit reads the record it leaves (`audit_checks.check_step_handover`).

  next_open(meta, keeper)                      (text, opener) of the first open step that is not a bare sub-step: the step whose session is next
  peer_opener(row, item_project, front_only)   is the step's opener a live front agent of the item's own project in a front-only project: the one front agent a hand-over, the write check and the audit's reword treat as a session
  open_before(steps, i)                        is a step open before position i of the checklist: only then can a hand-over carry the item to the step at i
  decide(meta, keeper, mover, kind_of, down_of, same)   {"action": move | fallback | none, "to", "step", "hash", "why"}
  mark(meta, h, kind, to, at, why)             the record, `metadata.handover` = {"step": <hash>, "kind": moved | fallback, "to", "at"[, "why"]}; one record, the last step handled
  skip_reason(meta, mover, same, label, owner)   why the hand-over leaves an item alone: on hold, a decision wait, needs naming another session (the server and the audit share it)
  fresh(before, after)                         the record after a write when it is new or changed: the History's `step hand-over: …` line
  handled(meta, h, kind)                       was the step with hash `h` handed over (kind "moved") or fallen back on (kind "fallback") already?

The first open step decides, in the checklist's order: several open steps are several sessions' turns, each handed over in its turn when the one before is done. The rules, in this order:
  - no open step, a step that names no one, or one that names the item's mover: nothing to do;
  - the owner (his step is his; the system never moves an item to him), a front agent or a retired session (the front-step rule of front_step.py moves its step on, and no item notice wakes a front agent),
    a name that is no session of the fleet: nothing is moved. One front agent is a session here: a live front agent of the item's own project when that project is front-only (peer_opener: the pair
    `mover=` already allows, and a hand-off notice is exempt from the front gate), so the step hands the item to it like to any other session;
  - a session that is down or unknown (no pane, its last turn ended in an error): the item stays with its mover, who is told the step and why ("fallback"); the step is never lost;
  - otherwise the mover becomes that session ("move").
Idempotent: a step already handed over (kind "moved") is not handled again, and one that fell back is told once; it is handled again only when the session can be reached.
Pure functions of strings and metadata: no server import."""
from __future__ import annotations

import hashlib
from typing import Any, Callable

from stackshot.model import steps as _steps
from stackshot.waits import builderless as _bl
from stackshot.model.schema import NEEDS_KINDS

KEY = "handover"
SESSION, FRONT, OWNER, OTHER = "session", "front", "owner", "other"       # what kind_of(name) answers
MOVED, FALLBACK = "moved", "fallback"
GRACE_S = 1800.0           # the audit waits this long after a step is done before it says the next session was not reached


def step_hash(text: Any) -> str:
    """A step's identity for the record: twelve hex digits of its text as the checklist compares it (steps.key)."""
    return hashlib.sha1(_steps.key(text).encode("utf-8")).hexdigest()[:12]


def next_open(meta: dict[str, Any], keeper: str = "") -> tuple[str, str]:
    """(text, opener) of the item's first open step that is not a bare sub-step; ("", "") when there is none."""
    for s in _steps.open_in_line_order(_steps.view(meta, keeper=keeper or str((meta or {}).get("owner") or ""))):
        if not _steps.is_bare(s["text"]):
            return s["text"], _steps.opener(s["text"])
    return "", ""


def record_of(meta: dict[str, Any] | None) -> dict[str, Any]:
    r = (meta or {}).get(KEY)
    return r if isinstance(r, dict) else {}


def handled(meta: dict[str, Any] | None, h: str, kind: str) -> bool:
    """Was the step with hash `h` handed over (kind moved) or fallen back on (kind fallback) already?"""
    r = record_of(meta)
    return bool(h) and r.get("step") == h and r.get("kind") == kind


def fresh(before: dict[str, Any] | None, after: dict[str, Any] | None) -> dict[str, Any]:
    """The record `after` carries when it is new or changed against `before` (another step or another kind), else {}: the History's `step hand-over: …` line, one per hand-over, read from the item diff."""
    a, b = record_of(before), record_of(after)
    return b if b and (a.get("step"), a.get("kind")) != (b.get("step"), b.get("kind")) else {}


def mark(meta: dict[str, Any], h: str, kind: str, to: str, at: float, why: str = "") -> None:
    meta[KEY] = {"step": h, "kind": kind, "to": to, "at": at, **({"why": why[:160]} if why else {})}


def skip_reason(meta: dict[str, Any], mover: str, same: Callable[[str, str], bool], label: Callable[[str], str] = str, owner: str = "the owner") -> str:
    """Why an item is left alone by the hand-over and by the release notice ("" when it is not): on hold, or its needs name a decision or a session other than its mover. One copy for the server and the audit.
    `same(a, b)` says whether two names are one session, `label(name)` shows a name, `owner` is how the owner is called in the words."""
    raw = meta.get("needs")
    needs = [str(x).strip() for x in raw if str(x).strip()] if isinstance(raw, list) else ([str(raw).strip()] if str(raw or "").strip() else [])
    decision = any(x.lower() == "decision" for x in needs)
    if meta.get("hold") and not decision:
        return "parked"
    if decision:
        return f"its needs name a decision: it waits on {owner}"
    others = [x for x in needs if x.lower() not in NEEDS_KINDS and not (mover and same(x, mover))]
    return f"its needs name {', '.join(label(x) for x in others)}, not its mover" if others else ""


def peer_opener(row: dict[str, Any] | None, item_project: str, front_only: Callable[[str], bool]) -> bool:
    """Is a step's opener (`row`: its session-roles row {"role", "project", "retired"}) a live front agent of the project the item is filed under, in a project with no builder (`front_only(project)`, from
    anchors.front_only)? Such a peer is told of a hand-over like any session, so a step that opens with it is a real hand-over (when an open step comes before it: open_before). A retired agent, one of another
    project and any front agent of a project that has a builder are not: the write check and the front-step rule treat them as before. `front_only` is called only once the row is a live front agent of the
    item's own project, so a project read that fails touches that case alone; it raises there and the caller keeps the old behavior. One test for the write check, the hand-over and the audit's reword."""
    return _bl.front_of(row, item_project) and bool(front_only(item_project))


def open_before(steps: list[dict[str, Any]], i: int) -> bool:
    """Is a step of the checklist `steps` (the dicts of steps.view; `i` is the step's stored position in that list) open before it in the order of the lines of next, and not a bare sub-step? The hand-over follows
    a done step to the next open one, so a step the hand-over is to carry the item to needs an open step in front of it: as the first open step it is handed nothing, because no step is done before it. "Before"
    is the line order (steps.open_order), not the stored slot: an old open step that an update lists again keeps its early slot, so a slot below `i` is not a line above it. A step that is not open has no line:
    the open steps stored before it count."""
    order = _steps.open_order(steps)
    before = order[:order.index(i)] if i in order else [n for n in order if n < i]
    return any(not _steps.is_bare(steps[n]["text"]) for n in before)


def decide(meta: dict[str, Any], keeper: str, mover: str, kind_of: Callable[[str], str], down_of: Callable[[str], str], same: Callable[[str, str], bool]) -> dict[str, Any]:
    """What to do about the first open step after a step was done. `kind_of(name)` says what the opener is (SESSION, FRONT, OWNER, OTHER), `down_of(name)` why a session cannot take the item now ("" when it can),
    `same(a, b)` whether two names are one session. → {"action": "move" | "fallback" | "none", "to": the opener, "step": its text, "hash": its hash, "why": the reason for none and fallback}."""
    text, nm = next_open(meta, keeper)
    out: dict[str, Any] = {"action": "none", "to": nm, "step": text, "hash": step_hash(text) if text else "", "why": ""}
    if not text:
        out["why"] = "no open step is left"
    elif not nm:
        out["why"] = "the next step names no one"
    elif mover and same(nm, mover):
        out["why"] = "the next step is the mover's own"
    else:
        k = kind_of(nm)
        if k == OWNER:
            out["why"] = "the next step is the owner's: no item moves to him by itself"
        elif k == FRONT:
            out["why"] = "the next step is a front agent's: the front-step rule moves it on"
        elif k != SESSION:
            out["why"] = f"{nm} is no session of the fleet"
        elif handled(meta, out["hash"], MOVED):
            out["why"] = "the step was handed over already"
        elif (down := down_of(nm)):
            out.update(action="none" if handled(meta, out["hash"], FALLBACK) else "fallback", why=down if not handled(meta, out["hash"], FALLBACK) else "the mover was told already that this session is down")
        else:
            out["action"] = "move"
    return out
