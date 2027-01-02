"""asks.py: the ask line of a needs=decision item, as the write path keeps it.

The ask is the one line the owner reads on his move (metadata.ask). This module is the I/O half of what the server does with it: the shape gate (`_gate_ask`), the form of the line in `next` for a client whose tool has no
ask parameter (`_ASK_IN_NEXT`, `_next_put`, `_lift_ask`), the nag for an item that needs a decision and has no valid ask (`_ask_owed`), and the leaves of a wrong or moot ask (the pure half is model/ask_leaves.py): the
record of who wrote the ask and when (`_ask_stamp`, a `writes.save` step), the ask that stands now (`_ask_stands`), the lookup of the board item an ask waits on (`_ask_lookup`), the sessions whose word about the ask counts
(`_ask_authors`), the take-off of an ask its author calls wrong (`_ask_leave`) and the tail an update adds for the ask on its item (`_ask_after_write`).

A service module: it reads the store and writes an item only through `writes.save`, under the item lock. The page's parser of an ask line, the board's words for a time and its time zone, and the debounced publish are the
surface's, reached through service/save_hooks.py; the hand-over after his decision is service/answer_handover.py's. A suite that replaces one of these sets it on this module (and `time` here, since this module reads its own).

Imports point down only: this module imports the domain, core and the services beside it, never web/ and never audit/."""
from __future__ import annotations

import re
import datetime as dt
import sys
import time
from typing import Any

from fastmcp.exceptions import ToolError

from stackshot.core import config as _cfg
from stackshot.model import canvas_field as _cf
from stackshot.fleet import sessions_registry as _sr
from stackshot.github import ghsync as _gh
from stackshot.model import ask_leaves as _askl
from stackshot.model import decision_gates as _dg
from stackshot.model import draft as _draft
from stackshot.model import holders as _holders
from stackshot.model import member_gates as _mgates
from stackshot.model import model as _model
from stackshot.model import nextlines as _nl
from stackshot.model import timeline as _timeline
from stackshot.core import members as _members
from stackshot.model.bullet_text import _clip_line
from stackshot.model.ids import _item_url, _norm_id
from stackshot.model import work as _work
from stackshot.model.needs import _canon_needs, _needs_kinds, _needs_of, _needs_sessions, _needs_store
from stackshot.waits import handoff as _ho
from stackshot.projects import pages as _pages
from stackshot.service import answer_handover as _handover
from stackshot.service import handoff as _handoff
from stackshot.service import item_read as _item_read
from stackshot.service import store as _svcstore
from stackshot.service import telling as _telling
from stackshot.service import vm_held as _vm
from stackshot.service import writes as _writes
from stackshot.service.save_hooks import hooks as _hooks
from stackshot.waits import stall as _stall
from stackshot.waits import watchers as _watch
from stackshot.core.text import one_line
from stackshot.model.item import is_completed, is_open, meta_of



# ----------------------------------------------------------------------------- the ask line


_ASK_LABELS = ("Decide", "Recommend", "Stakes", "By")
_ASK_EXAMPLE = "Decide: ship the thing now · Recommend: yes · Stakes: a week of delay · By: no date"
_ASK_BREAKS = "\r\n\v\f\x85\u2028\u2029"
_ASK_LINK_TARGET = re.compile(r"\]\(((?:[^()\s\]]|\([^()\s\]]*\))*+)\)")      # a markdown link's address, one level of parentheses in it; linear, as a scan from one `](` stops before the next
_ASK_SEP_TAIL = " |;/,-\u2013\u2014\u00b7\u2022"           # what a writer puts between two parts in place of " · " (the text is flattened first, so a space is the only white space): stripped off the end of a part with str.rstrip, never a regex, whose cost grows with the square of a long run of it


def _ask_weight(flat: str, hits: dict[str, int]) -> str:
    """Where the characters of a too long ask are, to say what to cut: those its links' addresses take (an ask counts them, a description does not), and each part's share when all four are there in order (`hits`: where each label starts). Counts only, never the text."""
    linked = sum(len(m.group(1)) for m in _ASK_LINK_TARGET.finditer(flat))
    out = f" (every character of an ask counts, a link's address too: {linked} of them are link addresses)" if linked else ""
    if hits:
        bounds = [*hits.values(), len(flat)]
        out += "; its parts run " + ", ".join(f"{lb} {e - b}" for lb, b, e in zip(hits, bounds, bounds[1:])) + " characters, labels and separators included"
        if bounds[0]:
            out += f', and {bounds[0]} come before "{next(iter(hits))}:"'
    return out


