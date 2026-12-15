"""consent_ask.py: which shared items would ask a member for consent (a pure reader: it takes the items and the config, writes nothing and asks nobody).

A shared board never reads a person's own account, so an item that waits on one (a mail thread, a Drive file, a Slack direct message) can only be told by the member's own personal board, with the
member's consent (model/consent.py). `[consent] enforce_from = "YYYY-MM-DD"` names the first day an item is held to that: `would_ask` lists the open items of a shared board that were created on
or after that day, wait on a personal-source anchor and carry no consent record. With the key unset (or not a date) it lists none, so nothing changes until the board's owner sets it. An item with
no `created` stamp (one made before the stamp existed) is older than any date and is never listed. A personal board lists none: its owner's agents read their own accounts.
"""
from __future__ import annotations

import datetime as dt
from typing import Any, Iterable

from stackshot.anchors import anchors as _anc
from stackshot.core import config as _cfg
from stackshot.model import consent as _consent
from stackshot.service import watching as _watching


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
    """The items stage 1b would ask a member about, in the order given: open, on a shared board, created on or after `enforce_from`, waiting on a personal-source anchor, with no consent record."""
    since = enforce_from(cfg)
    if since is None or _cfg.board_kind(cfg) == "personal":
        return []
    out = []
    for it in items:
        made = _made_on(it, cfg)
        if made is None or made < since or it.get("status") != "open":
            continue
        if _consent.of(it.get("metadata")) is None and waits_on_personal_source(it):
            out.append(it)
    return out
