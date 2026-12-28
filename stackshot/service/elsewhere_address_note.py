"""elsewhere_address_note.py: the reply line for an item whose text names a canvas of another board.

Each board keeps its own canvas store, so an item's panel draws only the canvases of its own board. An ask, brief, description, option, draft or reference link that holds a canvas address
(`/<board>/canvas/<n>` or `<board>/canvas/<n>`) of another board shows nothing there. The reply of a create or an update carries a `notice:` line saying so. It is never a refusal and never fails a
write: a board with no name, an item that cannot be read, or any trouble gives no line."""
from __future__ import annotations

import re
import sys
from typing import Any

from stackshot.core import config as _cfg
from stackshot.github import ghsync as _gh
from stackshot.service import store as _svcstore
from stackshot.model.item import meta_of

_ADDRESS = re.compile(r"(?<![\w.:-])(?<!//)([A-Za-z0-9][\w-]*)/canvas/(\d+)\b")      # a host (`//host/canvas/5`, a board with no name) is no board name
_FIELDS = ("ask", "brief", "options", "draft", "links")


def _strings(v: Any) -> list[str]:
    if isinstance(v, str):
        return [v]
    if isinstance(v, dict):
        return [s for x in v.values() for s in _strings(x)]
    if isinstance(v, (list, tuple)):
        return [s for x in v for s in _strings(x)]
    return []


def note(gid: str, item: "dict[str, Any] | None" = None) -> str:
    """The `notice:` line (with its leading line break) naming the first canvas address of another board in the item's text; "" when there is none, when this board has no name, and on any trouble."""
    try:
        own = _gh.board_name(str(_cfg.get("instance", "board_url") or "")).strip().lower()
        if not own:
            return ""
        it = item if item is not None else _svcstore._load(gid)
        meta = meta_of(it)
        text = "\n".join(_strings(it.get("description")) + [s for f in _FIELDS for s in _strings(meta.get(f))])
        other = next(((b, n) for b, n in _ADDRESS.findall(text) if b.lower() != own), None)
    except Exception as e:  # noqa: BLE001  — the write is saved; a line that fails is a stderr line, never a failed call
        print(f"elsewhere address note: {gid} not read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return ""
    if other is None:
        return ""
    return (f"\nnotice: {other[0]}/canvas/{other[1]} is a canvas of the {other[0]} board: a canvas stays on its board, so no panel here draws it. Add the canvas on this board with the canvas tool "
            "and link that address.")
