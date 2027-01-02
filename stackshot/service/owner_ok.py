"""owner_ok.py: a member's new or edited item waits for the owner's OK before any agent acts on it.

`metadata.owner_ok` on an item is the hold: who changed it, whether the item is new, the title, description and next steps as they stood before the first waiting change, and the question the item had then.
It is written by the save itself (`hold`, called by writes.save, the one writer of an item), so every way a write reaches an item goes through it: a tool call, the client API, a key pass. A write is a
member's when its caller is held as one (member_scope.held_member: a signed-in member, their connector, an agent signed in by a key listed as theirs, their machine token or key pass), never the
instance's admin or the board's first member (the owner whose OK is asked). The one rule: what such a write adds to the title, description or next steps (the checklist and `step=`) is held, and so is a new item and a reopen; where the owner could not rule
on a hold (a closed item, a test item no list shows) the write is refused. Comments, answers, done marks and closes are not held. While it stands the item is the owner's decision, no session's write
reaches it (writes.held_guard) and no notice about it is pushed (telling.tell_woken, pilot_relay). The owner's OK or Reject on the card ends it (service/answer.py).

The server's own job and prompt cards (terminal-prompt, job-gap, job-failed, job-ok) are no member's item change: their writes run under `card_write`, which holds nothing and refuses nothing. The text a
machine sends for such a card is not held. No tool call enters it."""
from __future__ import annotations

import contextlib
import contextvars
import time
from collections import Counter
from typing import Any, Iterator

from fastmcp.exceptions import ToolError

from stackshot.core import members as _members
from stackshot.core import store as _cstore
from stackshot.core.text import one_line
from stackshot.model import owner_steps as _hs
from stackshot.model import steps as _steps
from stackshot.model import key_card as _key_card
from stackshot.model.item import meta_of
from stackshot.service import member_scope as _scope
from stackshot.service import store as _svcstore

MARK = "owner_ok"
OK, REJECT = "OK", "Reject"
_PRIOR = ("needs", "ask", "ask_rows", "options", "links", "draft", "draft_head", "brief", "mover", "then")      # the question and whose move it was: given back when the hold ends
_WAS = ("next", "next_by", "steps", "step", "step_lines", "state", "outcome", "outcome_text", "reason", "superseded_by")      # what Reject puts back, with the title, description and status
_MOVED = ("mover", "then", "step", "step_lines", "brief")      # what the member's own write sets that OK keeps
_SHOWN = 300      # characters of one side of a change on the card


_CARD: contextvars.ContextVar[bool] = contextvars.ContextVar("owner_ok_card", default=False)


@contextlib.contextmanager
def card_write() -> Iterator[None]:
    """Around the server's own raise, clear or close of a job or prompt card, and nothing else."""
    token = _CARD.set(True)
    try:
        yield
    finally:
        _CARD.reset(token)


def in_card_write() -> bool:
    return _CARD.get()


def record(item: Any) -> dict[str, Any] | None:
    rec = meta_of(item).get(MARK) if isinstance(item, dict) else None
    return rec if isinstance(rec, dict) else None


def held(gids: str) -> bool:
    """Whether every item named (one id, or several joined by commas) waits for the owner's OK."""
    ids = [g.strip() for g in str(gids or "").split(",") if g.strip()]
    for gid in ids:
        try:
            if record(_svcstore._load(gid)) is None:
                return False
        except (ToolError, OSError, ValueError):
            return False
    return bool(ids)


def by_member() -> bool:
    """Whether this write waits for the owner: a held member's, and not the owner's own (nobody is asked to OK what they wrote)."""
    who = _scope.CALLER.get()
    return _scope.held_member(who) and not _scope.is_board_owner(who)


def _rows(meta: dict[str, Any]) -> tuple[list[str], list[str]]:
    """(the open steps in the order of their lines, the dropped ones); the line the server made for the owner is neither."""
    rows = _steps.view(meta)
    made = _steps.key(_hs.recorded(meta))
    left = sorted((s for s in rows if s["status"] == _steps.OPEN), key=lambda s: s.get(_steps.LINE, len(rows)))
    return [k for k in (_steps.key(s["text"]) for s in left) if k != made], [k for k in (_steps.key(s["text"]) for s in rows if s["status"] == _steps.DROPPED) if k != made]


def _cut(v: Any) -> str:
    text = one_line(v)
    return text if len(text) <= _SHOWN else text[:_SHOWN].rstrip() + " …"


def _changes(before: dict[str, Any], item: dict[str, Any]) -> list[str]:
    """What the card says changed, one line each; [] when the title, description and next steps stand. A close takes steps away as done marks do, so on a closed `item` only what was added counts."""
    done = item.get("status") == "completed"
    out = ["reopened"] if before.get("status") == "completed" and not done else []
    out += [f"{name}: \"{_cut(before.get(f))}\" → \"{_cut(item.get(f))}\""
            for f, name in (("subject", "title"), ("description", "description")) if str(before.get(f) or "").strip() != str(item.get(f) or "").strip()]
    was, meta = meta_of(before), meta_of(item)
    (had, dropped), (has, drops) = _rows(was), _rows(meta)
    added = list((Counter(has) - Counter(had)).elements())
    out += [f"new next step: \"{_cut(k)}\"" for k in added]
    step = str(meta.get("step") or "").strip()
    if step and step != str(was.get("step") or "").strip():
        out.append(f"new step: \"{_cut(step)}\"")
    if done:
        return out
    out += [f"next step removed: \"{_cut(k)}\"" for k in (Counter(drops) - Counter(dropped)).elements()]
    if [k for k in had if k in has] != [k for k in has if k in had]:
        out.append("next steps reordered")
    return out