def _ask_fault(ask: str) -> tuple[str, str]:
    """Why an ask is not in the form (the first test of model/ask_shape.parse_ask it fails, in plain words) and the ask the writer can send instead → (why, the ask): the writer's own parts joined as the form
    wants them when all four are there in order, within the length and not empty, else a valid ask to copy the shape from."""
    mx = int(_hooks().ask_max())
    t = str(ask or "")
    flat = one_line(t)
    hits = {lb: m.start() for lb in _ASK_LABELS if (m := re.search(rf"(?<![\w])({lb}):", flat))}
    in_order = len(hits) == 4 and list(hits.values()) == sorted(hits.values())
    parts: list[str] = []
    if in_order and len(flat) <= mx:      # the parts are built only when the ask, its white space collapsed, fits the limit (the form a refusal for its raw length or a line break shows): a longer text is refused for its length and shows no parts, so the work never outgrows the limit
        bounds = [*hits.values(), len(flat)]
        parts = [flat[b + len(lb) + 1:e].rstrip(_ASK_SEP_TAIL).strip() for lb, b, e in zip(_ASK_LABELS, bounds, bounds[1:])]
    fixed = " · ".join(f"{lb}: {x}" for lb, x in zip(_ASK_LABELS, parts)) if parts and all(parts) else ""
    if any(c in t for c in _ASK_BREAKS):
        why = "it holds a line break, and an ask is one line"
    elif len(t.strip()) > mx:
        why = f"it is {len(t.strip())} characters, and the limit is {mx}: cut {len(t.strip()) - mx} or more" + _ask_weight(flat, hits if in_order else {})
    elif missing := [lb for lb in _ASK_LABELS if lb not in hits]:
        why = f"the part {missing[0]} is missing" + (f" (and {', '.join(missing[1:])})" if len(missing) > 1 else "")
    elif not in_order:
        why = f"the parts are not in the order {', '.join(_ASK_LABELS)}"
    elif not all(parts):
        why = f"the part {_ASK_LABELS[parts.index('')]} is empty"
    else:
        before = [flat[:e].rstrip()[-1:] for e in list(hits.values())[1:]]          # the character right before each part after the first
        sep = next((c for c in before if c and c in "|;/,-\u2013\u2014\u2022"), "")
        why = f"the parts are joined by \u201c{sep}\u201d and the separator is \u201c · \u201d (a space, a middle dot, a space)" if sep else "the parts are not joined by \u201c · \u201d (a space, a middle dot, a space)"
    if fixed and len(fixed) <= mx and _hooks().parse_ask(fixed) is not None:
        return why, fixed
    return why, _ASK_EXAMPLE


def _gate_ask(ask: str, links: bool = True) -> str:
    """An ask as given → its stored form; the shape refusal whatever the stage. The refusal names the test the ask failed and shows an ask that passes it: the writer's own parts in the form when they are all there, else an example.
    A link to a page the instance lists as too long to decide from is refused first ([ask] refuse_link_prefixes): the shape refusal would hand the link back in the corrected ask.
    `links` False (a script's question, the cold call's ask: a script cannot make a decision page) skips that refusal."""
    bad = _cf.link_faults(ask=ask)      # a link to a canvas is the `canvas` field's, never the ask's text: refused first, so the shape refusal never hands the link back
    if bad:
        raise ToolError(bad[0])
    if links:
        _dg._gate_ask_links(ask)
    if _hooks().parse_ask(ask) is None:
        why, fixed = _ask_fault(ask)
        mine = fixed != _ASK_EXAMPLE
        raise ToolError(f'Refused: ask must read "{_hooks().ask_form()}" in one line of at most {_hooks().ask_max()} characters. This ask fails because {why}. By names a real date from outside (a meeting, a deadline someone else set), never a buffer you made up; with none, write "By: no date". '
                        f"{'Your ask in the form, to send again' if mine else 'An ask that passes, to copy the shape from'}:\n{fixed}")
    return ask.strip()


_ASK_IN_NEXT = "A client whose tool has no ask parameter writes the line as the first line of next instead."


