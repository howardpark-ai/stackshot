"""consent_ask.py: which shared items ask a member for consent (`would_ask`, a pure reader) and the step that asks (`settle`, on every save of an item, with `[consent] enforce_from` set).

A shared board never reads a person's own account, so an item that waits on one (a mail thread, a Drive file, a Slack direct message) can only be told by the member's own personal board, with the
member's consent (model/consent.py). `[consent] enforce_from = "YYYY-MM-DD"` names the first day an item is held to that: `would_ask` lists the open items of a shared board that were created on
or after that day, wait on a personal-source anchor and carry no consent record. With the key unset (or not a date) it lists none, so nothing changes until the board's owner sets it. An item with
no `created` stamp (one made before the stamp existed) is older than any date and is never listed. A personal board lists none: its owner's agents read their own accounts.
"""
from __future__ import annotations

import datetime as dt
import sys
import time
from typing import Any, Iterable

from stackshot.anchors import anchors as _anc
from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.fleet import sessions_registry as _sr
from stackshot.model import consent as _consent
from stackshot.model import consent_step as _step
from stackshot.model import model as _model
from stackshot.service import watching as _watching
from stackshot.model.item import is_completed, is_open, meta_of


def enforce_from(cfg: dict[str, Any] | None = None) -> dt.date | None:
    """The day `[consent] enforce_from` names, None when it is unset or not YYYY-MM-DD (config_notes says so)."""
    raw = _cfg.get("consent", "enforce_from", default=None, cfg=cfg)
    if not isinstance(raw, str) or len(raw.strip()) != 10:
        return None
    try:
        return dt.date.fromisoformat(raw.strip())
    except ValueError:
        return None


def _made_on(it: dict[str, Any], cfg: dict[str, Any] | None) -> dt.date | None:
    try:
        ts = float(it["created"])
    except (KeyError, TypeError, ValueError):
        return None
    try:
        import zoneinfo
        zone = zoneinfo.ZoneInfo(str(_cfg.get("instance", "timezone", default=None, cfg=cfg) or "UTC"))
        return dt.datetime.fromtimestamp(ts, zone).date()
    except (OverflowError, OSError, ValueError, KeyError):
        return None


def waits_on_personal_source(it: dict[str, Any]) -> bool:
    """Does the open item wait on an anchor that reads a person's own account (anchors.reads_own_account)?"""
    return any(_anc.reads_own_account(_watching.anchor_key(u)) for u in _watching.watched_anchors(it))


def would_ask(items: Iterable[dict[str, Any]], cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """The items the consent step (`settle`) asks a member about, in the order given: open, on a shared board, created on or after `enforce_from`, waiting on a personal-source anchor, with no consent record."""
    since = enforce_from(cfg)
    if since is None or _cfg.board_kind(cfg) == "personal":
        return []
    out = []
    for it in items:
        made = _made_on(it, cfg)
        if made is None or made < since or not is_open(it):
            continue
        if _consent.of(it.get("metadata")) is None and waits_on_personal_source(it):
            out.append(it)
    return out


def _personal_keys(item: dict[str, Any] | None) -> set[str]:
    return {k for k in (_watching.anchor_key(a) for a in _watching.watched_anchors(item or {})) if _anc.reads_own_account(k)}


def acts_for(sender: Any, person: _members.Person) -> bool:
    """Is `sender` the member `person` (by name or alias), or a session listed in that member's `agents`? A session id counts as the session's name."""
    given = str(sender or "").strip()
    for name in dict.fromkeys([given, _sr._session_label(given), *_sr.names_of(given)]):      # an id or an old name reads as the names the session goes by now
        who = _members.person_of(name) or _members.agent_member(name)
        if who is not None:
            return who == person
    return False


def refusal(item: dict[str, Any], was: dict[str, Any] | None, sender: Any, cfg: dict[str, Any] | None = None) -> str:
    """The one line that refuses a write which would hand an item a wait on a member's own account (and so, with `settle`, a consent record for that member) to a sender who is neither the member
    nor one of the member's agents; "" when the write is fine. `item` is the item as the write leaves it, `was` the stored item (None for a create). A wait the item did not have before counts (a swap to another thread too, record or not), and so does a change of the member a wait is for; so
    a colleague's other writes to an item that already waits, or one that clears the wait, are as they were. Changes nothing while `[consent] enforce_from` is unset or on a board of one member."""
    if enforce_from(cfg) is None:
        return ""
    people = _members.build(cfg) if cfg is not None else _members.members()
    if len(people) < 2:
        return ""
    since = enforce_from(cfg)
    made = _made_on(item, cfg)
    if _cfg.board_kind(cfg) == "personal" or made is None or made < since or not is_open(item):
        return ""
    now_keys = _personal_keys(item)
    fresh = now_keys - _personal_keys(was)
    meta = meta_of(item)
    member = _model.item_person(meta)
    if not fresh and now_keys and was is not None and _model.item_person(meta_of(was)) != member:      # the wait stays but its member changes
        fresh = now_keys
    if not fresh or acts_for(sender, member):
        return ""
    what = _step.source_words(sorted(fresh)[0])
    return (f"Refused: this item would wait on {what} of {member.name}'s own account, and only {member.name} or one of their agents may file a wait on it. "
            f"Ask {member.name} through the shared board instead (a step for {member.name} on a shared item).")


_LAST: dict[tuple[str, str], float] = {}


def _log(gid: Any, what: str) -> None:
    """One line on stderr per ask or answer. A write that saves the same item twice in a row (a first save for its name, then its own) says it once."""
    at = time.time()
    if at - _LAST.get((str(gid), what), -60.0) < 5.0:
        return
    _LAST[(str(gid), what)] = at
    print(f"consent: {gid}: {what}", file=sys.stderr, flush=True)


def settle(item: dict[str, Any], writer: str, cfg: dict[str, Any] | None = None) -> bool:
    """The consent step on every save of an item (beside the owner's steps, service/mover_steps.py): an item `would_ask` lists gets the consent record (state asked) and the member's step; a closed item's consent that was
    asked or given ends. Changes nothing while `[consent] enforce_from` is unset. Never fails a save. → True when it changed the item's metadata."""
    try:
        meta = item.get("metadata")
        if not isinstance(meta, dict) or enforce_from(cfg) is None:
            return False
        gid, now = item.get("gid") or item.get("id"), time.time()
        if is_completed(item):
            was = _step.close(meta, writer, now)
            if was:
                _log(gid, f"ended, the item closed (the consent was {was})")
            return bool(was)
        if not would_ask([item], cfg):
            return False
        anchor = next(a for a in _watching.watched_anchors(item) if _anc.reads_own_account(_watching.anchor_key(a)))
        person = _model.item_person(meta)
        member = person.name
        _step.ask(meta, _step.new_record(gid, member, _watching.anchor_key(anchor), str(meta.get("wait_event") or ""), offer_a=bool(person.personal_board)), writer)
        _log(gid, f"asked {member} whether they check {meta['consent']['source']} by hand" + (" or their personal board watches" if _step.offers_a(meta["consent"]) else ""))
        return True
    except Exception as e:  # noqa: BLE001
        print(f"consent: {item.get('gid') or item.get('id')}: not settled: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return False
