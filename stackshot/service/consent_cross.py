"""consent_cross.py: the verdict-only crossing of the personal-source consent (model/consent.py). A member who checks a personal source by hand (consent state B) tells the shared item the result
through one call, `POST /client/consent-verdict`; this module is what that call does.

The body is a closed set of fields and nothing else is read:

    item      the shared item
    consent   the consent's id: the item the record names (`metadata.consent.item`), so a record copied or moved to another item does not carry over
    verdict   flag (the wait this consent stands for has arrived) | notice (one timeline line: a verdict arrived, no wait is marked)
    summary   optional, one short line; taken only when the member ticked it for this request (`may_cross` summary)
    sender    who tells: the member, or a session in that member's `[[members]] agents`

Refused: a field outside the five, a summary the member did not tick, a consent that is not on that item, names another item or is not active (state B; none, asked, declined and stopped are not),
a sender who is not the consent's member or one of that member's agents, and a sender that is not a session the fleet registry holds on the machine the token stands for. A flag marks the item's personal-source wait as arrived the way an anchor's notice does (service/watching.py watch_fire /
watch_mark); a notice writes one line on the item's timeline (model/timeline.py). Nothing written holds source text: the lines are made of the record's own fields, the sender's label and the ticked summary.
"""
from __future__ import annotations

import sys
import time
from typing import Any, Callable

from fastmcp.exceptions import ToolError

from stackshot.anchors import anchors as _anc
from stackshot.core import members as _members
from stackshot.github import ghsync as _gh
from stackshot.model import consent as _consent
from stackshot.model import timeline as _timeline
from stackshot.model.ids import _norm_id
from stackshot.service import recycle as _recycle
from stackshot.service import watching as _watching
from stackshot.service import writes as _writes
from stackshot.service.store import _load_open
from stackshot.waits import wait_list as _wl
from stackshot.waits import watchers as _watch
from stackshot.model.item import meta_of

FIELDS = ("item", "consent", "verdict", "summary", "sender")
VERDICTS = ("flag", "notice")
ACTIVE = ("A", "B")              # the states that let a verdict cross: the member's personal board watches (A) or the member checks by hand (B)
SUMMARY_MAX = 400
SENDER_MAX = 80
SHAPE = ("body = {item, consent (the item id the consent names), verdict (flag | notice), summary (optional, one line of at most "
         f"{SUMMARY_MAX} characters, only when the member ticked it), sender (the member, or a session in the member's agents)}}, and no other field")


def _text(v: Any, name: str, cap: int) -> tuple[str, str]:
    if not isinstance(v, str) or not v.strip():
        return "", f"{name} is a line of text. {SHAPE}"
    one = v.strip()
    if "\n" in one or "\r" in one or len(one) > cap or any(ord(c) < 32 or ord(c) == 127 for c in one):
        return "", f"{name} is one line of at most {cap} characters. {SHAPE}"
    return one, ""


def _is_member(sender: str, member: str) -> bool:
    """Is `sender` the consent's member (by name or alias) or a session in that member's agents?"""
    p = _members.person_of(sender) or _members.agent_member(sender)
    return p is not None and p.name == member


def _id(v: Any) -> str:
    """An id as the store writes it, "" when it is no id."""
    try:
        return _norm_id(str(v))
    except ToolError:
        return ""


def _refused(why: str, status: int = 400) -> tuple[int, dict[str, Any]]:
    return status, {"error": "Refused: " + why}


def _flag(gid: str, it: dict[str, Any], what: str) -> tuple[bool, str]:
    """Mark the item's personal-source wait arrived, under the item lock. → (done, why not)."""
    meta = meta_of(it)
    own = lambda a: _anc.reads_own_account(_watching.anchor_key(str(a)))      # noqa: E731
    out: dict[str, list[tuple[str, dict[str, Any], str]]] = {}
    if _watch.paused():
        return False, "the board is paused; tell the item again after the pause"
    if not _watch.watches(it):
        return False, "the item does not wait on that source (nothing to mark)"
    kind = _watch.stored_kind(meta)
    if kind == "anchor" and own(meta.get("wait_anchor") or ""):
        fired = _watching.watch_fire(gid, "anchor", time.time(), out, {"what": what})
    elif kind == _wl.LIST and any(own(_wl.lines(meta)[i]["anchor"]) for i in _wl.lines_by_kind(meta, "anchor")):
        pick = lambda m: [i for i in _wl.lines_by_kind(m, "anchor") if own(_wl.lines(m)[i]["anchor"])]      # noqa: E731
        fired = _watching.watch_mark(gid, "anchor", time.time(), out, pick, what)
    else:
        return False, "the item does not wait on that source (nothing to mark)"
    for sid, rows in out.items():
        _watching.watch_tell(sid, rows)
    return fired, ("" if fired else "the wait did not turn (it already arrived, or it waits on more)")