def _next_put(meta: dict[str, Any], text: str, writer: str, keeper: str, **kw: Any) -> list[tuple[str, str]]:
    """nextlines.write for the tools: a next text that cannot sit beside other writers' lines is a refusal. → the lines of the text that another session's open line already reads (left out, not added twice)."""
    try:
        return _nl.write(meta, text, writer, keeper, _handoff.ho_same, **kw)
    except _nl.NextFormError as e:
        raise ToolError(f"Refused: {e}")


def _lift_ask(meta: dict[str, Any], refresh: bool = False, writer: str | None = None, keeper: str = "") -> str:
    """A client whose cached tool schema has no `ask` (a claude.ai chat or Cowork session started before that deploy
    keeps its tool list, and cannot refresh it) writes the ask line as the first line of `next`, the form the daily audit
    already counts (seen on one item). On an item that needs a decision and carries no
    valid ask, that line becomes the ask and leaves `next`, so [ask] refuse_after does not lock such a client out of its own
    items. `refresh` (the call passed `next` itself; after one item's owner could not refresh a
    stale ask): an ask-shaped first line also replaces a valid ask it differs from, and leaves `next` when it repeats it. The
    caller calls it only when its call passed no ask. Next is kept by writer: with `writer` the line looked at is the writer's own first line, never another
    session's, and the indented lines under the ask line leave next with it. → the reply's note, or ""."""
    if "decision" not in _needs_kinds(meta):
        return ""
    had = str(meta.get("ask") or "").strip()
    valid = _hooks().parse_ask(had) is not None or bool(_watch.asked_of(meta))
    if valid and not refresh:
        return ""
    line = _nl.lift_first(meta, lambda ln: _hooks().parse_ask(ln) is not None, writer, keeper, _handoff.ho_same)
    if not line:
        return ""
    meta["ask"] = line
    if line != had:
        meta.pop("ask_rows", None)
    if valid and line == had:
        return "\n(note: the first line of next repeated the ask line, so it was taken out of next.)"
    if valid:
        return "\n(note: this call passed no ask, so the first line of next, which has the ask's form, replaced the ask line.)"
    return "\n(note: this call passed no ask, so the first line of next, which has the ask's form, was taken as the ask line.)"


def _ask_owed(meta: dict[str, Any]) -> str:
    """A needs=decision item without a valid ask line: before [ask] refuse_after (or with none set) → the nag line for the
    reply; from that date → ToolError. "" when the item has no needs=decision or carries a valid ask."""
    if "decision" not in _needs_kinds(meta) or _hooks().parse_ask(str(meta.get("ask") or "")) is not None or _watch.asked_of(meta):     # a watcher's ask is its own fixed form, while it is up
        return ""
    after = _cfg.ask_refuse_after()
    if after and _pages.zone_now().date() >= dt.date.fromisoformat(after):
        raise ToolError(f'Refused: a needs=decision item needs an ask line: ask="{_hooks().ask_form()}" (≤ {_hooks().ask_max()} chars). By names a real date from outside, never a buffer you made up; with none, write "By: no date". {_ASK_IN_NEXT}')
    return (f'\n[ask] a needs=decision item carries an ask line: ask="{_hooks().ask_form()}" (≤ {_hooks().ask_max()} chars'
            + (f"; refused from {_hooks().when_words(dt.date.fromisoformat(after))}" if after else "") + ")\n[ask] " + _ASK_IN_NEXT)

