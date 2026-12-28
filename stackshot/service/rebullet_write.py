"""rebullet_write.py: the one write of the re-bullet pass, `_rebullet_write`: an open item's description rewritten as short bullets, sent by a script through the client API (web/routes/client_api.py) and written by the update path.

It sits apart from service/owner_words.py, which holds the other script writers, because it calls the update, and the update reaches the write gates, which import owner_words."""
from __future__ import annotations

from typing import Any

from fastmcp.exceptions import ToolError

from stackshot.core import config as _cfg
from stackshot.core.text import one_line
from stackshot.github import ghsync as _gh
from stackshot.model import model_guards as _mg
from stackshot.model import rebullet as _rebullet
from stackshot.model.field_gates import _bullets_on, _description_limits
from stackshot.model.ids import _norm_id
from stackshot.model.item import is_open
from stackshot.service import owner_words as _owner_words
from stackshot.service import store as _svcstore
from stackshot.service import update as _update_svc
from stackshot.service import writes as _writes


def _rebullet_write(spec: dict[str, Any], machine: str) -> dict[str, Any]:
    """tools/rebullet_descriptions.py: one open item's description rewritten as short bullets, through the update path (its gates, its History line, the
    the search), under the item lock, as the author `rebullet`. The body: item, sender, old (the description the rewrite was made from) and description
    (the rewrite). This is the only writer of the pass: the caller's token must be a machine in [model] rebullet_machines (default: the server box); the item must be open and its
    description still the `old` the rewrite was made from (a session's edit since then wins and the rewrite is dropped); and rebullet.verdict judges the rewrite here too,
    so a lossy one (a link, a number, a date or a quote gone) is refused whoever sends it. The write is a filing edit (the `reformat` mark): the item's state clock and its confirm stay (its `updated` time does move), no page
    is owed and no one is told. `sender` must not name a session. → {"item", "action": set | already, "result"}; refusals raise ToolError."""
    allowed = _cfg.get("model", "rebullet_machines", default=[])
    allowed = [allowed] if isinstance(allowed, str) else [str(x) for x in allowed] if isinstance(allowed, list) else []
    if not machine or machine not in allowed:
        raise ToolError("Refused: the re-bullet pass writes only from the server box (a machine in [model] rebullet_machines; none is set when the list is empty)")
    by = _owner_words._script_sender(spec, machine)
    if one_line(spec.get("sender")).casefold() in _mg.Ctx().roster():
        raise ToolError("Refused: sender names a session; the pass writes as itself (rebullet), never as a session")
    gid = _norm_id(str(spec.get("item") or ""))
    old, new = spec.get("old"), spec.get("description")
    if not isinstance(old, str) or not isinstance(new, str) or not new.strip():
        raise ToolError("Refused: old (the description the rewrite was made from) and description (the rewrite) are required strings")
    with _writes.ITEM_LOCK:
        item = _svcstore._load(gid)
        if not is_open(item):
            raise ToolError(f"Refused: {_gh.shown(gid)} is not open; a closed item is left alone")
        cur = str(item.get("description") or "")
        if cur.strip() == new.strip():
            return {"item": _gh.shown(gid), "action": "already", "result": ""}
        if cur.strip() != old.strip():
            raise ToolError(f"Refused: the description of {_gh.shown(gid)} changed since the rewrite was made from it; nothing was written")
        why = _rebullet.verdict(cur, new, max_lines=int(_cfg.CFG["description"].get("max_lines", 8)), line_max=_description_limits()[1], strict=_bullets_on(), forbid=list(_cfg.CFG["description"].get("forbid_tokens", [])),
                                  subject=str(item.get("subject") or ""))
        if why:
            raise ToolError(f"Refused: {why}")
        with _writes.reformat_write():
            out = _update_svc._update(gid, description=new, sender=by)
    return {"item": _gh.shown(gid), "action": "set", "result": out.splitlines()[0] if out else ""}