def cross(machine: str, body: dict[str, Any], words: Callable[..., str]) -> tuple[int, dict[str, Any]]:
    """One verdict → (status, JSON): 200 {item, verdict, result}; 400 a refusal ({error}); 409 the item cannot take it now. `machine` is the token's: the sender must be a session the fleet registry holds on that machine
    (`words` gives the refusal's text from the string table, as the route has it)."""
    extra = [k for k in body if k not in FIELDS]
    if extra:
        return _refused(f"{', '.join(sorted(map(str, extra)))} is not a field this call takes: only a verdict and, when the member ticked it, a short summary cross. {SHAPE}")
    gid_raw, why = _text(body.get("item"), "item", 80)
    if why:
        return _refused(why)
    cid, why = _text(body.get("consent"), "consent", _consent.FIELD_MAX)
    if why:
        return _refused(why)
    sender, why = _text(body.get("sender"), "sender", SENDER_MAX)
    if why:
        return _refused(why)
    verdict = body.get("verdict")
    if verdict not in VERDICTS:
        return _refused(f"verdict is one of {' | '.join(VERDICTS)}. {SHAPE}")
    summary = ""
    if "summary" in body and body["summary"] is not None:
        summary, why = _text(body["summary"], "summary", SUMMARY_MAX)
        if why:
            return _refused(why)
    gid = _id(gid_raw)
    if not gid:
        return _refused(f"{gid_raw} is not an item id", 404)
    with _writes.ITEM_LOCK:
        try:
            it = _load_open(gid)
        except ToolError:
            it = None
        if it is None:
            return _refused(f"{gid_raw} is not an open item", 404)
        meta = meta_of(it)
        c = _consent.of(meta)
        if c is None or _id(c["item"]) != gid or _id(cid) != gid:
            print(f"consent: {gid}: a verdict named consent {cid[:40]!r}, which is not on this item: refused", file=sys.stderr, flush=True)
            return _refused("no such consent on this item: the id must be the one the item's own consent record names")
        if c["state"] not in ACTIVE:
            return _refused(f"the consent is {c['state']}, not given: a verdict crosses only while the member's personal board watches or the member checks by hand (state A or B)")
        if not _is_member(sender, c["member"]):
            print(f"consent: {gid}: {sender!r} is not {c['member']} or one of their agents: refused", file=sys.stderr, flush=True)
            return _refused(f"only {c['member']} or a session in their agents tells the item what their own check found")
        if not _recycle.registered_on(sender, machine):
            print(f"consent: {gid}: {sender!r} is not a session registered on the calling machine: refused", file=sys.stderr, flush=True)
            return _refused(words("consent.cross.sender_machine", sender=sender))
        if summary and c["may_cross"] != "summary":
            return _refused("a summary crosses only when the member ticked it for this request: send the verdict alone")
        said = f"{c['member']}'s own check of {c['source']}: a verdict arrived" + (f" ({summary})" if summary else "")
        if verdict == "flag":
            done, why = _flag(gid, it, said)
            if not done:
                return _refused(why, 409)
            result = f"marked: {said}"
        else:
            line = said if len(said) <= _timeline.MAX else said[:_timeline.MAX - 1].rstrip() + "…"
            m2 = dict(meta)
            _timeline.add(m2, line, sender, time.time())
            it["metadata"] = m2
            _writes.save(gid, it, note=f"consent: {line}")
            result = f"noted: {line}"
        print(f"consent: {gid}: {verdict} from {c['member']}'s own check", file=sys.stderr, flush=True)
    return 200, {"item": _gh.shown(gid), "verdict": verdict, "result": result}