# ----------------------------------------------------------------------------- an ask that is wrong or moot leaves the owner's move (ask_leaves.py)
# The server may take off his move what its author calls wrong, in one plain sentence, and apply what he said. It only removes from his move or applies his word: it never writes an ask,
# closes an item or answers for him, and it acts on the author's own plain sentence, nothing else a session writes. Everything it does is a line in History and in the reply. A board item the
# ask waits on being dropped removes nothing: the author's next write to the item carries a line saying so (_ask_after_write).
def _ask_stamp(item: dict[str, Any], before: dict[str, Any] | None, writer: str) -> None:
    """`writes.save`'s step: keep who wrote the ask and when (metadata.ask_rec). A failure here never fails a write."""
    meta = item.get("metadata")
    if not isinstance(meta, dict):
        return
    try:
        was = (before or {}).get("metadata")
        was = was if isinstance(was, dict) else None
        who = (_sr._session_label(writer) or writer) if writer and _askl.changed(meta, was) else ""      # the label may read every machine's sessions.json: only a save that changes the ask needs it
        _askl.stamp(meta, was, who, time.time())
    except Exception as e:  # noqa: BLE001
        print(f"ask: {item.get('id')} record not stamped: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)


def _ask_stands(item: dict[str, Any]) -> str:
    """The ask that stands on the owner's move now ("" when none): the open item's ask line with a decision in needs, never a watcher's own ask."""
    if not is_open(item):
        return ""
    meta = meta_of(item)
    return _askl.standing(meta, _needs_kinds(meta), bool(_watch.asked_of(meta)))


def _ask_lookup(ref: str) -> "tuple[str, str, float, str] | None":
    """(status, outcome, when it was last changed: the close time of a closed item, how it ended in words) of the item a number ("12", from the ask's text) or a store id names; None when it cannot be
    read. An item closed as superseded continues in its replacement: it is followed through the chain to its end and the end's state is returned, so only a chain that ends in a dropped item reads as
    dropped; a replacement that is open or done is where the question went on, and the ask stands."""
    try:
        gid = _norm_id(f"board#{ref}") if ref.isdigit() else _norm_id(ref)
        it = _svcstore._load(gid)
    except Exception:  # noqa: BLE001
        return None
    chain, seen = [], {gid}
    while is_completed(it) and (meta_of(it)).get("outcome") == "superseded":
        nxt = str((meta_of(it)).get("superseded_by") or "")
        if not nxt:
            return None
        try:
            nxt = _norm_id(nxt)
            if nxt in seen:
                return None
            seen.add(nxt)
            chain.append(nxt)
            it = _svcstore._load(nxt)
        except Exception:  # noqa: BLE001
            return None
    try:
        closed = float(it.get("state_updated") or it.get("updated") or 0)
    except (TypeError, ValueError):
        closed = 0.0
    outcome = str((meta_of(it)).get("outcome") or "")
    how = f"superseded by {_gh.shown(chain[0])}, and the replacement chain ended in {_gh.shown(chain[-1])}, which was {outcome}" if chain else outcome
    return str(it.get("status") or ""), outcome, closed, how


def _ask_when(ts: float) -> str:
    return _hooks().when_words(dt.datetime.fromtimestamp(ts, _hooks().zone()))


def _ask_authors(item: dict[str, Any]) -> "list[str]":
    """The sessions whose own word about the ask counts: the author the record names, else (an ask stored before the record) the session that moves the item and the one that created it."""
    meta = meta_of(item)
    by = str(_askl.rec_of(meta).get("by") or "")
    if by:
        return [by]
    return [x for x in (_telling.holder(item), str(meta.get("owner") or "")) if x and not _members.is_member(x)]


def _ask_withdraw(gid: str, agent: str, said: str) -> str:
    """The write of a VM-held key that takes its own unanswered question down (service/vm_held.py `_withdrawal` has judged it, under the item lock the caller still holds): the question and the decision need go,
    every other part of the item stays, `agent` keeps it, and `said` (the call's `happened`, checked by the caller) goes on the timeline."""
    out = _ask_leave(gid, said, sender=agent, withdrawn=said)
    if not out:
        raise ToolError(f"Refused: {_gh.shown(gid)} has no open question to take down.")
    return out


def _drop_question(meta: dict[str, Any]) -> None:
    """Take the stored question off `meta`: the ask, its options and the reference links that stood beside it (the draft and the canvas are the item's and stay)."""
    meta.pop("ask", None); meta.pop("options", None); meta.pop("links", None); meta.pop("ask_rows", None)


def _decision_left(item_was: dict[str, Any], item: dict[str, Any], meta: dict[str, Any], asking: bool, dropping: bool) -> str:
    """For an update that takes `decision` out of the needs of an open item with a stored ask and writes no question (`asking`): when the call itself drops or wipes steps (`dropping`) the question goes
    with it, else it stays stored, hidden, so needs=decision can put it back. A write that leaves the item waiting or in his your-call state, and a watcher's or consent ask, are left alone. → the reply note."""
    was = meta_of(item_was)
    if asking or not is_open(item) or "decision" not in _needs_kinds(was) or not was.get("ask") or meta.get("ask") != was.get("ask") or "decision" in _needs_kinds(meta):
        return ""
    if meta.get("state") == "your-call" or _watch.asked_of(meta) or meta.get("consent") or _item_read._model_of({**item, "metadata": meta}).state == _model.WAITING:
        return ""
    if not dropping:
        return "\n(note: the question stays stored, hidden, so needs=decision can put it back; if it is withdrawn, pass clear_ask=true, or an agent key held in a VM cannot update this item)"
    _drop_question(meta)
    return "\n(note: the decision left needs and this call drops steps, so its ask and options are removed too; write a new ask to ask again)"


def _ask_leave(gid: str, why: str, sender: str = "", expect: str = "", moved: str = "", withdrawn: str = "") -> str:
    """Take the standing ask off the owner's move: the ask, its options and his stored your-call go, `decision` leaves needs, the item goes back to its author (a live session; else as any answered
    decision's hand-over leaves it), one History line says what and why, and metadata.ask_left keeps the ask and its options so that his late answer is kept as a comment (_answer). Only its
    author's own plain sentence (`why`) calls for it; `expect` = the ask the caller saw, so a write that changed it meanwhile leaves it alone. The server's own save: it
    answers nothing for him, writes no ask and closes nothing. `moved` (in place of the author's word) says why the server did it on its own, what changed under the standing ask or who took the item
    over (`_ask_take_down`); it only words the History line, the notice and the reply. `withdrawn` (`_ask_withdraw`: the sentence of the agent `sender`, whose own question it is) takes off the question alone:
    the options, the draft and the links stay, `sender` keeps the item unless it waits, and the sentence goes on the timeline. → the reply line ("" when nothing was taken off)."""
    with _writes.ITEM_LOCK:
        try:
            item = _svcstore._load(gid)
        except ToolError:
            return ""
        meta = item.get("metadata")
        ask = _ask_stands(item)
        if not isinstance(meta, dict) or not ask or (expect and ask != expect):
            return ""
        now = time.time()
        rec = _askl.rec_of(meta)
        authors = _ask_authors(item)
        asked = _mgates.asked_member(meta)      # whose move the ask is on, read before the take-off removes the ask
        back = "" if withdrawn else next((a for a in ([sender.strip()] if sender.strip() else []) + authors if a and not _members.is_member(a)), "")
        shown_opts = _hooks().options_of(item)
        offered = _draft.of(item) and (_draft._offer(meta) or not _draft.owner_steps(item))      # did this ask offer the item's draft (the test draft.settle makes for his pick), read before the take-off changes what is open
        if withdrawn:
            meta.pop("ask", None)      # the options and links stay on the item
        else:
            _drop_question(meta)
        meta.pop("idle", None)
        _holders._state_end(meta, "your-call")
        _needs_store(meta, _canon_needs([x for x in _needs_of(meta) if x.lower() != "decision"]))
        if back and _handover._then_live(back, meta):
            meta["then"] = back      # the author takes the item back; read below, so the hand-over sees the `then` set here and not the one stored before
        mover_in, then_in = _model.norm_who(meta.get("mover")), _model.norm_who(meta.get("then"))      # after the line above: _decision_hand_over reads the then that stands now
        meta[_askl.LEFT] = {"at": now, "ask": ask, "how": "moved" if moved else "word", "why": why[:200], "by": str(rec.get("by") or ""), **({"options": shown_opts} if shown_opts else {}), **({"draft": _draft.normalize(_draft.kept(item))} if offered else {})}
        waiting = _item_read._model_of({**item, "gid": gid, "metadata": meta}).state == _model.WAITING
        _handover._decision_hand_over(meta, mover_in, then_in, parked=False, waiting=waiting, now=now)
        if withdrawn:
            meta[_vm.WITHDRAWN] = {"at": now, "by": sender}      # until someone outside the VM acts on the question, no VM key closes the item or empties what stood with it (service/vm_held.py)
            if not waiting:      # it stays with the agent that asked, whatever the registry knows of that session
                meta["mover"] = sender
                meta.pop("then", None)
            _stall.note(meta, now, f"question withdrawn by {sender}: \"{_clip_line(ask, 90)}\"")
            _timeline.add(meta, withdrawn, sender, now)
        else:
            _stall.note(meta, now, f"ask taken off {asked}'s move by the server ({moved or 'its author said so: ' + _clip_line(why, 110)}): \"{_clip_line(ask, 90)}\"")
        item["metadata"] = meta
        item["updated"] = item["state_updated"] = item["confirmed"] = now
        _writes.save(gid, item, note="question withdrawn by its agent" if withdrawn else "ask taken off his move")
    _hooks().publish()
    item["gid"] = gid
    to = _telling.holder(item)
    line = (f"[stackshot] the ask on {_gh.shown(gid)} was taken off {asked}'s move ({moved or 'its author said it is wrong: ' + _clip_line(why, 140)}). "
            f"The item is back with {_sr._session_label(to) if to else 'its default mover'}. If he answers it late, his answer is kept as a comment → {_item_url(gid) or _telling.notice_link(gid)}")
    if withdrawn:      # its own agent did it, and holds the item: nobody to tell
        print(f"ask: {gid} question withdrawn by its agent", file=sys.stderr, flush=True)
        return (f"updated {_gh.shown(gid)}.\n(your question is off {asked}'s move. The item stays open; its options, draft and links stay on it, and History says what you did. Until a session outside the VM or the member acts on the question, you cannot close the item or empty those parts. An answer sent after this is kept as a comment.)")
    if to and not (sender.strip() and _handoff.ho_same(to, sender)):
        try:
            _telling.tell_woken(gid, _hooks().session_id(to), line, tag="ask")
        except Exception as e:  # noqa: BLE001  — the ask is off his move; a notice that fails is a stderr line
            print(f"ask: {gid} mover not told: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    print(f"ask: {gid} taken off the owner's move ({'by the server' if moved else 'its author' + chr(39) + 's word'}): {why}", file=sys.stderr, flush=True)
    if moved:
        return (f"\n(the server took the ask off {asked}'s move: {moved}, so the question he would answer is not the one asked. "
                f"The item is back with {_sr._session_label(to) if to else 'its default mover'}; History says so. To put it on his move again, write the ask (and its options) in one call.)")
    return (f"\n(the server took the ask off {asked}'s move: you said it is wrong, \"{_clip_line(why, 110)}\". "
            f"The item is back with {_sr._session_label(to) if to else 'its default mover'}; History says so. His late answer, if one comes, is kept as a comment.)")


def _in_progress(work: Any) -> bool:
    """Does the call's `work` parameter mark a step in progress (a status line with that state, not a removal)?"""
    if work is None or work == "" or work == {}:
        return False
    try:
        spec = _work.parse(work)
    except ValueError:
        return False
    return spec.get("state") == "in progress" and not spec.get("remove")


def _names_session(item: dict[str, Any], who: str) -> bool:
    """Is `who` a session the item names to move it: its mover or `then`, a session in its needs, or the one a hand-off record names?"""
    meta = meta_of(item)
    rec = _ho.record_of(item) or {}
    named = [meta.get("mover"), meta.get("then"), rec.get("to"), rec.get("to_id"), *_needs_sessions(meta)]
    return any(_handoff.ho_same(who, str(n)) for n in named if n and not _members.is_member(str(n)))


def _ask_moved(pre: "dict[str, Any]", item: dict[str, Any], now_ask: str, who: str, ask: str, work: Any) -> "tuple[str, bool]":
    """(why the question under the standing ask is no longer the one asked, whether the call wrote a fresh ask beside it) for a write on an item that was on the owner's move. The reasons: the write changed the
    ask, the options or the draft, or a session the item names took it over and marked its step in progress. "" when none holds, or when the item was not on his move before this write. A fresh ask is an `ask` the
    call passed: with a text that differs from the one that stood, or beside a changed draft, options or links (the same words asked again for the new ones). It puts the question back on his move, so the caller keeps the item there (`_ask_after_write`)."""
    if not pre.get("ask"):
        return "", False
    meta = meta_of(item)
    norm = lambda t: one_line(t)      # noqa: E731
    asked = norm(now_ask) != norm(pre.get("ask"))
    parts = (["ask"] if asked else []) + _askl.moves_ask(meta, pre.get("meta") or {})
    fresh = bool(ask.strip()) and (asked or bool(parts))      # an ask passed beside a changed draft, options or links is the question asked again for them, its words the same or not
    if parts:
        return "this write changed its " + ", ".join(parts), fresh
    if who and not _members.is_member(who) and _in_progress(work) and _names_session(item, who):
        return f"{_sr._session_label(who) or who} took the item over and marked it in progress", fresh
    return "", False


def _ask_redate(gid: str) -> None:
    """The same ask written again beside a changed draft, options or links is a new asking: the record's time moves to the change, so the stale-page audit (`ask_leaves.stale_fields`) finds the question as the page shows it."""
    with _writes.ITEM_LOCK:
        item = _svcstore._load(gid)
        meta = item.get("metadata")
        late = _askl.stale_fields(meta) if isinstance(meta, dict) else None
        if late:
            meta[_askl.REC]["at"] = late[1]
            _writes.save(gid, item, note="ask asked again")


def _ask_after_write(pre: "dict[str, Any]", sender: str, ask: str, clear_ask: bool, texts: "list[str]", work: Any = None) -> str:
    """An update's tail for the ask on its item (the reply's extra lines). Three things, in this order:
      a write that sets an ask → the ask-time check: his comments and notes since the item's last ask are shown, so one that already answers the ask is seen at the write;
      a write by the ask's author whose ENTIRE new text (every text parameter of the call, _ASK_TEXT_PARAMS in web/tools/update.py; a line the item already held whole is not new) is one plain sentence, "the ask is wrong|moot|stale|...", the closed shape of
        ask_leaves.author_says_wrong → the server takes the ask off his move (_ask_leave);
      a write by the session that wrote the ask, moves the item or created it, while the ask still stands → the one-line reminder to withdraw it if it is wrong or moot, with his notes since the ask; for the
        ask's author it also says which board item the ask waits on was dropped after the ask was written (ask_leaves.dropped_deps), the only thing the server does about a dropped dependency.
    Before those, a write on an item that stood on his move takes it off in the same call (`_ask_leave`, the one path the author's word uses) when it changed the ask, the options or the draft, or when a session the
    item names took it over and marked its step in progress (`work`), unless the call itself wrote a fresh ask (`_ask_moved`); the reply says which.
    A write that clears the ask, or leaves none, adds nothing. Never fails the write: the update is saved."""
    gid = pre.get("gid") if pre else ""
    if not gid:
        return ""
    try:
        with _writes.ITEM_LOCK:
            item = _svcstore._load(gid)
        now_ask = _ask_stands(item)
        meta = meta_of(item)
        if not now_ask or clear_ask:
            return ""
        who = sender.strip()      # a write with no sender is nobody's own word: it takes no ask off his move and gets no reminder
        shared = _mgates.many()
        asked = _mgates.asked_member(meta) if shared else _members.first_name()      # whom the ask is asked of: only their notes may answer it
        moved, fresh = _ask_moved(pre, item, now_ask, who, ask, work)      # the question under a standing ask changed, or a session took the item over: it leaves his move in this call unless the call asks again
        if moved and not fresh:
            out = _ask_leave(gid, moved, sender=who, expect=now_ask, moved=moved)
            if out:
                return out
        if ask.strip():
            if moved and fresh:
                _ask_redate(gid)
            kept = f"\n(the ask stays on {asked}'s move: {moved}, and this call wrote a fresh ask with it)" if moved and fresh and moved != "this write changed its ask" else ""
            notes = _askl.notes_since(meta, float(pre.get("look") or 0), asked)
            return kept + (_askl.check_line(asked, _askl.notes_line(notes, _clip_line, _ask_when)) if notes else "")
        authors = _ask_authors(item)
        mine = bool(who) and any(_handoff.ho_same(who, a) for a in authors)
        if _cfg.ask_leaves_on():
            word = _askl.author_says_wrong(_askl.new_lines(texts, str(pre.get("old") or ""))) if mine and pre.get("ask") == now_ask else ""
            if word:
                out = _ask_leave(gid, word, sender=who, expect=now_ask)
                if out:
                    return out
        if mine or (who and _handoff.ho_same(who, _telling.holder(item))) or (who and _handoff.ho_same(who, str(meta.get("owner") or ""))):
            since = float(_askl.rec_of(meta).get("at") or pre.get("look") or 0)
            at = _askl.rec_of(meta).get("at")      # an ask with no record has no time to compare a drop with: nothing is said of its dependencies
            dropped = _askl.dropped_line(_askl.dropped_deps(now_ask, _ask_lookup, float(at)), _ask_when) if mine and at else ""
            return _askl.reminder(_gh.shown(gid), asked, _askl.notes_line(_askl.notes_since(meta, since, asked), _clip_line, _ask_when), dropped,
                                  **({"notes_head": f"{asked}'s notes since the ask"} if shared else {}))
    except Exception as e:  # noqa: BLE001  — the update is saved and published; the ask's lines are a stderr line when they fail
        print(f"ask: {gid} tail not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return ""
