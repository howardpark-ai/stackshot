"""park_step.py: which open steps of a session a park would hide, and the line the server writes for a park. Pure: no clock, no file, no server import.

A park of a whole item (a time or a relay wait) holds every open step on it until the day. A step the mover could start now then sits idle and nobody is told. So a park that names nothing it waits for is turned into a wait of one step (`convert`) while the
mover holds such a step (`startable`), and a park that goes through with no `happened` sentence still leaves a timeline line the server writes (`line`).

An open step of the mover's is startable unless its words say it waits: it is the proof step of an event (a release or a merge: `step_proof.has_proof`), it is a condition on an event
(`step_proof.gates`), it names a day ahead (`self_wait.dated_wait`) or it reads as a wait (`model_guards.reads_as_wait`). The owner's steps, another session's and a front agent's are not the
mover's: they are left out. The steps are read the way the board's health check reads an open session step (health/parked.py `session_steps`: `steps.open_in_line_order` of `steps.view`, the
name before the colon a session and not the owner), here for the one session that parks; that module sits outside the layers, so its test is not imported."""
from __future__ import annotations

import datetime as dt
import threading
from typing import Any, Callable

from stackshot.model import model_guards as _mg
from stackshot.model import step_proof as _sp
from stackshot.model import steps as _steps
from stackshot.waits import handoff as _ho
from stackshot.waits import self_wait as _sw
from stackshot.core.text import one_line

LINE_MAX = 150                      # the sentence is kept under timeline.MAX (160)


def own_open(meta: dict[str, Any], mine: Callable[[str], bool]) -> list[str]:
    """The first lines of the open steps of the session `mine(name)` names, in line order (the stored checklist as steps.view reads it)."""
    out: list[str] = []
    for s in _steps.open_in_line_order(_steps.view(meta)):
        name = _steps.opener(s.get("text"))
        if not name or _steps.is_his(s.get("text")) or not _ho.is_session_name(name) or name.lower() in _steps.KINDS:
            continue
        if mine(name):
            out.append(_steps.first_line(s.get("text")))
    return out


def startable(lines: list[str], proofs: Any, today: dt.date) -> list[str]:
    """The lines among `lines` the mover could start now: those whose words do not say they wait (see the module text). `proofs` is metadata.step_proof."""
    proofs = proofs if isinstance(proofs, dict) else {}
    return [ln for ln in lines
            if not (_sp.has_proof(ln, proofs, _steps.key) or any(True for _ in _sp.gates(ln)) or _sw.dated_wait(ln, today) or _mg.reads_as_wait(ln))]


def convert(base: list[str], hand: list[str], sender: str, day: str, reason: str, relay: bool, shown_id: str = "") -> dict[str, str] | None:
    """A park that would hide the startable steps `hand` is accepted as a wait of one step. `base` is the open steps as the write leaves them (one line each). The wait becomes a step of its own, opened by the
    mover's name as the first startable step opens it ("<you>: check back on <day> (<why>)": a day ahead, so the model reads it as a step that waits and the build steps stay live), added after `base`.
    -> {"next": the lines with it, "line": the timeline sentence, "note": the reply line}, or None when `base` already holds a step of that day (nothing new to write)."""
    who = _steps.opener(hand[0]) or sender.strip() or "the mover"
    why = _clip(reason, 90) if reason.strip() else ("his news" if relay else "nothing was said")
    step = f"{who}: check back on {day} ({why})"
    if any(_steps.key(x) == _steps.key(step) for x in base):
        lines = list(base)
    else:
        lines = [*base, step]
    first = hand[0].strip()
    first = first if len(first) <= 70 else first[:70].rstrip() + "..."
    more = f" (and {len(hand) - 1} more)" if len(hand) > 1 else ""
    note = (f"\n(parked the proof step, not the item: \"check back on {day}\" now carries the wait, and the build step{'s' if len(hand) > 1 else ''} stay live"
            f", start \"{first}\"{more}; no retry needed)")
    return {"next": "\n".join(lines), "line": line(sender.strip(), "relay" if relay else "time", day, "", reason), "note": note}


_PENDING = threading.local()


def set_pending(text: str) -> None:
    """The timeline sentence the update tool made for a park it turned into a step: the service write of the same thread takes it (`take_pending`), so the line is written under the item's lock."""
    _PENDING.text = text


def take_pending() -> str:
    text = getattr(_PENDING, "text", "") or ""
    _PENDING.text = ""
    return text


def _clip(text: str, room: int) -> str:
    text = one_line(text)
    return text if len(text) <= room else text[: max(room - 3, 0)].rstrip() + "..."


def line(who: str, kind: str, until: str, event: str, reason: str) -> str:
    """The sentence the server writes when a session parks an item (a time or a relay wait) and passes no `happened`: who parked it, until when, and what it waits on. `reason` is the wait's
    reason as the call gave it (wait_reason, else wait_basis), "" for none; `event` is what a relay waits on ("" for none). One line, under the timeline's cap."""
    what = f" on {event}" if kind == "relay" and event else " on news only the owner relays" if kind == "relay" else ""
    day = f" until {until}" if until else ""
    head = f"{who or 'A session'} parked this item{what}{day}"
    room = LINE_MAX - len(head) - len(": ") - 1
    why = _clip(reason, room) if reason.strip() and room > 20 else ""
    return head + (f": {why}" if why else " (no reason was given)") + "."


def first_startable(meta: dict[str, Any], mine: Callable[[str], bool], today: dt.date) -> str:
    """The first open step of the session `mine(name)` names that it could start now ("" when none): what a notice to a woken mover names, so it starts the work instead of parking the item."""
    hand = startable(own_open(meta, mine), meta.get("step_proof"), today)
    return hand[0] if hand else ""
