"""key_card.py: the item that asks the owner whether to trust a caller's key, and the seal of what it shows (pure: no config, no store).

Approve on such an item grants the key (service/caller_pass.py), so the answer must stand on what the server wrote there and on nothing else. Two rules hold that together:

  * the item is the server's: a session's write to it, and an answer or a comment of anyone but the owner, is refused (service/writes.py `key_item_guard`, service/answer.py);
  * the server keeps the `seal` of the item it filed on the key's pending entry, the answer path keeps the seal of the item the owner answered on the answer, and Approve counts only when the two
    are the same. So a write that passed the refusal by some other way grants nothing.

The seal covers the texts the item's page draws as the item's own: title, description, the question with its options, links and draft, the step and the whole Next list. Left out, since the server writes
them by itself while the question stands and none of them words it: who moves the item, its project, the clocks, the hand-off record, the History and the timeline, the answers and comments.
Translations are kept outside the item (service/translate.py), keyed by the text they translate."""
from __future__ import annotations

import hashlib
import json
from typing import Any

MARK = "caller_key"      # metadata: the fingerprint of the key the item asks about; only the server writes it (caller_pass._raise_item)
_TEXTS = ("ask", "options", "links", "draft", "draft_head", "canvas", "consent", "brief", "goal", "step", "step_lines", "next", "check", "work", "reason", "wait_reason", "outcome_text")


def asks_about(item: Any) -> str:
    """The fingerprint of the key the item asks about, "" for any other item."""
    meta = item.get("metadata") if isinstance(item, dict) else None
    return str(meta.get(MARK) or "") if isinstance(meta, dict) else ""


def seal(item: dict[str, Any]) -> str:
    """A hash of what the item shows. A field that is empty and one that is absent are the same."""
    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    steps = [[s.get("text"), s.get("tag") or None] if isinstance(s, dict) else s for s in meta.get("steps") or []]
    shown = [asks_about(item), item.get("subject"), item.get("description"), [meta.get(k) or None for k in _TEXTS], steps]
    return hashlib.sha256(json.dumps(shown, sort_keys=True, default=str).encode("utf-8")).hexdigest()
