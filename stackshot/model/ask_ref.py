"""ask_ref.py — the reference of an item's open question, as the board's answer forms carry it (a pure module, no config and no store).

An answer form is drawn from the item as it stands then, and may be sent after a session has rewritten the question: an option keeps its label while the question under it is another. So the form
carries the reference of the question it shows, and the answer path (service/answer.py) compares it with the reference of the question that stands when the answer arrives.

The reference is read from what is stored, never from a drawn page, so the reader's language is no part of it. What counts:

  * whether `needs` holds a decision;
  * the ask line, and each stored option's label, line and recommended mark, in the stored order (three or more options are lettered by it), with whitespace collapsed;
  * the stored draft, character for character (the page shows it under the ask with its line breaks and spaces as written, and an option may send it);
  * the draft's head (metadata.draft_head: from, to, cc, subject, attachments), when the item has any: who the draft goes to is part of what was read;
  * the reference links (metadata.links: label and url, in the stored order), when the item has any;
  * the consent record (metadata.consent: source, condition, item, member, state, may_cross), when the item has one;
  * the last change a VM-held key made to a canvas the item shows (metadata.canvas_rev, service/vm_canvas.py), when there is one: the words can stand while what was read did not. It is kept outside the
    ask's own record, so no later writing, removal or restoring of the ask brings an earlier reference back;
  * the mockup link the page draws beside the question, wherever the item names it (the caller reads it: which link counts is the page's rule, ui/render_parts.py `question_ref`).

Nothing else counts: not who wrote the ask or when (the rest of metadata.ask_rec), not any other field or time, not the order the metadata's keys are written in. Left out although a page shows them: the title,
the goal, the state line and the sidebar, the wait and woke lines, the Next list, the Background text apart from its mockup link, the History and comments, the draft's label, and what stands
behind any link. Left out as no card shows them: an option's stored `wake` and `date` (a date button names its date in its label).
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from stackshot.model import consent as _consent
from stackshot.model import ask_rows as _ask_rows
from stackshot.model import draft_head as _draft_head
from stackshot.model import ref_links as _ref_links
from stackshot.core.text import one_line as _words

HEX = 32      # the length of a reference, in hex digits


def ref_of(meta: dict[str, Any], mockup: str) -> str:
    """The reference of the question `meta` (an item's metadata) holds now; `mockup` is the link its page draws beside the question, "" for none."""
    needs = meta.get("needs")
    needs = needs if isinstance(needs, list) else [needs]        # a list, or the one stored word of the older form
    options = opts if isinstance(opts := meta.get("options"), list) else []
    draft = meta.get("draft")
    asked = [any(_words(n).lower() == "decision" for n in needs), _words(meta.get("ask")),
             [[_words(o.get("label")), _words(o.get("line")), o.get("recommended") is True] if isinstance(o, dict) else _words(o) for o in options],
             draft if isinstance(draft, str) else "",      # as stored, never collapsed: a line break or a space is part of the text he sends
             mockup]
    if head := _draft_head.of(meta):      # appended only when there is one, as the links are
        asked.append(["head", sorted(head.items())])
    if rows := _ask_rows.of(meta):      # appended only when there are some
        asked.append(["rows", [sorted(r.items()) for r in rows]])
    links = _ref_links.of(meta)
    if links:      # appended only when there are some: an item without links keeps the reference it had before the field existed (an open form is not made stale by the upgrade)
        asked.append([[x["label"], x["url"]] for x in links])
    cons = _consent.ref_part(meta)
    if cons:      # appended only when the item carries a consent record (model/consent.py): an item without one keeps the reference it had before the field existed
        asked.append(["consent", cons])
    if page := meta.get("canvas_rev"):      # appended only then, as above
        asked.append(["page", str(page)])
    return hashlib.sha256(json.dumps(asked, separators=(",", ":")).encode("ascii")).hexdigest()[:HEX]
