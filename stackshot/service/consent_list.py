"""consent_list.py: what a member's personal board reads to know which shared items it watches for them (`GET /client/consents?member=<name>`).

A shared board never reads a member's own account; the member's personal board does, and tells an item only a verdict (service/consent_cross.py). To do that it needs the list of the items whose
consent is in state A for that member. This read is that list: one row per open item of this board that still waits on an anchor and whose consent record names the member and is in state A:

    {"consents": [{"item": <the item id as shown>, "anchor": <the anchor id the wait stands on>, "condition": <what the wait is for>, "member": <the member>, "source": <the source as the member names it>}]}

The rows hold the consent record's own fields and the anchor id, never text of the source. The list is empty while `[consent] enforce_from` is unset, on a personal board, and for a member with no
`personal_board` (nobody could watch for them). A call without `?member=` is refused.

A caller held as one member (member_scope.held_member) reads that member's rows alone: any other name is refused with 403. Every other caller reads for any member."""
from __future__ import annotations

import json
from typing import Any

from fastmcp.exceptions import ToolError

from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.github import ghsync as _gh
from stackshot.model import consent as _consent
from stackshot.model.ids import _norm_id
from stackshot.service import consent_ask as _ask
from stackshot.service import member_scope as _scope
from stackshot.service import watching as _watching
from stackshot.service.items import readable_rows
from stackshot.model.item import is_open, meta_of


def _id(v: Any) -> str:
    try:
        return _norm_id(str(v))
    except ToolError:
        return str(v)


def _anchor(it: dict[str, Any]) -> str:
    try:
        got = _watching.watched_anchors(it)
    except Exception:  # noqa: BLE001
        got = []
    raw = got[0] if got else str((meta_of(it)).get("wait_anchor") or "")
    return _watching.anchor_key(raw) if raw else ""


def rows(member: str) -> list[dict[str, str]]:
    """The state-A consents of the open items for `member` (a name or an alias), in the store's order; [] when the board would not take a verdict for them."""
    person = _members.person_of(member)
    if person is None or not person.personal_board or _ask.enforce_from() is None or _cfg.board_kind() == "personal":
        return []
    out = []
    for gid, _p, it in readable_rows(open_only=True):
        if not is_open(it):
            continue
        c = _consent.of(it.get("metadata"))
        if c is None or c["state"] != "A" or _id(c["item"]) != _id(gid) or _members.person_of(c["member"]) is not person:
            continue
        anchor = _anchor(dict(it, gid=gid))
        if not anchor:      # the wait has arrived or moved on: nothing is left for a personal board to watch
            continue
        out.append({"item": _gh.shown(gid), "anchor": anchor, "condition": c["condition"], "member": c["member"], "source": c["source"]})
    return out


def payload(params: dict[str, str]) -> tuple[int, str, str]:
    """The read → (status, content type, body): 400 when no member is named, 403 when a held caller names anyone but their own member."""
    member = str(params.get("member") or params.get("key") or "").strip()      # `client.py get consents <member>` sends the name as the key
    if not member:
        return 400, "text/plain", "member = the member whose personal board asks (consents?member=<name>, or key=<name> as `client.py get consents <member>` sends it)"
    who = _scope.CALLER.get()
    if _scope.held_member(who) and getattr(_members.person_of(member), "name", None) != _scope.agent_member_of(who):
        return 403, "text/plain", "member = your own name: a member's token reads the consents of its own member alone"
    return 200, "application/json", json.dumps({"consents": rows(member)}, ensure_ascii=False)