def hold(before: dict[str, Any] | None, item: dict[str, Any], who: str, new: bool) -> None:
    """The one rule for a write by the member `who`, on `item` as it is about to be saved: put it on the owner's OK when the write adds it or changes what an agent would act on, and refuse the write where
    no OK could be given. A second change while one waits keeps the first "before"."""
    if _key_card.asks_about(item):      # the server's card about a caller's key keeps its own Approve and Reject
        return
    meta = dict(meta_of(item))
    rec = record(before) if before is not None else None
    changed = new or before is not None and bool(_changes(before, item))
    owner = _members.first_name()
    if changed and _cstore.is_test(item):
        raise ToolError(f"Refused: a test item is in no list {owner} reads, so a member's title, description or next steps on it could never get their OK. File it without test=True.")
    if item.get("status") == "completed":
        if changed:
            raise ToolError(f"Refused: a closed item cannot wait for {owner}'s OK. Close it without changing its title, description or next steps, or reopen it with the change (status=open with a next).")
        return
    if rec is None:
        if not changed:
            return
        was_meta = meta_of(before) if before is not None else {}
        rec = {"new": new, "prior": {k: was_meta[k] for k in _PRIOR if k in was_meta} if before is not None else {k: meta[k] for k in _PRIOR if k in meta}}
        if before is not None:
            rec["was"] = {**{f: before.get(f) for f in ("subject", "description", "status")}, **{k: was_meta[k] for k in _WAS if k in was_meta}}
    else:
        rec = dict(rec)
    rec.update(by=who, at=time.time(), moved={**(rec.get("moved") or {}), **{k: meta[k] for k in _MOVED if k in meta}})      # who the member's own write hands it to, and its step: OK keeps them
    meta[MARK] = rec
    if rec["new"]:
        what = f"{who} added this item. OK to let agents act on it?"
    else:
        was = rec["was"]
        lines = _changes({**{f: was.get(f) for f in ("subject", "description", "status")}, "metadata": {k: was[k] for k in _WAS if k in was}}, item)
        what = f"{who} edited this item; it waits for your OK.\n" + "\n".join(f"- {x}" for x in lines)
    for k in _PRIOR:
        meta.pop(k, None)
    meta["needs"] = ["decision"]
    meta["ask"] = what
    meta["options"] = [{"label": OK, "line": "Agents may act on the item as it now reads"},
                       {"label": REJECT, "line": "Close the new item" if rec["new"] else "Put the item back as it was"}]
    item["metadata"] = meta


def keep(before: dict[str, Any] | None, item: dict[str, Any]) -> None:
    """A card write on a card that already waits (a member edited it): the owner's question and its two answers stay, so the card does not leave their move while it is still held."""
    if record(before) is None or item.get("status") == "completed":
        return
    was, meta = meta_of(before), dict(meta_of(item))
    for k in _PRIOR:
        meta.pop(k, None)
    meta.update({k: was[k] for k in _PRIOR if k in was})
    item["metadata"] = meta


def card_passes(meta: dict[str, Any], step: str) -> bool:
    """Whether `step` is the owner's OK line of a held card that the card's own write is clearing: it holds no close up."""
    if not in_card_write() or not isinstance(meta.get(MARK), dict):
        return False
    asked = one_line(str(meta.get("ask") or "").split("\n")[0])
    return bool(asked) and asked in " ".join(step.split())


def end(item: dict[str, Any], ok: bool) -> bool:
    """Take the hold off `item` as the owner ruled: the prior question and move come back; Reject puts an edit back and closes a new item. → whether the item was new."""
    meta = dict(meta_of(item))
    rec = meta.pop(MARK)
    for k in (*_PRIOR, "step", "step_lines"):
        meta.pop(k, None)
    meta.update(rec.get("prior") or {})
    if ok:
        meta.update(rec.get("moved") or {})
    if not ok and not rec.get("new"):
        was = rec.get("was") or {}
        item["subject"], item["description"], item["status"] = was.get("subject"), was.get("description"), was.get("status") or item.get("status")
        for k in _WAS:
            meta.pop(k, None)
        meta.update({k: was[k] for k in _WAS if k in was})
    item["metadata"] = meta
    if not ok and rec.get("new"):
        item["status"] = "completed"
        meta.update(outcome="dropped", reason="rejected on the card", needs=[])
        meta.pop("ask", None)
        meta.pop("options", None)
        meta.pop("next", None)
    return bool(rec.get("new"))
